"""Tests for the data-release version subcommands (vig-os/devkit #1754).

``data-release version`` reads a CalVer scalar from a repo file located by
``DEVKIT_DATA_VERSION_SOURCE`` (``<path>#<RFC 6901 JSON pointer>``). The
version is ``YYYY.M.MICRO``: never zero-padded, compared as integer tuples
(2026.10.0 is newer than 2026.9.3), and rolled forward by UTC month. Data
tags are consumed from stdin, one per line; machine output goes to stdout
as ``key=value`` lines.

The subcommands under test are ``get`` / ``next`` / ``write`` / ``check`` --
the ADR's step 1 of the data-release CLI (see
docs/rfcs/ADR-data-release-lane.md §5). Later steps (package, sign, verify,
reconcile, preflight) live in the same module and share this version core.

Refs: #1754
"""

from __future__ import annotations

import io
import json
import re
from typing import TYPE_CHECKING

import pytest
from vig_utils import data_release as dr

if TYPE_CHECKING:
    from pathlib import Path

# ── Pure core: CalVer parse / compare / next ────────────────────────────────


@pytest.mark.parametrize(
    "spelling",
    [
        "2026.1.0",
        "2026.12.0",
        "2026.9.3",
        "2026.10.0",
        "2026.11.42",
        "2027.1.123",
    ],
)
def test_parse_calver_accepts_valid_spellings(spelling: str) -> None:
    assert dr.parse_calver(spelling) == tuple(int(p) for p in spelling.split("."))


@pytest.mark.parametrize(
    "spelling",
    [
        "2026.01.0",  # zero-padded month
        "2026.9.03",  # zero-padded micro
        "2026.0.0",  # month 0
        "2026.13.0",  # month 13
        "2026.9",  # not three parts
        "2026.9.0.1",  # four parts
        "",
        "2026.9.-1",
        "abc.1.0",
        " 2026.1.0",  # leading whitespace
        "2026.1.0\n",  # trailing newline
    ],
)
def test_parse_calver_rejects_bad_spellings(spelling: str) -> None:
    with pytest.raises(dr.DataReleaseError) as exc:
        dr.parse_calver(spelling)
    # Zero-padded cases should name the correct spelling.
    if spelling in {"2026.01.0", "2026.9.03"}:
        assert re.search(r"2026\.1\.0|2026\.9\.3", str(exc.value))


def test_parse_calver_ordering_is_numeric_not_string() -> None:
    # 2026.10 > 2026.9 as integers, but "2026.10" < "2026.9" as strings.
    assert dr.parse_calver("2026.10.0") > dr.parse_calver("2026.9.3")
    assert dr.parse_calver("2026.9.10") > dr.parse_calver("2026.9.9")


# ── next_version (pure) ─────────────────────────────────────────────────────


def _next(
    *,
    file_value: str | None,
    tags: list[str],
    date: str,
    prefix: str = "data-",
    tombstoned: list[str] | None = None,
) -> str:
    return dr.next_version(
        file_value=file_value,
        tags=tags,
        date=date,
        tag_prefix=prefix,
        tombstoned=tombstoned or [],
    )


def test_next_version_first_release_in_month() -> None:
    assert _next(file_value=None, tags=[], date="20261207") == "2026.12.0"


def test_next_version_micro_increments_within_month() -> None:
    tags = ["data-2026.12.0", "data-2026.12.1"]
    assert _next(file_value="2026.12.1", tags=tags, date="20261215") == "2026.12.2"


def test_next_version_dec_to_jan_rollover() -> None:
    tags = ["data-2026.12.0", "data-2026.12.3"]
    assert _next(file_value="2026.12.3", tags=tags, date="20270104") == "2027.1.0"


def test_next_version_file_ahead_of_tags() -> None:
    # File carries an un-tagged bump (merged, not yet published).
    tags = ["data-2026.11.0"]
    assert _next(file_value="2026.12.5", tags=tags, date="20261207") == "2026.12.6"


