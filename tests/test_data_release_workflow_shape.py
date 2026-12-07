"""Workflow-shape tests for the data release lane (#1754).

The lane is a second, standalone release train for dataset artefacts
(ADR-data-release-lane). These tests pin the structural invariants of the
three managed workflows + the ci.yml ``workflow_call`` seam, so a future
edit cannot silently flip any of them:

- job order: preflight first, verify before package, publish after package
- no ``paths:`` filter on the lane's push trigger
- the concurrency group is distinct from the code train's
- undraft uses ``GITHUB_TOKEN`` and passes ``--latest=false``
- the reconcile tracking-issue step carries ``if: always()``
- ``data-release-mirror.yml`` declares ``workflow_call``
- ``ci.yml`` gained a ``workflow_call`` trigger
- caller's ``permissions:`` on ``uses: ci.yml`` is a superset of every ci job
- the publish job uploads only MANIFEST.json / its signature / the signed
  archives (never the raw payload tree or stray files)
- the data tag is pushed with ``git push`` + the Release App token; the tag
  existence probe and the draft-release lookup classify by HTTP 404 only
- every actions/checkout is called with ``persist-credentials: false``
- minisign is installed via the ``setup-minisign`` composite action, not three
  copy-pasted inline blocks
- ``package``/``publish`` carry ``if: github.ref == 'refs/heads/main'`` and
  bind to a deployment environment (ADR §4)
- ``package`` splits the signing key material into its own step (ADR §3);
  the pack step sees no signing secrets
- ``package`` rebuilds from the tag's commit on resume and passes it with
  ``--commit`` so the manifest records the source SHA
- ``landed`` runs ``data-release reconcile --tag`` after the offline verify
- a ``mirror`` job calls ``data-release-mirror.yml`` after ``landed``

Refs: #1754
"""

from __future__ import annotations

from tests.workflow_scaffold import (
    WORKFLOWS,
    jobs,
    load_workflow,
    needs_of,
    on_block,
    run_text_of_job,
)

DATA_RELEASE = WORKFLOWS / "data-release.yml"
DATA_RECONCILE = WORKFLOWS / "data-release-reconcile.yml"
DATA_MIRROR = WORKFLOWS / "data-release-mirror.yml"
CI = WORKFLOWS / "ci.yml"


def _doc(path):  # noqa: ANN001, ANN202
    return load_workflow(path)


# ── data-release.yml ─────────────────────────────────────────────────────────


def test_data_release_push_main_no_paths_filter() -> None:
    """Push trigger is `branches: [main]` with no paths filter (ADR §4)."""
    on = on_block(_doc(DATA_RELEASE))
    assert isinstance(on, dict)
    assert "push" in on
    push = on["push"]
    assert push.get("branches") == ["main"]
    assert "paths" not in push, (
        "paths filter evaluates only 300 changed files — the resolve job "
        "compares versions instead (ADR §4)"
    )
    assert "workflow_dispatch" in on


def test_data_release_concurrency_group_is_distinct() -> None:
    """The lane's concurrency group is not the code train's `release` / `ci-*`."""
    doc = _doc(DATA_RELEASE)
    conc = doc.get("concurrency")
    assert isinstance(conc, dict)
    assert conc.get("group") == "data-release", (
        "the data lane runs beside the code train; shared group would serialize with it"
    )
    assert conc.get("cancel-in-progress") is False


def test_data_release_job_order_preflight_before_verify_before_package() -> None:
    """Dependency chain: preflight -> resolve -> verify -> package -> sign -> publish -> landed.

    fix-round-2 B2 inserted ``sign`` between ``package`` and ``publish`` so
    the signing-secret job (environment-scoped) is separate from the pack
    job (no secrets).
    """
    js = jobs(_doc(DATA_RELEASE))
    for name in (
        "preflight",
        "resolve",
        "verify",
        "package",
        "sign",
        "publish",
        "landed",
    ):
        assert name in js, f"missing job: {name}"
    assert "preflight" in needs_of(js["resolve"])
    assert "resolve" in needs_of(js["verify"])
    assert "resolve" in needs_of(js["package"])
    assert "verify" in needs_of(js["package"]), (
        "no bytes may be published that CI has not passed (ADR §4 step 3-4)"
    )
    assert "package" in needs_of(js["sign"])
    assert "sign" in needs_of(js["publish"])
    assert "publish" in needs_of(js["landed"])


