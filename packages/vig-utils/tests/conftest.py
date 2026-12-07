"""Pytest test-path setup and shared helpers for package-local tests."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

vig_utils_src_dir = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(vig_utils_src_dir))


@pytest.fixture(scope="session")
def require_minisign() -> str:
    """Return the resolved ``minisign`` path or skip/fail per environment.

    Locally (``CI`` unset): a missing binary is a ``pytest.skip`` so a
    developer without minisign still runs the rest of the suite.
    On CI (``CI=true`` on GitHub Actions and every ksb-arc runner):
    a missing binary is a hard ``pytest.fail`` because the data-release
    lane is a shipped feature and the signing/verify tests are
    load-bearing (ADR-data-release-lane §3, fix-round-1 T1). The
    flake's devshell carries ``minisign`` so CI always has it; a
    skip here used to hide 27 tests, a regression source.
    """
    binary = shutil.which("minisign")
    if binary:
        return binary
    message = "minisign binary not available"
    if os.environ.get("CI") == "true":
        pytest.fail(
            f"{message}: CI must ship minisign (devshell/nix/devtools.nix); "
            "the data-release signing tests cannot be skipped on CI"
        )
    pytest.skip(message)
    raise RuntimeError("pytest.skip did not stop execution")  # pragma: no cover
