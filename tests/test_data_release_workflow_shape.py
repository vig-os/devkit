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
    """Dependency chain: preflight -> resolve -> verify -> package -> publish -> landed."""
    js = jobs(_doc(DATA_RELEASE))
    for name in ("preflight", "resolve", "verify", "package", "publish", "landed"):
        assert name in js, f"missing job: {name}"
    assert "preflight" in needs_of(js["resolve"])
    assert "resolve" in needs_of(js["verify"])
    assert "resolve" in needs_of(js["package"])
    assert "verify" in needs_of(js["package"]), (
        "no bytes may be published that CI has not passed (ADR §4 step 3-4)"
    )
    assert "package" in needs_of(js["publish"])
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
    """Signing key lives in RUNNER_TEMP under umask 077 with a shred trap (ADR §3)."""
    text = run_text_of_job(_doc(DATA_RELEASE)["jobs"]["package"])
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