def test_verify_job_calls_ci_workflow() -> None:
    """verify job uses: ./.github/workflows/ci.yml (ADR §4 step 3)."""
    js = jobs(_doc(DATA_RELEASE))
    assert js["verify"].get("uses") == "./.github/workflows/ci.yml"


def test_publish_undraft_uses_github_token_and_latest_false() -> None:
    """Undraft is via GITHUB_TOKEN and sets --latest=false (ADR §4 step 5)."""
    js = jobs(_doc(DATA_RELEASE))
    steps = js["publish"]["steps"]
    undraft = next(s for s in steps if "undraft" in str(s.get("name", "")).lower())
    env = undraft.get("env") or {}
    assert env.get("GH_TOKEN") == "${{ github.token }}", (
        "GITHUB_TOKEN fires no release: published workflows, so code publish "
        "lanes never run on a data tag (ADR §4 step 5)"
    )
    run = undraft.get("run", "")
    assert "--draft=false" in run
    assert "--latest=false" in run, (
        "a data tag must never become /releases/latest (ADR §4 step 5)"
    )


def test_publish_attests_build_provenance() -> None:
    """Attestation is a separate provenance claim beside the minisig (ADR §3)."""
    js = jobs(_doc(DATA_RELEASE))
    uses = [s.get("uses", "") for s in js["publish"]["steps"]]
    assert any(u.startswith("actions/attest-build-provenance@") for u in uses), (
        "publish must call actions/attest-build-provenance"
    )


def test_publish_pushes_tag_with_release_app_token() -> None:
    """Tag push uses the Release App token (tag-ruleset bypass actor, ADR §4)."""
    js = jobs(_doc(DATA_RELEASE))
    publish = js["publish"]
    uses = [s.get("uses", "") for s in publish["steps"]]
    assert any(u.startswith("actions/create-github-app-token@") for u in uses), (
        "publish must mint a release App token"
    )
    push_step = next(
        s for s in publish["steps"] if "push" in str(s.get("name", "")).lower()
    )
    env = push_step.get("env") or {}
    assert env.get("GH_TOKEN") == "${{ steps.release_app_token.outputs.token }}"


def test_package_signs_with_shred_trap() -> None:
    """Signing key lives in RUNNER_TEMP under umask 077 with a shred trap (ADR §3).

    fix-round-2 B2 moved the signing step into its own ``sign`` job so
    the environment-scoped secret stays off the pack runner; the shred
    trap and umask invariants moved with it.
    """
    text = run_text_of_job(_doc(DATA_RELEASE)["jobs"]["sign"])
    assert "umask 077" in text
    assert "RUNNER_TEMP" in text or "runner.temp" in text.lower()
    assert "shred" in text, "signing key material must be shredded on exit"
    assert "data-release verify" in text and "--offline" in text


def test_resolve_classifies_release_existence_by_http_404() -> None:
    """Release existence is decided by HTTP 404 specifically (ADR §4 step 2)."""
    text = run_text_of_job(_doc(DATA_RELEASE)["jobs"]["resolve"])
    assert "404" in text, (
        "a command failure for 403/5xx/network must NOT be classified as "
        "'no release' — that would resume publishing over an existing one"
    )


# ── data-release-reconcile.yml ───────────────────────────────────────────────


def test_reconcile_schedule_odd_minute_and_dispatch() -> None:
    """Weekly cron at an odd minute + workflow_dispatch (ADR §4 reconcile row)."""
    on = on_block(_doc(DATA_RECONCILE))
    assert isinstance(on, dict)
    assert "workflow_dispatch" in on
    sched = on.get("schedule")
    assert isinstance(sched, list) and sched
    cron = sched[0].get("cron", "")
    minute = cron.split()[0]
    assert minute != "0", (
        "an odd (non-zero) minute avoids the top-of-hour hosted-runner surge"
    )


def test_reconcile_filing_step_has_if_always() -> None:
    """Tracking issue opens/updates under if: always(); job still fails red."""
    js = jobs(_doc(DATA_RECONCILE))
    steps = js["reconcile"]["steps"]
    filing = next(
        s for s in steps if "tracking issue" in str(s.get("name", "")).lower()
    )
    assert filing.get("if") in ("always()", "${{ always() }}"), (
        "ADR §4: file/update/close under if: always() so a reconcile failure "
        "surfaces even when the reconcile step itself failed"
    )

    # And the whole job must eventually go red when the invariant failed.
    fail_step = next(s for s in steps if "fail" in str(s.get("name", "")).lower())
    assert "exit 1" in fail_step.get("run", "")


