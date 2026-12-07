"""Data-tag skip guard in publish-release-extension.yml (#1754).

ADR-data-release-lane §4 undrafts a data release with GITHUB_TOKEN, which
fires no ``release: published`` workflows. But a human can still
``workflow_dispatch`` ``publish-release-extension.yml`` with a data tag, and
the seam only ever publishes CODE artefacts (crates.io, PyPI, container
registries). This belt + brace makes that mistake impossible: the resolve
step reads ``.vig-os``, and when ``DEVKIT_DATA_RELEASE=true`` AND the tag
carries the (possibly defaulted) data prefix but NOT the code prefix, it
emits ``skip=true`` and the publish job gates on it.

Executes the resolve step's real bash against a fake ``gh`` CLI that serves
a published release for any tag, verifying:

- a code-prefix tag (``v1.2.3``) is not skipped (DATA_RELEASE on)
- a data-prefix tag (``data-2026.12.0``) is skipped (green, notice)
- the publish job's `if:` reads ``needs.resolve.outputs.skip``
- opting into the lane WITHOUT setting DEVKIT_DATA_TAG_PREFIX still skips a
  ``data-``-prefixed tag (the default prefix kicks in — W8)
- a repo that has not opted into the lane (DATA_RELEASE empty) treats every
  tag as code

Refs: #1754
"""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import WORKFLOWS, load_workflow

if TYPE_CHECKING:
    from pathlib import Path

PUBLISH_EXT = WORKFLOWS / "publish-release-extension.yml"


FAKE_GH = """#!/usr/bin/env bash
# Minimal gh stub for the resolve step. The step calls:
#   gh release view --json tagName,isDraft,isPrerelease -- <tag>
# Serve a NON-DRAFT, NON-PRE release for any tag it is given.
if [ "$1" = "release" ] && [ "$2" = "view" ]; then
  echo '{"tagName":"'"${!#}"'","isDraft":false,"isPrerelease":false}'
  exit 0
fi
exit 1
"""


def _resolve_step_run() -> str:
    doc = load_workflow(PUBLISH_EXT)
    (job,) = (j for n, j in doc["jobs"].items() if n == "resolve")
    step = next(
        s for s in job["steps"] if "resolve tag" in str(s.get("name", "")).lower()
    )
    return step["run"]


def _run(tag: str, vig_os: str, tmp_path: Path) -> tuple[int, dict[str, str], str]:
    manifest_dir = tmp_path / ".devkit-manifest"
    manifest_dir.mkdir()
    (manifest_dir / ".vig-os").write_text(vig_os, encoding="utf-8")

    stub = tmp_path / "stub-bin"
    stub.mkdir()
    gh = stub / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(0o755)

    out_path = tmp_path / "out"
    out_path.touch()
    env = {
        **os.environ,
        "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",
        "GH_TOKEN": "x",
        "GH_REPO": "test/repo",
        "EVENT_NAME": "workflow_dispatch",
        "EVENT_TAG": "",
        "INPUT_TAG": tag,
        "GITHUB_OUTPUT": str(out_path),
    }
    proc = subprocess.run(
        ["bash", "-c", _resolve_step_run()],
        cwd=tmp_path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    outputs: dict[str, str] = {}
    for line in out_path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            outputs[k] = v
    return proc.returncode, outputs, proc.stdout + proc.stderr


@pytest.fixture
def vig_os_data_lane() -> str:
    return (
        "DEVKIT_TAG_PREFIX=v\n"
        "DEVKIT_DATA_RELEASE=true\n"
        "DEVKIT_DATA_TAG_PREFIX=data-\n"
        "DEVKIT_DATA_VERSION_SOURCE=data/catalog.json#/data_version\n"
    )


def test_code_tag_is_not_skipped(tmp_path: Path, vig_os_data_lane: str) -> None:
    rc, out, _ = _run("v1.2.3", vig_os_data_lane, tmp_path)
    assert rc == 0
    assert out.get("skip") != "true", "code tags must not be skipped"
    assert out.get("tag") == "v1.2.3"


def test_data_tag_is_skipped(tmp_path: Path, vig_os_data_lane: str) -> None:
    rc, out, log = _run("data-2026.12.0", vig_os_data_lane, tmp_path)
    assert rc == 0
    assert out.get("skip") == "true", (
        "a tag carrying DEVKIT_DATA_TAG_PREFIX but not DEVKIT_TAG_PREFIX must "
        "skip the code-only publish seam"
    )
    assert "#1754" in log or "DEVKIT_DATA_TAG_PREFIX" in log, (
        "the skip notice should reference the data lane"
    )


def test_lane_opt_out_does_not_skip_any_tag(tmp_path: Path) -> None:
    """A repo without DEVKIT_DATA_RELEASE=true treats every tag as code (W8).

    The guard is keyed on the data-lane opt-in, not the presence of the
    data prefix: a repo that has not opted in has no data tags to skip.
    """
    rc, out, _ = _run(
        "data-2026.12.0",
        "DEVKIT_TAG_PREFIX=v\n",  # no DEVKIT_DATA_RELEASE, no DATA_TAG_PREFIX
        tmp_path,
    )
    assert rc == 0
    assert out.get("skip") != "true"


def test_data_release_on_default_prefix_skips_data_tag(tmp_path: Path) -> None:
    """DEVKIT_DATA_RELEASE=true with NO DATA_TAG_PREFIX skips a `data-` tag (W8).

    The W8 fix defaults DATA_PREFIX to ``data-`` once the lane is on, so a
    consumer who omits DEVKIT_DATA_TAG_PREFIX (relying on the default) still
    gets the belt + brace. Before the fix this tag slipped through the
    code-publish seam silently.
    """
    rc, out, log = _run(
        "data-2026.12.0",
        "DEVKIT_TAG_PREFIX=v\nDEVKIT_DATA_RELEASE=true\n",  # no DATA_TAG_PREFIX
        tmp_path,
    )
    assert rc == 0, log
    assert out.get("skip") == "true", (
        "DEVKIT_DATA_RELEASE=true with no explicit DEVKIT_DATA_TAG_PREFIX "
        "must still skip a `data-`-prefixed tag (W8)"
    )


def test_publish_job_gates_on_resolve_skip_output() -> None:
    """publish `if:` reads needs.resolve.outputs.skip."""
    doc = load_workflow(PUBLISH_EXT)
    publish = doc["jobs"]["publish"]
    assert "skip" in str(publish.get("if", "")), (
        "publish must gate on resolve.outputs.skip so a data-prefix tag is a "
        "green no-op (ADR-data-release-lane §4 belt-and-braces)"
    )
    # resolve must declare the output so publish can read it.
    resolve = doc["jobs"]["resolve"]
    outputs = resolve.get("outputs") or {}
    assert "skip" in outputs
