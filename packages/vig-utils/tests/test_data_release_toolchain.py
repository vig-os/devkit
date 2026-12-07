"""Fix-round-1 T1: minisign availability is a CI invariant, not a skip.

The signing and verify tests ``skip`` cleanly on a developer's laptop
when ``minisign`` is not installed. On CI, where the flake devshell
carries ``minisign`` and the data-release lane is a shipped feature,
a missing binary must be a hard failure -- a skip there hid 27 tests.

Refs: #1754
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest


def _load_conftest_module() -> object:
    """Load the sibling ``conftest.py`` as a plain module for unit tests.

    ``tests/`` isn't a Python package so a direct ``from .conftest import``
    doesn't work. We spelunk it with :mod:`importlib.util` instead.
    """
    conftest_path = Path(__file__).with_name("conftest.py")
    spec = importlib.util.spec_from_file_location("_conftest_under_test", conftest_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("_conftest_under_test", module)
    spec.loader.exec_module(module)
    return module


def test_require_minisign_fails_when_ci_and_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``require_minisign`` must ``pytest.fail`` when ``CI=true``."""
    monkeypatch.setenv("CI", "true")
    monkeypatch.setattr(shutil, "which", lambda _: None)
    conftest = _load_conftest_module()
    func = getattr(
        conftest.require_minisign,  # type: ignore[attr-defined]
        "__wrapped__",
        conftest.require_minisign,  # type: ignore[attr-defined]
    )
    with pytest.raises(pytest.fail.Exception, match="CI"):
        func()


def test_require_minisign_skips_when_local_and_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``require_minisign`` skips when ``CI`` is unset and the binary is missing."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(shutil, "which", lambda _: None)
    conftest = _load_conftest_module()
    func = getattr(
        conftest.require_minisign,  # type: ignore[attr-defined]
        "__wrapped__",
        conftest.require_minisign,  # type: ignore[attr-defined]
    )
    with pytest.raises(pytest.skip.Exception):
        func()