def test_reconcile_dedupes_by_label() -> None:
    """Tracking issue is deduped by the data-release-reconcile label."""
    text = run_text_of_job(_doc(DATA_RECONCILE)["jobs"]["reconcile"])
    assert "data-release-reconcile" in text
    assert "--label" in text


def test_reconcile_token_and_permissions_are_github_only() -> None:
    """GITHUB_TOKEN with issues: write only — no App token (ADR §4 reconcile row)."""
    js = jobs(_doc(DATA_RECONCILE))
    perms = js["reconcile"].get("permissions") or {}
    assert perms.get("issues") == "write"
    # The reconcile job must not mint an App token.
    uses = [s.get("uses", "") for s in js["reconcile"]["steps"]]
    assert not any(u.startswith("actions/create-github-app-token@") for u in uses), (
        "reconcile runs on GITHUB_TOKEN (ADR §4)"
    )


# ── data-release-mirror.yml ──────────────────────────────────────────────────


def test_mirror_is_workflow_call_no_op() -> None:
    """Mirror seam is a workflow_call no-op (ADR §4 mirror row)."""
    on = on_block(_doc(DATA_MIRROR))
    assert isinstance(on, dict)
    assert "workflow_call" in on
    call_inputs = on["workflow_call"].get("inputs") or {}
    assert "tag" in call_inputs, "callers pass the data tag to mirror"


# ── ci.yml gains workflow_call ───────────────────────────────────────────────


def test_ci_gains_workflow_call_trigger() -> None:
    """ci.yml declares workflow_call so the data lane can run `uses: ./.../ci.yml`."""
    on = on_block(_doc(CI))
    assert isinstance(on, dict)
    assert "workflow_call" in on, (
        "the data lane's verify job calls ci.yml via `uses:` — adding the "
        "trigger is additive (ADR §4 step 3, Consequences)"
    )


def test_ci_concurrency_stays_per_workflow_and_ref() -> None:
    """Called via workflow_call, github.workflow is the CALLER — group stays safe.

    The data lane runs on main while PR CI runs on topic branches; grouping by
    ``github.workflow`` + ``github.ref`` keeps the two sets disjoint even now
    that ci.yml is reusable.
    """
    conc = _doc(CI).get("concurrency") or {}
    group = conc.get("group", "")
    assert "github.workflow" in group
    assert "github.ref" in group


# ── Strengthened parsed-YAML invariants (T2) ─────────────────────────────────


def _collect_called_permissions(doc: dict) -> dict[str, str]:
    """Union of every job-level ``permissions:`` declared in ``doc``'s jobs.

    When two jobs disagree on a scope's level (``read`` vs. ``write``),
    ``write`` wins — the caller must grant the highest level any called job
    requires.
    """
    rank = {"none": 0, "read": 1, "write": 2}
    out: dict[str, str] = {}
    for job in jobs(doc).values():
        perms = job.get("permissions") or {}
        if isinstance(perms, str):
            # String form (`read-all`/`write-all`); skip — these jobs don't
            # pose a mismatch risk for the data lane today, and the shape
            # test's intent is the explicit scope list.
            continue
        for scope, level in perms.items():
            if not isinstance(level, str):
                continue
            if rank.get(level, 0) > rank.get(out.get(scope, "none"), 0):
                out[scope] = level
    return out


def test_verify_caller_permissions_cover_every_called_job() -> None:
    """The verify job's permissions ⊇ every called ci.yml job's permissions.

    GitHub's reusable-workflow rules refuse a call that cannot vouch for any
    permission a called job requests (ADR §4 step 3, F W1). The caller must
    grant the union, even when a given job's ``if:`` would skip it on the
    data lane's push event.
    """
    js = jobs(_doc(DATA_RELEASE))
    verify_perms = js["verify"].get("permissions") or {}
    assert isinstance(verify_perms, dict), (
        "the verify job must declare an explicit permissions block"
    )
    required = _collect_called_permissions(_doc(CI))
    rank = {"none": 0, "read": 1, "write": 2}
    missing: list[str] = []
    for scope, level in required.items():
        have = verify_perms.get(scope, "none")
        if rank.get(have, 0) < rank.get(level, 0):
            missing.append(f"{scope}: {level} (have {have})")
    assert not missing, (
        "verify.permissions must be a superset of every ci.yml job's "
        f"permissions; missing / insufficient: {missing}"
    )


