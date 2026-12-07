"""Secret scope and draft adoption in the data release lane (#1754).

Pins two properties a review round found broken after fix-round 2:

- **Environment-scoped secrets.** ``docs/DATA_RELEASE.md`` tells consumers
  to store the signing key and the Release App credentials as secrets of
  the ``data-release`` deployment environment. A job without
  ``environment: data-release`` evaluates those secrets as empty, so any
  such job that references them either fails a correctly configured repo
  (preflight) or tempts consumers into repo-level secrets that every job
  can read. Rule: only environment-bound jobs reference them, and each
  such job checks presence itself before using them.
- **Draft adoption.** A draft left behind by a failed run must be found
  and reused, a published release must never be adopted as a draft, and
  an API error must fail the step instead of being read as "no draft"
  (which would mint a duplicate). Exercised by running the real step
  against a fake ``gh`` on ``PATH``.

Refs: #1754
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import WORKFLOWS, jobs, load_workflow

if TYPE_CHECKING:
    from pathlib import Path

DATA_RELEASE = WORKFLOWS / "data-release.yml"
ENVIRONMENT = "data-release"
ENV_SCOPED_SECRETS = (
    "DATA_SIGNING_KEY",
    "DATA_SIGNING_KEY_PASSWORD",
    "RELEASE_APP_CLIENT_ID",
    "RELEASE_APP_PRIVATE_KEY",
)
DRAFT_STEP_NAME = "Find or create draft release"


def _job_text(job: dict) -> str:
    return json.dumps(job)


def _environment_name(job: dict) -> str | None:
    env = job.get("environment")
    if isinstance(env, dict):
        return env.get("name")
    return env


@pytest.mark.parametrize("secret", ENV_SCOPED_SECRETS)
def test_env_scoped_secret_only_referenced_by_environment_jobs(secret: str) -> None:
    """A job outside the environment can't see the secret, so it must not use it."""
    pattern = re.compile(rf"secrets\.{secret}\b")
    offenders = [
        name
        for name, job in jobs(load_workflow(DATA_RELEASE)).items()
        if pattern.search(_job_text(job)) and _environment_name(job) != ENVIRONMENT
    ]
    assert not offenders, (
        f"jobs {offenders} reference secrets.{secret} without "
        f"`environment: {ENVIRONMENT}`; with environment secrets (as documented) "
        "the value is always empty there"
    )


def test_preflight_does_not_gate_on_env_scoped_secrets() -> None:
    preflight = jobs(load_workflow(DATA_RELEASE))["preflight"]
    text = _job_text(preflight)
    for secret in ENV_SCOPED_SECRETS:
        assert secret not in text, (
            f"preflight runs outside the {ENVIRONMENT} environment and must not "
            f"check {secret}"
        )


@pytest.mark.parametrize(
    ("job_name", "secrets"),
    [
        ("sign", ("DATA_SIGNING_KEY",)),
        ("publish", ("RELEASE_APP_CLIENT_ID", "RELEASE_APP_PRIVATE_KEY")),
    ],
)
def test_environment_job_checks_secret_presence_first(
    job_name: str, secrets: tuple[str, ...]
) -> None:
    """The job that reads a secret fails loudly before using an empty one."""
    job = jobs(load_workflow(DATA_RELEASE))[job_name]
    assert _environment_name(job) == ENVIRONMENT
    first_use = None
    check_index = {}
    for index, step in enumerate(job["steps"]):
        text = json.dumps(step)
        for secret in secrets:
            if f"secrets.{secret}" in text and first_use is None:
                first_use = index
            run = str(step.get("run", ""))
            if re.search(rf'\[ -z "\$\{{?{secret}', run) and "exit 1" in run:
                check_index.setdefault(secret, index)
    assert first_use is not None
    for secret in secrets:
        assert secret in check_index, f"{job_name} never checks {secret} presence"
        assert check_index[secret] <= first_use, (
            f"{job_name} checks {secret} after first using it"
        )


# ── Draft adoption, run against a fake gh ────────────────────────────────────

_FAKE_GH = r"""#!/usr/bin/env bash
set -euo pipefail
echo "gh $*" >> "$FAKE_GH_LOG"
case "$1 $2" in
  "api --paginate")
    case "$FAKE_GH_MODE" in
      error) echo "gh: Server Error (HTTP 500)" >&2; exit 1 ;;
      *) cat "$FAKE_GH_RELEASES" ;;
    esac
    ;;
  "release create") echo "created" ;;
  *) echo "unexpected gh call: $*" >&2; exit 2 ;;
esac
"""


def _draft_step_script() -> str:
    publish = jobs(load_workflow(DATA_RELEASE))["publish"]
    step = next(s for s in publish["steps"] if s.get("name") == DRAFT_STEP_NAME)
    return step["run"]


def _run_draft_step(
    tmp_path: Path, mode: str, releases: list[dict]
) -> tuple[subprocess.CompletedProcess[str], str, str]:
    if shutil.which("jq") is None:
        pytest.skip("jq not available")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(_FAKE_GH, encoding="utf-8")
    gh.chmod(0o755)
    pages = tmp_path / "releases.json"
    # `gh api --paginate` without --jq prints one JSON array per page.
    half = len(releases) // 2
    pages.write_text(
        json.dumps(releases[:half]) + "\n" + json.dumps(releases[half:]) + "\n",
        encoding="utf-8",
    )
    log = tmp_path / "gh.log"
    log.touch()
    output = tmp_path / "github_output"
    output.touch()
    env = {
        **os.environ,
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH_MODE": mode,
        "FAKE_GH_RELEASES": str(pages),
        "FAKE_GH_LOG": str(log),
        "GITHUB_OUTPUT": str(output),
        "GITHUB_SHA": "0" * 40,
        "GH_REPO": "org/repo",
        "TAG": "data-2026.12.0",
        "VERSION": "2026.12.0",
    }
    result = subprocess.run(
        ["bash", "-c", _draft_step_script()],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return (
        result,
        log.read_text(encoding="utf-8"),
        output.read_text(encoding="utf-8"),
    )


def _release(tag: str, release_id: int, *, draft: bool) -> dict:
    return {"id": release_id, "tag_name": tag, "draft": draft}


def test_draft_step_adopts_existing_draft_on_a_later_page(tmp_path: Path) -> None:
    releases = [_release(f"v1.{i}.0", i, draft=False) for i in range(5)]
    releases.append(_release("data-2026.12.0", 4242, draft=True))
    result, log, output = _run_draft_step(tmp_path, "ok", releases)
    assert result.returncode == 0, result.stderr
    assert "release create" not in log
    assert "release_id=4242" in output


def test_draft_step_creates_when_no_release_for_tag(tmp_path: Path) -> None:
    releases = [
        _release("v1.0.0", 1, draft=False),
        _release("data-2026.11.0", 2, draft=False),
    ]
    result, log, _ = _run_draft_step(tmp_path, "ok", releases)
    assert result.returncode == 0, result.stderr
    assert log.count("release create") == 1
    assert "--draft" in log


def test_draft_step_fails_on_api_error_instead_of_creating(tmp_path: Path) -> None:
    result, log, _ = _run_draft_step(
        tmp_path, "error", [_release("data-2026.12.0", 7, draft=True)]
    )
    assert result.returncode != 0
    assert "release create" not in log


def test_draft_step_refuses_a_published_release_for_the_tag(tmp_path: Path) -> None:
    releases = [_release("data-2026.12.0", 9, draft=False)]
    result, log, _ = _run_draft_step(tmp_path, "ok", releases)
    assert result.returncode != 0
    assert "release create" not in log
    assert "published" in (result.stdout + result.stderr)
