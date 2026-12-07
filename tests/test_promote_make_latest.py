"""Devkit's promote publishes a new major without the GitHub "Latest" mark.

Issue #2135: consumer ``devkit-upgrade.yml`` copies older than the #2131 major
guard resolve ``releases/latest``. Under gitflow a consumer's default branch
keeps such a copy until its own next release, so a 2.0.0 marked "Latest" would
reach those repos as a scheduled adoption PR. Devkit's ``promote-release.yml``
therefore decides the mark from a latest-major ceiling: the ``validate`` job
runs ``release-version --make-latest`` (fail closed, before anything
irreversible) and the publish step passes the result to
``gh release edit --latest``.

These tests execute the real step bodies: the decision step with ``uv`` stubbed
to call the installed ``release-version`` console script, the publish step with
``gh`` stubbed to record its arguments.

Refs: #2135
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import REPO_ROOT, load_workflow, step_by_id, steps_of_job

if TYPE_CHECKING:
    from pathlib import Path

PROMOTE = REPO_ROOT / ".github" / "workflows" / "promote-release.yml"

UV_STUB = """#!/usr/bin/env bash
# `uv run <cmd> ...` -> `<cmd> ...` from the test environment's PATH.
set -euo pipefail
[ "$1" = run ] || { echo "uv stub: unsupported $*" >&2; exit 2; }
shift
exec "$@"
"""

GH_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$GH_ARGS_LOG"
"""

RETRY_STUB = """#!/usr/bin/env bash
# `retry <options> -- <cmd> ...` -> `<cmd> ...`, once.
while [ "$1" != -- ]; do shift; done
shift
exec "$@"
"""


def _doc() -> dict:
    return load_workflow(PROMOTE)


def _stub(bin_dir: Path, name: str, body: str) -> None:
    bin_dir.mkdir(exist_ok=True)
    path = bin_dir / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _decide(tmp_path: Path, version: str, ceiling: str) -> tuple[int, str, str]:
    step = step_by_id(steps_of_job(_doc(), "validate"), "latest")
    bin_dir = tmp_path / "bin"
    _stub(bin_dir, "uv", UV_STUB)
    out = tmp_path / "github_output"
    out.write_text("")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(out),
        "VERSION": version,
        "LATEST_MAJOR_CEILING": ceiling,
    }
    proc = subprocess.run(
        ["bash", "-c", str(step["run"])],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    return proc.returncode, out.read_text(), proc.stderr


def test_ceiling_is_one_workflow_level_integer() -> None:
    """The single place to raise: a top-level env, documented next to it."""
    ceiling = _doc()["env"]["LATEST_MAJOR_CEILING"]
    assert isinstance(ceiling, str)
    assert re.fullmatch(r"0|[1-9]\d*", ceiling)
    text = PROMOTE.read_text(encoding="utf-8")
    assert text.count("LATEST_MAJOR_CEILING:") == 1
    assert "docs/RELEASE_CYCLE.md" in text


@pytest.mark.parametrize(
    ("version", "ceiling", "expected"),
    [
        ("1.20.1", "1", "true"),
        ("2.0.0", "1", "false"),
        ("2.0.0", "2", "true"),
    ],
)
def test_validate_decides_the_latest_mark(
    tmp_path: Path, version: str, ceiling: str, expected: str
) -> None:
    rc, out, err = _decide(tmp_path, version, ceiling)
    assert rc == 0, err
    assert out.splitlines() == [f"make_latest={expected}"]


@pytest.mark.parametrize("ceiling", ["", "latest", "2.0"])
def test_validate_fails_closed_on_a_bad_ceiling(tmp_path: Path, ceiling: str) -> None:
    rc, out, err = _decide(tmp_path, "2.0.0", ceiling)
    assert rc != 0
    assert "make_latest" not in out
    assert "ERROR" in err


def test_decision_runs_before_the_irreversible_promote() -> None:
    doc = _doc()
    validate = doc["jobs"]["validate"]
    assert (
        validate["outputs"]["make_latest"] == "${{ steps.latest.outputs.make_latest }}"
    )
    setup = next(s for s in validate["steps"] if "setup-env" in str(s.get("uses", "")))
    assert setup["with"]["sync-dependencies"] == "true"
    assert "validate" in doc["jobs"]["promote"]["needs"]


@pytest.mark.parametrize("make_latest", ["true", "false"])
def test_publish_passes_the_mark_to_gh(tmp_path: Path, make_latest: str) -> None:
    steps = steps_of_job(_doc(), "promote")
    step = next(s for s in steps if s.get("name") == "Publish GitHub Release")
    assert step["env"]["MAKE_LATEST"] == "${{ needs.validate.outputs.make_latest }}"
    bin_dir = tmp_path / "bin"
    _stub(bin_dir, "gh", GH_STUB)
    _stub(bin_dir, "retry", RETRY_STUB)
    log = tmp_path / "gh_args"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GH_ARGS_LOG": str(log),
        "VERSION": "2.0.0",
        "MAKE_LATEST": make_latest,
    }
    proc = subprocess.run(
        ["bash", "-c", str(step["run"])],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert log.read_text().splitlines() == [
        f"release edit 2.0.0 --draft=false --latest={make_latest}"
    ]
