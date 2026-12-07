"""Strict validation tests for ``json_pointer`` and tombstone handling.

The fix-round-1 falsifier flagged five regressions in this layer:

- Duplicate keys in the source file silently accept the second value.
- Array indices accept ``-`` (append) and ``01`` (leading zero), which
  RFC 6901 explicitly forbids.
- Trailing garbage after the JSON root parses as valid JSON.
- A non-UTF-8 source raises a raw ``UnicodeDecodeError``, not a
  ``ConfigError`` with an exit 2 message.
- A malformed tombstone line (not a data tag, but non-empty / non-CalVer)
  is silently ignored instead of refused.

Every documented failure path is an exit code + message, never a
traceback. A catch-all fuzz test at the bottom confirms malformed inputs
exit via ``main()`` cleanly.

Refs: #1754
"""

from __future__ import annotations

import io
import os
from typing import TYPE_CHECKING

import pytest
from vig_utils import data_release as dr

if TYPE_CHECKING:
    from pathlib import Path


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _invoke(argv: list[str], stdin: str = "") -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    old_out, old_err, old_in = os.sys.stdout, os.sys.stderr, os.sys.stdin
    os.sys.stdout, os.sys.stderr, os.sys.stdin = out, err, io.StringIO(stdin)
    try:
        code = dr.main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
    finally:
        os.sys.stdout, os.sys.stderr, os.sys.stdin = old_out, old_err, old_in
    return code, out.getvalue(), err.getvalue()


# ── read_json_pointer: duplicate keys are refused ──────────────────────────


def test_read_pointer_rejects_duplicate_keys(tmp_path: Path) -> None:
    text = '{"data_version": "2026.1.0", "data_version": "2026.2.0"}\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError, match="duplicate"):
        dr.read_json_pointer(path, "/data_version")


def test_write_pointer_rejects_duplicate_keys(tmp_path: Path) -> None:
    text = '{"data_version": "2026.1.0", "data_version": "2026.2.0"}\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError, match="duplicate"):
        dr.write_json_pointer(path, "/data_version", "2026.3.0")
    # File untouched.
    assert path.read_text(encoding="utf-8") == text


# ── read_json_pointer: RFC 6901 array indices (no `-`, no leading zero) ────


def test_read_pointer_rejects_append_token(tmp_path: Path) -> None:
    text = '{"a": ["2026.1.0"]}\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError, match="(array index|-)"):
        dr.read_json_pointer(path, "/a/-")


def test_read_pointer_rejects_leading_zero_index(tmp_path: Path) -> None:
    text = '{"a": ["2026.1.0", "2026.2.0"]}\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError, match="(leading zero|array index)"):
        dr.read_json_pointer(path, "/a/01")


def test_write_pointer_rejects_leading_zero_index(tmp_path: Path) -> None:
    text = '{"a": ["2026.1.0", "2026.2.0"]}\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError, match="(leading zero|array index)"):
        dr.write_json_pointer(path, "/a/01", "2026.3.0")
    assert path.read_text(encoding="utf-8") == text


# ── Trailing garbage is refused ────────────────────────────────────────────


def test_read_pointer_rejects_trailing_garbage(tmp_path: Path) -> None:
    text = '{"data_version": "2026.1.0"} trailing garbage\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError, match="(trailing|extra)"):
        dr.read_json_pointer(path, "/data_version")


# ── Non-UTF-8 source is a config error, not a traceback ────────────────────


def test_read_pointer_rejects_non_utf8_source(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    # UTF-16 LE BOM: valid JSON bytes, invalid UTF-8.
    path.write_bytes(b"\xff\xfe" + b'{"v": "2026.1.0"}'.decode().encode("utf-16-le"))
    with pytest.raises(dr.DataReleaseError, match="(UTF-8|utf-8|encoding)"):
        dr.read_json_pointer(path, "/v")


def test_cli_get_non_utf8_source_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "data").mkdir()
    path = tmp_path / "data" / "catalog.json"
    path.write_bytes(b'\xff\xfe{\x00"\x00v\x00"\x00:\x00 \x00"\x00x\x00"\x00}\x00')
    monkeypatch.chdir(tmp_path)
    code, _, stderr = _invoke(["version", "get", "--source", "data/catalog.json#/v"])
    # Not a usage error (file is on disk), but the content invariant failed.
    assert code == 1
    # No traceback in stderr.
    assert "Traceback" not in stderr


# ── Tombstone line validation ──────────────────────────────────────────────


def test_cli_next_rejects_malformed_tombstone_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "catalog.json").write_text(
        '{"data_version": "2026.11.0"}\n', encoding="utf-8"
    )
    tomb = tmp_path / "tombs.txt"
    # A line that's not blank, not a code tag, not a well-formed data
    # version (padded micro) -> must refuse, not silently drop.
    tomb.write_text("data-2026.11.01\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code, _, stderr = _invoke(
        [
            "version",
            "next",
            "--source",
            "data/catalog.json#/data_version",
            "--date",
            "20261115",
            "--tombstoned",
            str(tomb),
        ],
        stdin="data-2026.11.0\n",
    )
    # Operator-typed tombstones must be canonical (ADR §2). A bad line is a
    # config error (exit 2, fix-round-2 S6): the operator hand-edited the
    # file; the invariant is unknown, nothing ran, and the CLI's ConfigError
    # branch is the right exit code.
    assert code == 2
    assert "2026.11.1" in stderr or "spelling" in stderr.lower()
    assert "Traceback" not in stderr


# ── Catch-all fuzz: no traceback escapes main() ────────────────────────────


@pytest.mark.parametrize(
    "contents",
    [
        b"\xff\xfe\x00\x00",  # not UTF-8
        b"{",  # truncated JSON
        b'{"data_version": "2026.1.0"} ]',  # trailing garbage
        b'{"data_version": 123}',  # non-string scalar
        b'{"data_version": "2026.01.0"}',  # padded CalVer
        b"[]",  # root is array
        b"null",  # root is null
    ],
)
def test_main_never_leaks_traceback_on_malformed_source(
    tmp_path: Path, contents: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "d.json").write_bytes(contents)
    monkeypatch.chdir(tmp_path)
    code, _, stderr = _invoke(["version", "get", "--source", "d.json#/data_version"])
    assert code in {1, 2}
    assert "Traceback" not in stderr, stderr
    # At least one human message went to stderr.
    assert stderr.strip()