def test_every_checkout_in_the_lane_disables_persist_credentials() -> None:
    """``actions/checkout`` must not leave the Release App token in .git/config.

    The tag push and release creation already read the token from an env var;
    a persisted credential is the #1754 W7 widening the step's blast radius
    to every later `git …` the job runs.
    """
    offenders: list[tuple[str, str]] = []
    for wf in (DATA_RELEASE, DATA_RECONCILE):
        doc = _doc(wf)
        for job_name, job in jobs(doc).items():
            for step in job.get("steps") or []:
                uses = str(step.get("uses", ""))
                if not uses.startswith("actions/checkout@"):
                    continue
                with_block = step.get("with") or {}
                if with_block.get("persist-credentials") is not False:
                    offenders.append((wf.name, job_name))
    assert not offenders, (
        f"actions/checkout steps must set persist-credentials: false "
        f"(ADR §3 W7); offenders: {offenders}"
    )


def test_publish_uploads_only_manifest_signature_and_archives() -> None:
    """``gh release upload`` lists MANIFEST.json, its .minisig, and *.tar.zst.

    A wildcard over the pack directory would publish the raw ``payload/`` tree
    (unsigned bytes, F W2) and any debris the pack step wrote. The upload
    list must be the signed manifest + its signature + the archive files
    MANIFEST.json declares — never ``"$OUTDIR"/*``.
    """
    text = run_text_of_job(_doc(DATA_RELEASE)["jobs"]["publish"])
    assert "gh release upload" in text, "publish must upload the assets"
    assert "MANIFEST.json" in text and "MANIFEST.json.minisig" in text, (
        "the upload list must name MANIFEST.json and MANIFEST.json.minisig"
    )
    # The archive list must come from MANIFEST.json (its signed `archives`
    # array), not a filesystem wildcard — either by jq'ing `.archives[]` or
    # by listing the names explicitly.
    archives_from_manifest = ".archives" in text and "MANIFEST.json" in text
    archives_by_glob = ".tar.zst" in text
    assert archives_from_manifest or archives_by_glob, (
        "the upload list must derive the archive(s) from MANIFEST.json "
        "(`jq -r '.archives[].name' MANIFEST.json`) or name them explicitly"
    )
    # A bare `"$OUTDIR"/*` glob or `${OUTDIR}/*` would publish payload/ too.
    bad_patterns = ('"$OUTDIR"/*', "${OUTDIR}/*", '"$OUTDIR"/**', "$OUTDIR/*")
    for pattern in bad_patterns:
        upload_line = next(
            (
                ln
                for ln in text.splitlines()
                if "gh release upload" in ln and pattern in ln
            ),
            None,
        )
        assert upload_line is None, (
            f"gh release upload used the catch-all {pattern!r}; it would publish "
            "the raw payload/ tree alongside the signed archive (ADR §3 W2)"
        )


def test_tag_push_uses_git_push_not_gh_api_post() -> None:
    """The data tag is created with ``git push`` + the Release App token.

    ``gh api -X POST repos/.../git/refs`` creates a ref via the REST API,
    which has different ruleset-bypass semantics than ``git push`` and
    diverges from the ADR §4 contract (tag-ruleset bypass actor).
    """
    publish = _doc(DATA_RELEASE)["jobs"]["publish"]
    push_step = next(
        s for s in publish["steps"] if "push" in str(s.get("name", "")).lower()
    )
    run = str(push_step.get("run", ""))
    assert "git push" in run, (
        "the tag push must use `git push <remote> refs/tags/<tag>` (ADR §4 W6)"
    )
    assert "git/refs" not in run, (
        "the tag push must not create the ref via `gh api .../git/refs` (ADR §4 W6)"
    )


def test_tag_existence_probe_classifies_by_http_404() -> None:
    """The resume-path tag probe must distinguish 404 from 403/5xx/network.

    A ``gh api --silent`` swallows every non-200 as "no tag" and would push
    a duplicate on transient API errors (F W6).
    """
    publish = _doc(DATA_RELEASE)["jobs"]["publish"]
    push_step = next(
        s for s in publish["steps"] if "push" in str(s.get("name", "")).lower()
    )
    run = str(push_step.get("run", ""))
    assert "--silent" not in run or "404)" in run, (
        "the tag existence probe must switch on HTTP 404 specifically"
    )


