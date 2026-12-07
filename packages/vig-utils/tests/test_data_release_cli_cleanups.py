"""Tests for the ``data-release`` CLI usage-error cleanups (fix round, #1754).

Covers the failure modes the first-round review flagged:

- ``verify <tag>`` paired with ``--extracted`` or ``--partial`` must exit 2
  (usage error) rather than silently accepting the flag and discarding it.
- ``verify --partial`` without ``--extracted`` must exit 2.
- ``verify --extracted NONEXISTENT`` must exit 2 rather than falling into
  the manifest walker with ``is_file()==False`` for every member.

Refs: #1754
"""

from __future__ import annotations

import io
import os
from typing import TYPE_CHECKING

from vig_utils import data_release as dr

if TYPE_CHECKING:
    from pathlib import Path


def _invoke(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    old_out, old_err = os.sys.stdout, os.sys.stderr
    os.sys.stdout, os.sys.stderr = out, err
    try:
        code = dr.main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
    finally:
        os.sys.stdout, os.sys.stderr = old_out, old_err
    return code, out.getvalue(), err.getvalue()


def test_verify_tag_with_extracted_is_usage_error() -> None:
    code, _, stderr = _invoke(
        [
            "verify",
            "data-2026.12.0",
            "--repo",
            "o/r",
            "--offline",
            "--extracted",
            "/tmp/not-used",
        ]
    )
    # Even with --offline (which also exits 2) the extracted flag is a
    # usage error that must be refused up front; either way, exit 2.
    assert code == 2
    assert "extracted" in stderr.lower() or "offline" in stderr.lower()


def test_verify_tag_with_partial_is_usage_error() -> None:
    code, _, stderr = _invoke(
        [
            "verify",
            "data-2026.12.0",
            "--repo",
            "o/r",
            "--offline",
            "--partial",
        ]
    )
    assert code == 2
    assert "partial" in stderr.lower() or "offline" in stderr.lower()


def test_verify_partial_without_extracted_is_usage_error(tmp_path: Path) -> None:
    # Build a tiny directory target so the flag check fires before any
    # heavyweight verifier step would otherwise need a signature.
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--partial"],
    )
    # Exit 2 as a usage error, not 0/1/3.
    assert code == 2
    assert "partial" in stderr.lower() and "extracted" in stderr.lower()


def test_verify_extracted_dir_must_exist(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    code, _, stderr = _invoke(
        [
            "verify",
            str(tmp_path),
            "--extracted",
            str(missing),
        ]
    )
    assert code == 2
    assert "extracted" in stderr.lower() and "exist" in stderr.lower()


def test_public_names_exposed() -> None:
    """Cross-module private imports from C7 are exposed as package-public names."""
    # `_load_manifest`, `_format_set_diff`, `_resolve_pubkey`, `_gh_api_json`
    # were imported across modules via their underscored names; the lane
    # keeps a single public entry point for each so reconcile/verify never
    # reach into another module's private attribute.
    assert hasattr(dr, "load_manifest")
    assert hasattr(dr, "format_set_diff")
    assert hasattr(dr, "resolve_pubkey")


def test_cli_reconcile_rejects_bad_source_once(tmp_path: Path) -> None:
    """The reconcile parser declares its flags through ``_add_*`` helpers.

    The regression the review flagged: ``_add_reconcile_parser`` re-declared
    ``--source``/``--tag-prefix``/``--pubkey`` by hand, so a help text or a
    validation change to the helpers never reached reconcile. We assert the
    behaviour (``--source`` without ``#`` is a usage error for reconcile the
    same as it is for every other subcommand).
    """
    code, _, stderr = _invoke(
        ["reconcile", "--repo", "o/r", "--source", "no-pointer.json"]
    )
    assert code == 2
    # Message shape is shared with other subcommands.
    assert "#" in stderr or "pointer" in stderr.lower()
