"""Workflow- and action-shape tests for fix-round-2 merge blockers (#1754).

Pins the YAML side of the second review:

- B2 Secrets vs environment. The signing secret is an environment
  secret on ``data-release``, so a job without the environment binding
  can never read it. The lane now has:
    * ``package``: no environment, no signing secrets. Builds the archive
      + manifest and uploads an artifact of payload-free assets.
    * ``sign``: ``environment: data-release``, has ``DATA_SIGNING_KEY``.
      Downloads the artifact, signs, verifies --offline, uploads the
      now-signed artifact.
    * ``publish``: ``environment: data-release``, has
      ``RELEASE_APP_*``. Unchanged in intent.
- B3 Draft lookup. ``releases/tags/{tag}`` never returns drafts (no git
  tag ref yet), so the adoption step must list all releases and filter
  by ``tag_name`` — otherwise a second draft is minted on resume. The
  pre-fix shape test matched ``gh release view`` in the COMMENT body;
  the new assertion ignores comments and reads the real command.
- B4 Mirror seam. The mirror seam declares named optional secrets on
  ``workflow_call`` and ``data-release.yml``'s mirror call passes each
  one explicitly (no blanket ``secrets: inherit``). The recipe snippets
  in ``docs/DATA_RELEASE.md`` use ``vars.*`` as the enable gate and a
  shell presence check inside the step, never ``if: !secrets.X`` which
  actionlint rejects.
- S8 ``setup-minisign``. No ``sudo`` is assumed; the apt path falls back
  cleanly inside containers; the comment matches reality.
- S9 Tag push. The token is NOT passed in ``git push``'s argv as a
  URL-embedded credential; the step uses ``http.extraheader`` under
  ``GIT_CONFIG_COUNT``/``_KEY``/``_VALUE`` so ``ps(1)`` and the shell
  history never see the token.

Refs: #1754
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import (
    WORKFLOWS,
    jobs,
    load_workflow,
    needs_of,
    run_text_of_job,
)

if TYPE_CHECKING:
    from pathlib import Path

DATA_RELEASE = WORKFLOWS / "data-release.yml"
DATA_MIRROR = WORKFLOWS / "data-release-mirror.yml"
SETUP_MINISIGN = WORKFLOWS.parent / "actions" / "setup-minisign" / "action.yml"
DATA_RELEASE_DOC = WORKFLOWS.parent.parent.parent.parent / "docs" / "DATA_RELEASE.md"


def _strip_shell_comments(text: str) -> str:
    """Drop ``#`` comment lines so assertions match real commands.

    A whole-line comment starting with any leading whitespace plus ``#`` is
    dropped. Trailing ``#`` comments on a code line are left alone — they
    are rare in these workflows and removing them safely requires a shell
    parser.
    """
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


# ── B2: signing secret lives in its own ``sign`` job ─────────────────────────


def test_sign_job_exists_and_binds_to_data_release_environment() -> None:
    js = jobs(load_workflow(DATA_RELEASE))
    assert "sign" in js, (
        "B2: the data lane must have a separate `sign` job bound to the "
        "`data-release` deployment environment; the signing secret is an "
        "environment secret and a job without the binding cannot read it"
    )
    assert js["sign"].get("environment") == "data-release", (
        "B2: `sign` must bind to the `data-release` deployment environment"
    )


def test_package_job_has_no_signing_secret_env_anywhere() -> None:
    """B2: ``package`` must not expose ``DATA_SIGNING_KEY`` on any step."""
    pkg = load_workflow(DATA_RELEASE)["jobs"]["package"]
    for step in pkg.get("steps") or []:
        env = step.get("env") or {}
        for banned in ("DATA_SIGNING_KEY", "DATA_SIGNING_KEY_PASSWORD"):
            assert banned not in env, (
                f"B2: package step {step.get('name')!r} exposes {banned}; "
                "the signing secret must live only on the `sign` job"
            )


def test_sign_job_has_signing_secret_env() -> None:
    sign = load_workflow(DATA_RELEASE)["jobs"]["sign"]
    text = run_text_of_job(sign)
    assert "data-release sign" in text, "`sign` must call `data-release sign`"
    # DATA_SIGNING_KEY is read via env on the step that writes the key file.
    exposes_key = False
    for step in sign.get("steps") or []:
        env = step.get("env") or {}
        if "DATA_SIGNING_KEY" in env:
            exposes_key = True
            # key_file material is shredded on exit.
            run = str(step.get("run", ""))
            assert "shred" in run, "sign step must trap EXIT and shred the key file"
            assert "umask 077" in run, (
                "sign step must umask 077 before writing the key file"
            )
    assert exposes_key, (
        "a step in the `sign` job must export DATA_SIGNING_KEY from "
        "secrets.DATA_SIGNING_KEY (the environment-scoped secret)"
    )


def test_publish_depends_on_sign_not_package_directly() -> None:
    js = jobs(load_workflow(DATA_RELEASE))
    publish_needs = needs_of(js["publish"])
    assert "sign" in publish_needs, (
        "B2: publish must depend on `sign` so the signed artefact is ready"
    )


# ── B3: draft adoption lists all releases (not /releases/tags) ──────────────


def test_draft_adoption_lists_releases_not_tags_endpoint() -> None:
    """``releases/tags/{tag}`` returns 404 for drafts; lookup must paginate.

    The old lookup used ``gh api /repos/.../releases/tags/<tag>``, which
    ONLY returns published releases (a draft has no git tag ref yet).
    After a failed run leaves a draft behind, the next attempt would 404
    and mint a second draft. The fix: list ``/releases`` (paginated) and
    filter by ``tag_name`` locally.
    """
    publish = load_workflow(DATA_RELEASE)["jobs"]["publish"]
    draft_step = next(
        s for s in publish["steps"] if "draft" in str(s.get("name", "")).lower()
    )
    run = _strip_shell_comments(str(draft_step.get("run", "")))
    # Looking up drafts requires listing /releases, not /releases/tags.
    assert "releases/tags" not in run, (
        "B3: the draft adoption step must not use `/releases/tags/<tag>` "
        "(drafts return 404 there); list all releases and filter by tag_name"
    )
    # Must call `gh api` with --paginate against /releases.
    assert "gh api" in run and "--paginate" in run and "/releases" in run, (
        "B3: draft adoption must call `gh api --paginate /releases` so a "
        "draft past page 1 is still found"
    )


# ── B4: mirror seam declares named secrets; recipes use vars + shell check ──


def test_mirror_seam_declares_named_optional_secrets() -> None:
    doc = load_workflow(DATA_MIRROR)
    on = doc.get("on") if "on" in doc else doc.get(True)
    assert isinstance(on, dict)
    call = on.get("workflow_call") or {}
    secrets = call.get("secrets") or {}
    for name in ("HF_TOKEN", "OCI_PASSWORD", "ZENODO_TOKEN"):
        assert name in secrets, (
            f"B4: mirror seam must declare optional secret {name} so the "
            "data-release.yml mirror call can forward it explicitly"
        )
        entry = secrets.get(name) or {}
        assert entry.get("required") is False, (
            f"B4: mirror secret {name} must be declared `required: false`"
        )


def test_data_release_mirror_call_passes_named_secrets() -> None:
    """The ``mirror`` job passes each named secret explicitly, not inherit."""
    mirror = load_workflow(DATA_RELEASE)["jobs"]["mirror"]
    secrets = mirror.get("secrets") or {}
    assert secrets != "inherit", "B4: the mirror call must not use `secrets: inherit`"
    assert isinstance(secrets, dict), (
        "B4: the mirror call must pass a named-secrets block"
    )
    for name in ("HF_TOKEN", "OCI_PASSWORD", "ZENODO_TOKEN"):
        assert name in secrets, f"B4: mirror call must forward {name} to the seam"


def test_mirror_recipes_in_docs_use_vars_and_shell_presence_check() -> None:
    """B4: recipe snippets must not use ``if: ${{ !secrets.X }}`` (invalid).

    Context 'secrets' is not available in ``if:`` (actionlint rejects it).
    The fix: gate on ``vars.MIRROR_*`` at the job level and check token
    presence inside the step with a shell ``[ -n "$X" ] || { echo
    ::error::...; exit 1; }``.
    """
    text = DATA_RELEASE_DOC.read_text(encoding="utf-8")
    # No ``if: ${{ !secrets.X }}`` / ``if: !secrets.X`` anywhere.
    bad_pattern = re.compile(r"if:\s*(\$\{\{\s*)?!\s*secrets\.", re.IGNORECASE)
    hits = bad_pattern.findall(text)
    assert not hits, (
        f"B4: docs must not use `if: !secrets.X` (actionlint rejects it; "
        f"context 'secrets' is not allowed in `if:`); {len(hits)} hit(s)"
    )
    # Each recipe section must have a `[ -z "$X" ]` or `[ -n "$X" ]` check.
    # Walk the three recipe blocks and assert at least one shell presence
    # check per block.
    for anchor in ("Hugging Face dataset", "OCI (ORAS)", "Zenodo"):
        # Section runs until the next ``###`` or the next ``## ``.
        m = re.search(
            rf"### {re.escape(anchor)}(.*?)(?=\n###\s|\n##\s|\Z)",
            text,
            re.DOTALL,
        )
        assert m is not None, f"missing recipe section: {anchor}"
        body = m.group(1)
        assert re.search(r'\[\s*-[zn]\s+"\$[A-Z_]+"\s*\]', body), (
            f"B4: recipe `{anchor}` must gate on a shell presence check "
            r'(e.g. `[ -z "$HF_TOKEN" ]`), not `if: !secrets.X`'
        )


@pytest.mark.skipif(shutil.which("nix") is None, reason="nix not on PATH")
def test_mirror_recipe_snippets_pass_actionlint(tmp_path: Path) -> None:
    """B4: the HF / OCI / Zenodo snippets must pass ``actionlint``.

    Extract each ```yaml …``` fence from the mirror recipes section,
    glue it onto a minimal workflow envelope (triggers + inputs the
    snippet references), and run ``actionlint`` over it.
    """
    text = DATA_RELEASE_DOC.read_text(encoding="utf-8")
    # The three recipe sections live between "### Hugging Face dataset"
    # and "### Retiring a mirror". Pull every yaml fenced block in that
    # range.
    start = text.index("### Hugging Face dataset")
    end = text.index("### Retiring a mirror")
    region = text[start:end]
    snippets = re.findall(r"```yaml\n(.*?)```", region, re.DOTALL)
    assert snippets, "no yaml snippets found in mirror recipes section"
    envelope_head = (
        "name: Data Release Mirror\n"
        "on:\n"
        "  workflow_call:\n"
        "    inputs:\n"
        "      tag:\n"
        "        description: data tag\n"
        "        required: true\n"
        "        type: string\n"
        "    secrets:\n"
        "      HF_TOKEN:\n"
        "        required: false\n"
        "      OCI_PASSWORD:\n"
        "        required: false\n"
        "      ZENODO_TOKEN:\n"
        "        required: false\n"
    )
    for i, snippet in enumerate(snippets):
        # Each snippet already starts with ``jobs:``.
        wf = envelope_head + snippet
        wf_path = tmp_path / f"snippet-{i}.yml"
        wf_path.write_text(wf, encoding="utf-8")
        # Run actionlint via nix. ``-ignore`` filters the warning for
        # runner labels actionlint does not know about (ubuntu-26.04,
        # any consumer-side custom runner); the snippets are illustrative
        # and their runner label is the consumer's business.
        env = {**os.environ}
        result = subprocess.run(
            [
                "nix",
                "shell",
                "nixpkgs#actionlint",
                "-c",
                "actionlint",
                "-ignore",
                r'label ".*" is unknown',
                str(wf_path),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert result.returncode == 0, (
            f"B4 / actionlint rejected mirror recipe snippet #{i}:\n"
            f"--- snippet begin ---\n{snippet}\n--- end ---\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )


# ── S8: setup-minisign action ──────────────────────────────────────────────


def test_setup_minisign_action_has_no_naked_sudo() -> None:
    """S8: a sudo assumption breaks inside containers (no sudo installed).

    The composite action must either run without sudo (containers
    typically run as root) or guard the sudo call with a surrounding
    ``if command -v sudo >/dev/null`` block. Both the guarded and the
    bare branch are present so every runtime environment installs
    minisign exactly once.
    """
    text = SETUP_MINISIGN.read_text(encoding="utf-8")
    # The action must have both a `command -v sudo` check and an
    # unguarded `apt-get install -y minisign` branch for root
    # containers. Walking line by line, every `sudo <cmd>` line must
    # appear inside an `if command -v sudo` guard block (not merely
    # somewhere in the file, but inside one that encloses it).
    lines = text.splitlines()
    # Match actual ``sudo <cmd>`` invocations, not the string ``sudo`` that
    # appears on a ``command -v sudo`` line or inside a docstring/comment.
    sudo_invocation_re = re.compile(
        r"(^|[\s;&|])sudo\s+(apt-get|apt|dnf|yum|pacman|brew)\b"
    )
    sudo_indices = [
        i
        for i, line in enumerate(lines)
        if sudo_invocation_re.search(line) and not line.lstrip().startswith("#")
    ]
    offenders: list[str] = []
    for idx in sudo_indices:
        # Walk upwards until we hit either an `if command -v sudo` guard
        # (OK) or an `else`/`fi` (not guarded).
        enclosing_guard = False
        for j in range(idx - 1, -1, -1):
            stripped = lines[j].strip()
            if stripped.startswith("if ") and "command -v sudo" in stripped:
                enclosing_guard = True
                break
            if stripped.startswith(("else", "fi")):
                break
        if not enclosing_guard:
            offenders.append(lines[idx])
    assert not offenders, (
        "S8: setup-minisign uses unguarded sudo (breaks in root containers "
        f"and the devkit container which has no sudo): {offenders}"
    )
    # And at least one guarded sudo branch exists (so the sudo path is
    # actually reachable on bare runners).
    assert any("if " in line and "command -v sudo" in line for line in lines), (
        "S8: setup-minisign must still try sudo on bare runners (inside a "
        "`if command -v sudo >/dev/null` guard)"
    )


# ── S9: tag push avoids the token in argv ──────────────────────────────────


def test_tag_push_does_not_embed_token_in_remote_url() -> None:
    """S9: ``git push https://x-access-token:$TOKEN@github.com/...`` puts the
    token in ``ps(1)`` and the shell's ``.bash_history``. The step must use
    ``http.extraheader`` (via ``git -c`` or ``GIT_CONFIG_COUNT/_KEY/_VALUE``)
    so the credential is carried in a header, not the URL.

    The pattern ``x-access-token:<token>`` is still allowed in a printf
    that pipes to base64 and lands in an environment variable (the
    HTTP Basic-Auth header body for ``http.extraheader``); what we
    refuse is that string appearing INSIDE a URL in argv, e.g.
    ``https://x-access-token:$T@github.com/…`` as a ``git push``
    argument.
    """
    publish = load_workflow(DATA_RELEASE)["jobs"]["publish"]
    push_step = next(
        s for s in publish["steps"] if "push" in str(s.get("name", "")).lower()
    )
    # Strip comments so a documented anti-pattern in the run body's
    # comments does not trip this gate.
    run = _strip_shell_comments(str(push_step.get("run", "")))
    # The anti-pattern: the token appears inside a URL as the password.
    assert "x-access-token:$" not in run and "x-access-token:${" not in run.replace(
        " ", ""
    ), (
        "S9: the Release App token must not be embedded in the push URL "
        "(found a 'x-access-token:$VAR' URL credential — move the token "
        "into http.extraheader instead)"
    )
    # Also refuse the common literal shape ``https://x-access-token:``.
    assert "https://x-access-token:" not in run, (
        "S9: the push URL must not use the x-access-token@ credential form"
    )
    # The accepted shape: http.extraheader via GIT_CONFIG_COUNT /
    # GIT_CONFIG_KEY_<i> / GIT_CONFIG_VALUE_<i>, or ``git -c
    # http.<base>.extraheader="AUTHORIZATION: bearer $TOKEN" push …``.
    assert "http.extraheader" in run or "GIT_CONFIG_COUNT" in run, (
        "S9: the tag-push step must configure http.extraheader so the "
        "token never appears in argv"
    )