def test_next_version_never_refills_gaps() -> None:
    tags = ["data-2026.9.0", "data-2026.9.2"]  # 2026.9.1 missing
    assert _next(file_value="2026.9.2", tags=tags, date="20260915") == "2026.9.3"


def test_next_version_ignores_other_prefixes_and_bad_lines() -> None:
    tags = [
        "data-2026.12.0",
        "v1.2.3",  # code tag, ignored
        "data-2026.foo.0",  # bad spelling, ignored
        "notdata-2026.12.9",  # wrong prefix, ignored
        "",  # blank
        "   ",  # whitespace
    ]
    assert _next(file_value=None, tags=tags, date="20261215") == "2026.12.1"


def test_next_version_rejects_padded_spelling_in_file() -> None:
    with pytest.raises(dr.DataReleaseError) as exc:
        _next(file_value="2026.01.0", tags=[], date="20260115")
    assert "2026.1.0" in str(exc.value)


def test_next_version_uses_tombstoned_tags() -> None:
    tags = ["data-2026.12.0"]
    tombstoned = ["data-2026.12.1", "data-2026.12.2"]
    # Tombstones count as used: next micro is 3.
    assert (
        _next(
            file_value=None,
            tags=tags,
            date="20261215",
            tombstoned=tombstoned,
        )
        == "2026.12.3"
    )


def test_next_version_newer_utc_month_resets_micro() -> None:
    # Highest is 2026.9.9; today is 2026-10-01 UTC -> 2026.10.0, not 2026.9.10.
    tags = ["data-2026.9.0", "data-2026.9.9"]
    assert _next(file_value="2026.9.9", tags=tags, date="20261001") == "2026.10.0"


def test_next_version_newer_year_resets_micro() -> None:
    tags = ["data-2026.12.5"]
    assert _next(file_value="2026.12.5", tags=tags, date="20270101") == "2027.1.0"


def test_next_version_numeric_ordering_within_year() -> None:
    # 2026.10.0 must beat 2026.9.3 (numeric, not lexical).
    tags = ["data-2026.9.3", "data-2026.10.0"]
    # UTC is December: newer month -> 2026.12.0 (not 2026.10.1).
    assert _next(file_value="2026.10.0", tags=tags, date="20261207") == "2026.12.0"


def test_next_version_rejects_padded_spelling_in_tombstones() -> None:
    with pytest.raises(dr.DataReleaseError) as exc:
        _next(
            file_value=None,
            tags=[],
            date="20260115",
            tombstoned=["data-2026.01.0"],
        )
    assert "2026.1.0" in str(exc.value)


# ── JSON pointer: read / write bytes preserved ──────────────────────────────


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_read_pointer_root_scalar(tmp_path: Path) -> None:
    path = _write(tmp_path, "d.json", '{\n  "data_version": "2026.12.0"\n}\n')
    assert dr.read_json_pointer(path, "/data_version") == "2026.12.0"


def test_read_pointer_nested(tmp_path: Path) -> None:
    text = json.dumps({"release": {"data": {"version": "2026.11.0"}}}, indent=2) + "\n"
    path = _write(tmp_path, "d.json", text)
    assert dr.read_json_pointer(path, "/release/data/version") == "2026.11.0"


def test_read_pointer_escaped_slash_and_tilde(tmp_path: Path) -> None:
    # Key with "/" is encoded as ~1, with "~" as ~0.
    text = json.dumps({"a/b": {"c~d": "2026.3.0"}}) + "\n"
    path = _write(tmp_path, "d.json", text)
    assert dr.read_json_pointer(path, "/a~1b/c~0d") == "2026.3.0"


def test_read_pointer_array_index(tmp_path: Path) -> None:
    text = json.dumps({"versions": ["2026.1.0", "2026.2.0", "2026.3.0"]}) + "\n"
    path = _write(tmp_path, "d.json", text)
    assert dr.read_json_pointer(path, "/versions/2") == "2026.3.0"


def test_read_pointer_rejects_non_string(tmp_path: Path) -> None:
    text = '{"data_version": 123}\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError):
        dr.read_json_pointer(path, "/data_version")