def test_draft_release_lookup_uses_paginated_releases_listing() -> None:
    """Draft adoption lists ``/releases`` with ``gh api --paginate`` and
    filters by ``tag_name``, not ``releases/tags/<tag>`` (fix-round-2 B3).

    ``/releases/tags/<tag>`` ONLY returns published releases — a draft
    has no git tag ref yet. A pre-fix lookup against that endpoint 404s
    for a leftover draft and the create step below mints a duplicate.
    ``gh release list --limit N`` also misses drafts past page N (the
    older regression F W9). The listed-with-paginate approach is
    tolerant to both.
    """
    publish = _doc(DATA_RELEASE)["jobs"]["publish"]
    draft_step = next(
        s for s in publish["steps"] if "draft" in str(s.get("name", "")).lower()
    )
    # Strip comments so the assertion reads the real command, not a
    # documentary comparison with an older spelling (fix-round-2 B3
    # pointed out the pre-fix test matched the comment, not the code).
    text = str(draft_step.get("run", ""))
    code = "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )
    assert "releases/tags" not in code, (
        "draft adoption must not use `releases/tags/<tag>` (drafts 404 there); "
        "list all releases and filter by tag_name instead (fix-round-2 B3)"
    )
    assert "gh api" in code and "--paginate" in code and "/releases" in code, (
        "draft adoption must call `gh api --paginate /releases` so a draft "
        "past page 1 is still found (fix-round-2 B3)"
    )
    assert "gh release list" not in code, (
        "`gh release list` misses drafts past its page limit (F W9)"
    )


def test_minisign_is_installed_via_setup_minisign_composite() -> None:
    """A single setup-minisign composite replaces the three inline install blocks (W11)."""
    offenders: list[str] = []
    seen_composite = 0
    for wf in (DATA_RELEASE, DATA_RECONCILE):
        doc = _doc(wf)
        for job_name, job in jobs(doc).items():
            uses = str(job.get("uses", ""))
            if uses:  # workflow_call reuses are not steps
                continue
            for step in job.get("steps") or []:
                step_uses = str(step.get("uses", ""))
                if "setup-minisign" in step_uses:
                    seen_composite += 1
                    continue
                run = str(step.get("run", ""))
                if "nix profile install nixpkgs#minisign" in run or (
                    "apt-get install" in run and "minisign" in run
                ):
                    offenders.append(f"{wf.name}:{job_name}:{step.get('name')}")
    assert not offenders, (
        "minisign must be installed via the ./.github/actions/setup-minisign "
        f"composite action (W11); inline install blocks found: {offenders}"
    )
    assert seen_composite >= 2, (
        f"setup-minisign composite is used in only {seen_composite} job(s); "
        "every job that needs minisign (package, landed, reconcile) must call it"
    )


def test_package_and_publish_are_main_only() -> None:
    """``if: github.ref == 'refs/heads/main'`` gates publish/package (W4)."""
    js = jobs(_doc(DATA_RELEASE))
    for name in ("package", "publish"):
        cond = str(js[name].get("if", ""))
        assert "refs/heads/main" in cond, (
            f"{name}.if must guard on github.ref == 'refs/heads/main' so "
            "workflow_dispatch from a topic branch never signs or publishes "
            "(ADR §4 W4)"
        )


def test_publish_binds_to_a_deployment_environment() -> None:
    """The publish job binds to a GitHub deployment environment (ADR §4 W4).

    The environment restricts the signing/Release-App secrets to main and lets
    repo owners add an approval. The scaffolded workflow carries the binding
    unconditionally; a consumer who does not configure the environment keeps
    the default protection semantics.
    """
    js = jobs(_doc(DATA_RELEASE))
    env = js["publish"].get("environment")
    assert env is not None, (
        "publish.environment must be set (an environment with a branch "
        "policy = main is the second half of the ADR §4 W4 guard)"
    )


def test_package_pack_step_has_no_signing_secrets_in_env() -> None:
    """The pack step runs ``just data-pack`` with NO signing secret in its env (W3).

    ``DATA_SIGNING_KEY`` / ``DATA_SIGNING_KEY_PASSWORD`` must appear only on
    the sign step that writes the key file to RUNNER_TEMP and shreds it; a
    consumer ``just data-pack`` recipe has no business reading signing
    material (ADR §3).
    """
    pkg = _doc(DATA_RELEASE)["jobs"]["package"]
    for step in pkg["steps"]:
        run = str(step.get("run", ""))
        if "just data-pack" not in run:
            continue
        if "data-release sign" in run:
            raise AssertionError(
                "the pack step and the sign step must be separate (ADR §3 W3)"
            )
        env = step.get("env") or {}
        for secret in ("DATA_SIGNING_KEY", "DATA_SIGNING_KEY_PASSWORD"):
            assert secret not in env, (
                f"the pack step must not expose {secret} (ADR §3 W3)"
            )
        return
    raise AssertionError("no package-step runs `just data-pack`")