def test_read_pointer_missing_key(tmp_path: Path) -> None:
    text = '{"data_version": "2026.1.0"}\n'
    path = _write(tmp_path, "d.json", text)
    with pytest.raises(dr.DataReleaseError):
        dr.read_json_pointer(path, "/missing")


@pytest.mark.parametrize(
    "before",
    [
        # Compact.
        '{"data_version":"2026.12.0","other":1}\n',
        # Indent 2 with trailing newline.
        '{\n  "data_version": "2026.12.0",\n  "other": 1\n}\n',
        # Indent 4, key order preserved.
        '{\n    "other": 1,\n    "data_version": "2026.12.0"\n}\n',
        # No trailing newline.
        '{"data_version":"2026.12.0"}',
        # CRLF line endings.
        '{\r\n  "data_version": "2026.12.0"\r\n}\r\n',
        # Extra whitespace around the value.
        '{\n  "data_version"   :    "2026.12.0"  ,\n  "x": 2\n}\n',
    ],
)
def test_write_pointer_preserves_bytes(tmp_path: Path, before: str) -> None:
    path = tmp_path / "d.json"
    # read_bytes / write_bytes so CRLF cases survive universal-newline
    # translation on both ends of the test.
    path.write_bytes(before.encode("utf-8"))
    dr.write_json_pointer(path, "/data_version", "2026.12.1")
    after = path.read_bytes().decode("utf-8")
    # Only the scalar changed; everything else is byte-identical.
    expected = before.replace("2026.12.0", "2026.12.1", 1)
    assert after == expected


def test_write_pointer_nested_preserves_bytes(tmp_path: Path) -> None:
    before = '{\n  "release": {\n    "data": {\n      "version": "2026.11.0"\n    }\n  }\n}\n'
    path = _write(tmp_path, "d.json", before)
    dr.write_json_pointer(path, "/release/data/version", "2026.12.0")
    after = path.read_text(encoding="utf-8")
    assert after == before.replace("2026.11.0", "2026.12.0", 1)


def test_write_pointer_escaped_keys_preserves_bytes(tmp_path: Path) -> None:
    before = '{\n  "a/b": {\n    "c~d": "2026.3.0"\n  }\n}\n'
    path = _write(tmp_path, "d.json", before)
    dr.write_json_pointer(path, "/a~1b/c~0d", "2026.3.1")
    after = path.read_text(encoding="utf-8")
    assert after == before.replace("2026.3.0", "2026.3.1", 1)


def test_write_pointer_rejects_bad_version(tmp_path: Path) -> None:
    before = '{"data_version": "2026.12.0"}\n'
    path = _write(tmp_path, "d.json", before)
    with pytest.raises(dr.DataReleaseError):
        dr.write_json_pointer(path, "/data_version", "2026.01.0")
    # File is untouched on failure.
    assert path.read_text(encoding="utf-8") == before


# ── check_tag (pure) ────────────────────────────────────────────────────────


def test_check_tag_accepts_newer_tag() -> None:
    result = dr.check_tag(
        tag="data-2026.12.1",
        file_value="2026.12.1",
        tags=["data-2026.12.0", "data-2026.11.9"],
        tag_prefix="data-",
        today=(2026, 12, 7),
    )
    assert result.ok and not result.warnings


def test_check_tag_rejects_mismatched_tag() -> None:
    result = dr.check_tag(
        tag="data-2026.12.2",
        file_value="2026.12.1",
        tags=["data-2026.12.0"],
        tag_prefix="data-",
        today=(2026, 12, 7),
    )
    assert not result.ok
    assert "does not equal" in result.reason.lower() or "match" in result.reason.lower()


def test_check_tag_rejects_not_newer() -> None:
    result = dr.check_tag(
        tag="data-2026.12.0",
        file_value="2026.12.0",
        tags=["data-2026.12.5"],
        tag_prefix="data-",
        today=(2026, 12, 7),
    )
    assert not result.ok


def test_check_tag_stale_month_warns_only() -> None:
    result = dr.check_tag(
        tag="data-2026.9.0",
        file_value="2026.9.0",
        tags=[],
        tag_prefix="data-",
        today=(2026, 12, 7),  # 3 months later
    )
    assert result.ok
    assert result.warnings
    assert any("stale" in w.lower() for w in result.warnings)


def test_check_tag_rejects_padded_spelling() -> None:
    result = dr.check_tag(
        tag="data-2026.01.0",
        file_value="2026.01.0",
        tags=[],
        tag_prefix="data-",
        today=(2026, 1, 15),
    )
    assert not result.ok


def test_check_tag_rejects_wrong_prefix() -> None:
    result = dr.check_tag(
        tag="v2026.12.1",
        file_value="2026.12.1",
        tags=[],
        tag_prefix="data-",
        today=(2026, 12, 7),
    )
    assert not result.ok


# ── CLI: subcommand wiring, stdin, exit codes ───────────────────────────────


def _run(
    argv: list[str],
    *,
    stdin: str = "",
    env: dict[str, str] | None = None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> tuple[int, str, str]:
    """Invoke ``data_release.main`` with isolated stdio and env."""
    stdout = io.StringIO()
    stderr = io.StringIO()
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    monkeypatch.setattr("sys.stdout", stdout)
    monkeypatch.setattr("sys.stderr", stderr)
    monkeypatch.chdir(tmp_path)
    for key in [
        "DEVKIT_DATA_VERSION_SOURCE",
        "DEVKIT_DATA_TAG_PREFIX",
    ]:
        monkeypatch.delenv(key, raising=False)
    if env:
        for key, value in env.items():
            monkeypatch.setenv(key, value)
    code = dr.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


@pytest.fixture
def source_file(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "catalog.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        '{\n  "data_version": "2026.11.0"\n}\n',
        encoding="utf-8",
    )
    return path


def test_cli_get_from_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    code, out, err = _run(
        ["version", "get"],
        env={"DEVKIT_DATA_VERSION_SOURCE": "data/catalog.json#/data_version"},
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0, err
    assert "version=2026.11.0" in out


def test_cli_get_from_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    code, out, _ = _run(
        ["version", "get", "--source", "data/catalog.json#/data_version"],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "version=2026.11.0" in out


def test_cli_get_from_vig_os(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    (tmp_path / ".vig-os").write_text(
        "DEVKIT_DATA_VERSION_SOURCE=data/catalog.json#/data_version\n",
        encoding="utf-8",
    )
    code, out, _ = _run(
        ["version", "get"],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "version=2026.11.0" in out


def test_cli_get_flag_beats_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "a.json").write_text('{"v": "2026.1.0"}\n', encoding="utf-8")
    (tmp_path / "b.json").write_text('{"v": "2026.2.0"}\n', encoding="utf-8")
    code, out, _ = _run(
        ["version", "get", "--source", "b.json#/v"],
        env={"DEVKIT_DATA_VERSION_SOURCE": "a.json#/v"},
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "version=2026.2.0" in out


def test_cli_get_missing_source_is_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, _, err = _run(
        ["version", "get"],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 2
    assert "DEVKIT_DATA_VERSION_SOURCE" in err


def test_cli_get_bad_source_format_is_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, _, err = _run(
        ["version", "get", "--source", "data/catalog.json"],  # no '#'
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 2
    assert "#" in err or "pointer" in err.lower()


def test_cli_get_missing_file_is_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, _, err = _run(
        ["version", "get", "--source", "nope.json#/v"],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 2
    assert "nope.json" in err


def test_cli_get_invariant_failure_on_padded_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "data.json").write_text('{"v": "2026.01.0"}\n', encoding="utf-8")
    code, _, err = _run(
        ["version", "get", "--source", "data.json#/v"],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 1
    assert "2026.1.0" in err


def test_cli_next_rolls_over_dec_to_jan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    stdin = "data-2026.12.0\ndata-2026.12.3\n"
    code, out, _ = _run(
        [
            "version",
            "next",
            "--source",
            "data/catalog.json#/data_version",
            "--date",
            "20270104",
        ],
        stdin=stdin,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "version=2027.1.0" in out
    assert "tag=data-2027.1.0" in out


def test_cli_next_respects_tag_prefix_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    code, out, _ = _run(
        [
            "version",
            "next",
            "--source",
            "data/catalog.json#/data_version",
            "--date",
            "20261207",
        ],
        stdin="ds-2026.12.0\n",
        env={"DEVKIT_DATA_TAG_PREFIX": "ds-"},
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "version=2026.12.1" in out
    assert "tag=ds-2026.12.1" in out


def test_cli_next_reads_tombstones_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    tomb = tmp_path / "tombstones.txt"
    tomb.write_text("data-2026.11.1\ndata-2026.11.2\n", encoding="utf-8")
    code, out, _ = _run(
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
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "version=2026.11.3" in out


def test_cli_next_bad_date_is_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    code, _, err = _run(
        [
            "version",
            "next",
            "--source",
            "data/catalog.json#/data_version",
            "--date",
            "2027-01-04",
        ],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 2
    assert "date" in err.lower()


def test_cli_write_round_trips(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    before = source_file.read_text(encoding="utf-8")
    code, out, _ = _run(
        [
            "version",
            "write",
            "2026.12.0",
            "--source",
            "data/catalog.json#/data_version",
        ],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "version=2026.12.0" in out
    after = source_file.read_text(encoding="utf-8")
    assert after == before.replace("2026.11.0", "2026.12.0", 1)


def test_cli_write_rejects_invalid_version_as_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    before = source_file.read_text(encoding="utf-8")
    code, _, err = _run(
        [
            "version",
            "write",
            "2026.01.0",
            "--source",
            "data/catalog.json#/data_version",
        ],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 2
    assert "2026.1.0" in err
    # File untouched.
    assert source_file.read_text(encoding="utf-8") == before


def test_cli_check_accepts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    source_file.write_text('{"data_version": "2026.12.1"}\n', encoding="utf-8")
    code, out, err = _run(
        [
            "version",
            "check",
            "--tag",
            "data-2026.12.1",
            "--source",
            "data/catalog.json#/data_version",
            "--today",
            "20261207",
        ],
        stdin="data-2026.12.0\ndata-2026.11.9\n",
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0, err
    assert "tag=data-2026.12.1" in out


def test_cli_check_rejects_not_newer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    source_file.write_text('{"data_version": "2026.12.0"}\n', encoding="utf-8")
    code, _, err = _run(
        [
            "version",
            "check",
            "--tag",
            "data-2026.12.0",
            "--source",
            "data/catalog.json#/data_version",
            "--today",
            "20261207",
        ],
        stdin="data-2026.12.5\n",
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 1
    assert "newer" in err.lower()


def test_cli_check_rejects_file_tag_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    source_file.write_text('{"data_version": "2026.12.1"}\n', encoding="utf-8")
    code, _, err = _run(
        [
            "version",
            "check",
            "--tag",
            "data-2026.12.2",
            "--source",
            "data/catalog.json#/data_version",
            "--today",
            "20261207",
        ],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 1
    assert "2026.12.1" in err or "data_version" in err.lower()


def test_cli_check_stale_month_is_warning_not_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_file: Path
) -> None:
    source_file.write_text('{"data_version": "2026.9.0"}\n', encoding="utf-8")
    code, out, err = _run(
        [
            "version",
            "check",
            "--tag",
            "data-2026.9.0",
            "--source",
            "data/catalog.json#/data_version",
            "--today",
            "20261207",
        ],
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )
    assert code == 0
    assert "tag=data-2026.9.0" in out
    assert "stale" in err.lower()


def test_cli_usage_error_on_bad_subcommand(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # argparse would raise SystemExit(2) for a usage error; main() catches
    # it and returns the same code so callers can introspect it.
    code, _, err = _run(
        ["version", "bogus"], monkeypatch=monkeypatch, tmp_path=tmp_path
    )
    assert code == 2
    assert err  # argparse's own usage line went to stderr


# ── Console script entry point ──────────────────────────────────────────────


def test_main_zero_args_prints_usage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, _, err = _run([], monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert code == 2
    assert "usage" in err.lower()