def test_package_resume_path_checks_out_tag_commit_and_passes_commit() -> None:
    """On resume, ``package`` rebuilds from the tag's commit (W5).

    Scaffold-side invariant: there is an explicit resume branch in the
    checkout logic (ref: tag or SHA output) and ``data-release package`` is
    called with ``--commit`` so MANIFEST.json records the source SHA.
    """
    pkg = _doc(DATA_RELEASE)["jobs"]["package"]
    checkouts = [
        s
        for s in pkg["steps"]
        if str(s.get("uses", "")).startswith("actions/checkout@")
    ]
    assert checkouts, "package must check out the repo at the source commit"
    # Any of three legitimate shapes in the first checkout:
    #   1. `ref: ${{ needs.resolve.outputs.tag }}` (always the tag) or the
    #      tag's commit sha,
    #   2. `ref: ${{ ... resume … || github.sha }}` (an expression that
    #      resolves to the tag on resume),
    #   3. a preceding/trailing resume-branch step that `git checkout <tag>`s
    #      explicitly.
    first = checkouts[0]
    with_block = first.get("with") or {}
    ref = str(with_block.get("ref", ""))
    run_text = run_text_of_job(pkg)
    has_ref_resume = (
        "resume" in ref or "resolve.outputs.tag" in ref or "resolve.outputs.sha" in ref
    )
    has_run_resume = "git checkout" in run_text and "resume" in run_text
    assert has_ref_resume or has_run_resume, (
        "package must switch to the tag's commit on resume (ADR §4 W5)"
    )
    # --commit <sha> on the package call records the source SHA in MANIFEST.json.
    assert "--commit" in run_text, (
        "`data-release package … --commit $SHA` is required so MANIFEST.json "
        "records the source commit (ADR §3 C5 / W5)"
    )


def test_landed_runs_reconcile_tag_after_verify() -> None:
    """``landed`` calls ``data-release reconcile --tag`` (W12).

    The reconcile checks asset state and digest/signature equality for the
    just-published tag, not just the offline verify the previous step ran.
    """
    landed = _doc(DATA_RELEASE)["jobs"]["landed"]
    run = run_text_of_job(landed)
    assert "data-release reconcile" in run and "--tag" in run, (
        "`landed` must call `data-release reconcile --tag $TAG` (ADR §4 W12)"
    )


def test_landed_passes_gh_token_so_private_repos_work() -> None:
    """``landed`` passes GH_TOKEN so a private repo can download the assets.

    The CLI reads GH_TOKEN for its downloads; omitting it would always 404
    against a private release (brief: "pass GH_TOKEN to landed/reconcile").
    """
    landed = _doc(DATA_RELEASE)["jobs"]["landed"]
    verify_step = next(
        s for s in landed["steps"] if "data-release" in str(s.get("run", ""))
    )
    env = verify_step.get("env") or {}
    assert "GH_TOKEN" in env, (
        "landed must pass GH_TOKEN so private repos can authenticate the "
        "asset download (CLI contract)"
    )


def test_mirror_job_calls_data_release_mirror_after_landed() -> None:
    """A ``mirror`` job runs after ``landed`` and calls the mirror seam (W10)."""
    js = jobs(_doc(DATA_RELEASE))
    assert "mirror" in js, "data-release.yml must declare a `mirror` job (W10)"
    mirror = js["mirror"]
    assert mirror.get("uses") == "./.github/workflows/data-release-mirror.yml", (
        "the mirror job must use the data-release-mirror.yml seam"
    )
    assert "landed" in needs_of(mirror), "mirror must run AFTER landed"
    with_block = mirror.get("with") or {}
    assert "tag" in with_block, "mirror must forward the data tag"
    # Least privilege: no blanket secrets: inherit unless the mirror seam
    # requires a declared secret the stock no-op does not.
    secrets = mirror.get("secrets")
    assert secrets != "inherit", (
        "`secrets: inherit` on the mirror call blanket-forwards every org/repo "
        "secret; least privilege keeps the stock no-op without inherited secrets"
    )
