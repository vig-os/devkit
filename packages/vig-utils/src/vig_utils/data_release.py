"""The ``data-release`` CLI: version subcommands (vig-os/devkit #1754).

A devkit consumer that opts in to the data-release lane (see
``docs/rfcs/ADR-data-release-lane.md``) publishes CalVer ``YYYY.M.MICRO``
data tags from a scalar in a committed file. This module holds the lane's
tool: a single console script with argparse subparsers that later rounds
extend (``package`` / ``sign`` / ``verify`` / ``reconcile`` / ``preflight``).
This round implements the ``version`` group only::

    data-release version get
    data-release version next [--date YYYYMMDD]
    data-release version write <v>
    data-release version check --tag T

Design notes for the follow-up (package/verify) agent:

- The pure core (``parse_calver`` / ``next_version`` / ``check_tag``) is
  kept IO-free so packaging and verification can reuse it (verify checks
  the trusted comment's version against the manifest's version, and
  packaging stamps the version into the manifest; both need the parser).
- The source lookup (``resolve_source`` -> ``(path, pointer)``) and the
  prefix lookup (``resolve_tag_prefix``) are the only ``.vig-os`` /
  env readers in the module. New subcommands reuse them; do not
  duplicate.
- ``read_json_pointer`` / ``write_json_pointer`` navigate RFC 6901 JSON
  pointers over a committed file; the writer rewrites only the pointed-at
  scalar and leaves the rest of the file byte-for-byte unchanged. The
  package manifest will not go through this writer (it is emitted whole
  with canonical JSON), but ``reconcile`` will want ``read_json_pointer``.
- Exit codes: ``0`` ok, ``1`` invariant failure (bad data on disk /
  tag-not-newer / spelling violation), ``2`` usage or config error.
  ``verify`` will add ``3`` for incomplete (ADR §5); this module never
  returns that.
- Machine output goes to stdout as ``key=value`` lines ready for
  ``$GITHUB_OUTPUT``; human messages go to stderr.

Refs: #1754
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


DEFAULT_TAG_PREFIX = "data-"
SOURCE_ENV = "DEVKIT_DATA_VERSION_SOURCE"
TAG_PREFIX_ENV = "DEVKIT_DATA_TAG_PREFIX"

# CalVer: YYYY.M.MICRO -- never zero-padded. Month 1..12, micro >= 0 (no
# leading zeros except "0" itself). ADR §2.
_CALVER_RE = re.compile(r"\A(\d{4})\.([1-9]|1[0-2])\.(0|[1-9]\d*)\Z", re.ASCII)
_DATE_RE = re.compile(r"\A\d{8}\Z", re.ASCII)


class DataReleaseError(Exception):
    """A data-release operation hit an invariant it refuses to cross."""


class ConfigError(DataReleaseError):
    """Usage or configuration is wrong; the operation never ran."""


# ────────────────────────────────────────────────────────────────────────────
# Pure core: CalVer parse / compare / next / check
# ────────────────────────────────────────────────────────────────────────────


def parse_calver(spelling: str) -> tuple[int, int, int]:
    """Parse ``YYYY.M.MICRO`` into ``(year, month, micro)``.

    Zero-padded input (``2026.01.0``, ``2026.9.03``) is rejected with the
    correct spelling named in the error -- a forward-only lane never
    accepts two spellings of the same version (ADR §2).
    """
    if not isinstance(spelling, str) or not _CALVER_RE.match(spelling):
        suggestion = _suggest_calver(spelling)
        hint = f" (did you mean '{suggestion}'?)" if suggestion else ""
        raise DataReleaseError(
            f"Invalid data version spelling: {spelling!r}{hint}; expected "
            "YYYY.M.MICRO with no zero-padding (e.g. '2026.1.0', not "
            "'2026.01.0')"
        )
    year, month, micro = (int(p) for p in spelling.split("."))
    return (year, month, micro)


def _suggest_calver(spelling: object) -> str | None:
    """Return the canonical spelling when ``spelling`` is only mis-padded."""
    if not isinstance(spelling, str):
        return None
    parts = spelling.split(".")
    if len(parts) != 3:
        return None
    year, month, micro = parts
    if not (year.isdigit() and month.isdigit() and micro.isdigit()):
        return None
    year_i, month_i, micro_i = int(year), int(month), int(micro)
    if not (1 <= month_i <= 12) or micro_i < 0 or len(year) != 4:
        return None
    canonical = f"{year_i}.{month_i}.{micro_i}"
    return canonical if canonical != spelling else None


def _parse_date(date: str) -> tuple[int, int, int]:
    """Parse a ``YYYYMMDD`` stamp into ``(year, month, day)``."""
    if not isinstance(date, str) or not _DATE_RE.match(date):
        raise ConfigError(f"Invalid date {date!r}: expected YYYYMMDD")
    try:
        parsed = datetime.strptime(date, "%Y%m%d").replace(tzinfo=UTC)
    except ValueError as error:
        raise ConfigError(f"Invalid date {date!r}: {error}") from error
    return (parsed.year, parsed.month, parsed.day)


def _collect_versions(
    file_value: str | None,
    tags: Iterable[str],
    tombstoned: Iterable[str],
    tag_prefix: str,
) -> list[tuple[int, int, int]]:
    """Every (year, month, micro) that already counts as used.

    Bad lines are ignored silently *for stdin tags only*: a hand-edited
    file value or tombstone list must be canonical. ADR §2.
    """
    seen: set[tuple[int, int, int]] = set()
    if file_value is not None and file_value != "":
        seen.add(parse_calver(file_value))
    for tag in tags:
        parsed = _parse_tag(tag, tag_prefix)
        if parsed is not None:
            seen.add(parsed)
    for tag in tombstoned:
        if not tag.strip():
            continue
        parsed = _parse_tag(tag, tag_prefix, strict=True)
        if parsed is not None:
            seen.add(parsed)
    return sorted(seen)


def _parse_tag(
    tag: str, tag_prefix: str, *, strict: bool = False
) -> tuple[int, int, int] | None:
    """Return the CalVer of ``tag`` or ``None`` if it is not a data tag.

    ``strict=True`` raises on a well-shaped but malformed version (used for
    the tombstone list, where the operator typed the names); ``False``
    silently skips (stdin may carry adjacent code tags).
    """
    tag = tag.strip()
    if not tag or not tag.startswith(tag_prefix):
        return None
    body = tag[len(tag_prefix) :]
    if not _CALVER_RE.match(body):
        if strict:
            parse_calver(body)  # raises with the suggestion
        return None
    return parse_calver(body)


def next_version(
    *,
    file_value: str | None,
    tags: Iterable[str],
    date: str,
    tag_prefix: str = DEFAULT_TAG_PREFIX,
    tombstoned: Iterable[str] = (),
) -> str:
    """Compute the next data version.

    - If the current UTC (year, month) is newer than the highest version,
      the next version is ``Y.M.0``.
    - Otherwise it is that month's highest MICRO + 1.
    - Gaps are never refilled (ADR §2).
    """
    today = _parse_date(date)
    year, month, _ = today
    versions = _collect_versions(file_value, tags, tombstoned, tag_prefix)
    if not versions:
        return f"{year}.{month}.0"
    highest = versions[-1]
    if (year, month) > (highest[0], highest[1]):
        return f"{year}.{month}.0"
    return f"{highest[0]}.{highest[1]}.{highest[2] + 1}"


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    reason: str = ""
    warnings: tuple[str, ...] = field(default_factory=tuple)


def check_tag(
    *,
    tag: str,
    file_value: str,
    tags: Iterable[str],
    tag_prefix: str,
    today: tuple[int, int, int],
) -> CheckResult:
    """``validate`` step: tag matches file, is well-spelled, and strictly newest."""
    if not tag.startswith(tag_prefix):
        return CheckResult(
            ok=False,
            reason=(
                f"Tag {tag!r} does not start with configured prefix {tag_prefix!r}"
            ),
        )
    tag_body = tag[len(tag_prefix) :]
    try:
        tag_version = parse_calver(tag_body)
    except DataReleaseError as error:
        return CheckResult(ok=False, reason=str(error))
    try:
        parse_calver(file_value)
    except DataReleaseError as error:
        return CheckResult(ok=False, reason=str(error))
    if tag_body != file_value:
        return CheckResult(
            ok=False,
            reason=(
                f"Tag {tag!r} does not equal {tag_prefix}{file_value}: the "
                "file's claimed data_version and the pushed tag must match"
            ),
        )
    for other in tags:
        parsed = _parse_tag(other, tag_prefix)
        if parsed is None or other.strip() == tag:
            continue
        if parsed >= tag_version:
            return CheckResult(
                ok=False,
                reason=(
                    f"Tag {tag!r} is not strictly newer than published "
                    f"{other.strip()!r} (versions compare as integer tuples)"
                ),
            )
    warnings: list[str] = []
    if (today[0], today[1]) > (tag_version[0], tag_version[1]):
        warnings.append(
            f"Data version {tag_body} is in a stale UTC month "
            f"(today is {today[0]}-{today[1]:02d}); the identifier is "
            "still valid"
        )
    return CheckResult(ok=True, warnings=tuple(warnings))


# ────────────────────────────────────────────────────────────────────────────
# IO: ``.vig-os`` / env lookup
# ────────────────────────────────────────────────────────────────────────────


def _manifest_value(key: str, root: Path | None = None) -> str:
    """Read ``key`` from ``.vig-os`` in ``root`` (default cwd).

    Shaped like ``vig_utils.typst_guard.manifest_value`` (quoted values
    supported via ``shlex``) but with ``comments=False``: a '#' in the
    value is a JSON pointer separator, not a comment start. A whole-line
    shell comment is still skipped. Kept local rather than imported from
    ``typst_guard`` so that module's Typst imports stay out of the data
    lane's dependency set.
    """
    manifest = (root or Path.cwd()) / ".vig-os"
    if not manifest.exists():
        return ""
    for line in manifest.read_text(encoding="utf-8").splitlines():
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(key + "="):
            value = stripped.split("=", 1)[1]
            return " ".join(shlex.split(value, comments=False))
    return ""


def resolve_source(flag: str | None, root: Path | None = None) -> tuple[Path, str]:
    """Resolve ``<path>#<pointer>`` from ``--source`` > env > ``.vig-os``.

    Returns the path (as a ``Path`` relative to ``root`` / cwd) and the
    RFC 6901 pointer string.
    """
    raw = flag or os.environ.get(SOURCE_ENV) or _manifest_value(SOURCE_ENV, root=root)
    if not raw:
        raise ConfigError(
            f"{SOURCE_ENV} is not set (pass --source, export the env var, "
            "or add it to .vig-os)"
        )
    if "#" not in raw:
        raise ConfigError(
            f"{SOURCE_ENV}={raw!r}: expected '<repo-relative path>#"
            "<RFC 6901 JSON pointer>' (e.g. 'data/catalog.json#/data_version')"
        )
    path_str, pointer = raw.split("#", 1)
    if not path_str or not pointer:
        raise ConfigError(
            f"{SOURCE_ENV}={raw!r}: path and pointer must both be non-empty"
        )
    if not pointer.startswith("/"):
        raise ConfigError(
            f"{SOURCE_ENV}={raw!r}: JSON pointer must start with '/' (RFC 6901)"
        )
    path = (
        (root or Path.cwd()) / path_str
        if Path(path_str).is_absolute() is False
        else Path(path_str)
    )
    # Use a repo-relative path verbatim when no root is given.
    if root is None and not Path(path_str).is_absolute():
        path = Path(path_str)
    return path, pointer


def resolve_tag_prefix(flag: str | None, root: Path | None = None) -> str:
    """Resolve the data tag prefix from ``--tag-prefix`` > env > ``.vig-os``."""
    value = (
        flag
        or os.environ.get(TAG_PREFIX_ENV)
        or _manifest_value(TAG_PREFIX_ENV, root=root)
    )
    return value or DEFAULT_TAG_PREFIX


# ────────────────────────────────────────────────────────────────────────────
# IO: JSON pointer read / write (byte-preserving)
# ────────────────────────────────────────────────────────────────────────────


def _unescape_pointer_segment(segment: str) -> str:
    """RFC 6901: ``~1`` -> ``/``, ``~0`` -> ``~``, in that order."""
    return segment.replace("~1", "/").replace("~0", "~")


def _parse_pointer(pointer: str) -> list[str]:
    """RFC 6901: '' is the root; '/a/b' -> ['a', 'b']; escapes decoded."""
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise ConfigError(
            f"Invalid JSON pointer {pointer!r}: must start with '/' (RFC 6901)"
        )
    return [_unescape_pointer_segment(s) for s in pointer[1:].split("/")]


def read_json_pointer(path: Path, pointer: str) -> str:
    """Read the scalar string at ``pointer`` in the JSON file at ``path``."""
    if not path.exists():
        raise ConfigError(f"Source file does not exist: {path}")
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise DataReleaseError(
            f"{path}: not valid JSON ({error.msg} at line {error.lineno})"
        ) from error
    cursor: object = obj
    for segment in _parse_pointer(pointer):
        if isinstance(cursor, list):
            try:
                index = int(segment)
            except ValueError as error:
                raise DataReleaseError(
                    f"{path}#{pointer}: segment {segment!r} is not a valid array index"
                ) from error
            if not 0 <= index < len(cursor):
                raise DataReleaseError(f"{path}#{pointer}: index {index} out of range")
            cursor = cursor[index]
        elif isinstance(cursor, dict):
            if segment not in cursor:
                raise DataReleaseError(f"{path}#{pointer}: key {segment!r} not found")
            cursor = cursor[segment]
        else:
            raise DataReleaseError(
                f"{path}#{pointer}: cannot descend into non-container"
            )
    if not isinstance(cursor, str):
        raise DataReleaseError(
            f"{path}#{pointer}: value is {type(cursor).__name__}, not a string"
        )
    return cursor


def _skip_ws(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t\n\r":
        i += 1
    return i


def _locate_scalar(text: str, pointer: str) -> tuple[int, int]:
    """Return the ``(start, end)`` byte offsets of the scalar at ``pointer``.

    We parse one JSON token at a time (whitespace, strings, brackets) and
    descend through the pointer, using ``json.JSONDecoder.raw_decode`` to
    skip over values whose shape we do not need to inspect. The returned
    span is the whole scalar token (quotes included for strings); the
    rewrite replaces exactly those bytes.
    """
    decoder = json.JSONDecoder()
    segments = _parse_pointer(pointer)
    i = _skip_ws(text, 0)
    for segment in segments:
        if i >= len(text):
            raise DataReleaseError(f"JSON pointer {pointer!r}: ran off end of document")
        if text[i] == "{":
            i = _find_object_value_start(text, i, segment, pointer)
        elif text[i] == "[":
            i = _find_array_value_start(text, i, segment, pointer, decoder)
        else:
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: expected container at position "
                f"{i}, saw {text[i]!r}"
            )
        i = _skip_ws(text, i)
    value_start = i
    try:
        _, value_end = decoder.raw_decode(text, i)
    except json.JSONDecodeError as error:
        raise DataReleaseError(
            f"JSON pointer {pointer!r}: could not parse value at position "
            f"{i} ({error.msg})"
        ) from error
    return value_start, value_end


def _find_object_value_start(text: str, start: int, segment: str, pointer: str) -> int:
    """Given ``text[start] == '{'``, return the start offset of segment's value."""
    decoder = json.JSONDecoder()
    i = _skip_ws(text, start + 1)
    while i < len(text) and text[i] != "}":
        if text[i] != '"':
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: expected string key at position "
                f"{i}, saw {text[i]!r}"
            )
        key, i = json.decoder.scanstring(text, i + 1)
        i = _skip_ws(text, i)
        if i >= len(text) or text[i] != ":":
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: expected ':' at position {i}"
            )
        i = _skip_ws(text, i + 1)
        if key == segment:
            return i
        _, i = decoder.raw_decode(text, i)
        i = _skip_ws(text, i)
        if i < len(text) and text[i] == ",":
            i = _skip_ws(text, i + 1)
    raise DataReleaseError(
        f"JSON pointer {pointer!r}: key {segment!r} not found in object"
    )


def _find_array_value_start(
    text: str,
    start: int,
    segment: str,
    pointer: str,
    decoder: json.JSONDecoder,
) -> int:
    """Given ``text[start] == '['``, return the start offset of index segment."""
    try:
        target = int(segment)
    except ValueError as error:
        raise DataReleaseError(
            f"JSON pointer {pointer!r}: segment {segment!r} is not an array index"
        ) from error
    i = _skip_ws(text, start + 1)
    for _ in range(target):
        if i >= len(text) or text[i] == "]":
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: array index {target} out of range"
            )
        _, i = decoder.raw_decode(text, i)
        i = _skip_ws(text, i)
        if i < len(text) and text[i] == ",":
            i = _skip_ws(text, i + 1)
    if i >= len(text) or text[i] == "]":
        raise DataReleaseError(
            f"JSON pointer {pointer!r}: array index {target} out of range"
        )
    return i


def write_json_pointer(path: Path, pointer: str, new_value: str) -> None:
    """Rewrite only the scalar at ``pointer`` in ``path``.

    The new value is validated as CalVer first (so we never leave the file
    in an inconsistent state), then the token span is located in the raw
    text and those bytes are replaced. Everything else -- indentation,
    key order, trailing newline, CRLF line endings, extra whitespace -- is
    preserved byte for byte. A failure before the write leaves the file
    untouched.
    """
    try:
        parse_calver(new_value)  # may raise DataReleaseError; file untouched
    except DataReleaseError as error:
        raise ConfigError(str(error)) from error
    if not path.exists():
        raise ConfigError(f"Source file does not exist: {path}")
    # Read / write the raw bytes so that CRLF, trailing newlines and other
    # whitespace survive the rewrite byte-for-byte. ``Path.read_text``
    # with the default ``newline=None`` translates ``\r\n`` to ``\n``.
    raw_bytes = path.read_bytes()
    raw = raw_bytes.decode("utf-8")
    start, end = _locate_scalar(raw, pointer)
    # Must be a string scalar (quoted).
    if not (raw[start] == '"' and raw[end - 1] == '"'):
        raise DataReleaseError(
            f"{path}#{pointer}: refusing to rewrite non-string scalar "
            f"({raw[start:end]!r})"
        )
    new_text = raw[:start] + json.dumps(new_value) + raw[end:]
    path.write_bytes(new_text.encode("utf-8"))


# ────────────────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="data-release",
        description=(
            "Manage the data release lane (ADR-data-release-lane). This "
            "build ships the 'version' subcommand group; packaging, "
            "signing, verification and reconcile land in a follow-up."
        ),
    )
    subparsers = parser.add_subparsers(dest="group", required=True)

    version = subparsers.add_parser(
        "version",
        help="Read, compute, write or validate the data version",
    )
    version_subs = version.add_subparsers(dest="action", required=True)

    def _add_source(sp: argparse.ArgumentParser) -> None:
        sp.add_argument(
            "--source",
            default=None,
            help=(
                "'<repo-relative path>#<RFC 6901 JSON pointer>' (overrides "
                f"${SOURCE_ENV} and .vig-os)"
            ),
        )

    def _add_tag_prefix(sp: argparse.ArgumentParser) -> None:
        sp.add_argument(
            "--tag-prefix",
            default=None,
            help=f"Data tag prefix (overrides ${TAG_PREFIX_ENV}; default 'data-')",
        )

    get_p = version_subs.add_parser("get", help="Print the claimed data version")
    _add_source(get_p)

    next_p = version_subs.add_parser(
        "next", help="Print the next data version from stdin tags + file"
    )
    _add_source(next_p)
    _add_tag_prefix(next_p)
    next_p.add_argument(
        "--date",
        default=None,
        help="UTC date YYYYMMDD (default: today)",
    )
    next_p.add_argument(
        "--tombstoned",
        default=None,
        help="Optional path to a newline list of tombstoned tag names",
    )

    write_p = version_subs.add_parser(
        "write", help="Rewrite the file scalar to <version>"
    )
    write_p.add_argument("value", help="New CalVer value, e.g. 2026.12.0")
    _add_source(write_p)

    check_p = version_subs.add_parser(
        "check",
        help=(
            "Validate a tag against the file and the other published data tags on stdin"
        ),
    )
    check_p.add_argument("--tag", required=True, help="The tag to validate")
    _add_source(check_p)
    _add_tag_prefix(check_p)
    check_p.add_argument(
        "--today",
        default=None,
        help="UTC date YYYYMMDD for the stale-month check (default: today)",
    )

    return parser


def _today() -> str:
    return datetime.now(UTC).strftime("%Y%m%d")


def _read_lines(stream: object) -> list[str]:
    return [line.rstrip("\n").rstrip("\r") for line in stream if line.strip()]


def _read_tombstones(path_str: str | None) -> list[str]:
    if path_str is None:
        return []
    path = Path(path_str)
    if not path.exists():
        raise ConfigError(f"--tombstoned file does not exist: {path}")
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _cmd_get(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    value = read_json_pointer(path, pointer)
    parse_calver(value)  # validate spelling
    print(f"version={value}")
    return 0


def _cmd_next(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    tag_prefix = resolve_tag_prefix(args.tag_prefix)
    try:
        file_value = read_json_pointer(path, pointer)
    except ConfigError:
        raise
    except DataReleaseError:
        file_value = None  # file may not yet carry a version
    tags = _read_lines(sys.stdin)
    tombstoned = _read_tombstones(args.tombstoned)
    date = args.date or _today()
    nxt = next_version(
        file_value=file_value,
        tags=tags,
        date=date,
        tag_prefix=tag_prefix,
        tombstoned=tombstoned,
    )
    print(f"version={nxt}")
    print(f"tag={tag_prefix}{nxt}")
    return 0


def _cmd_write(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    write_json_pointer(path, pointer, args.value)
    print(f"version={args.value}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    tag_prefix = resolve_tag_prefix(args.tag_prefix)
    file_value = read_json_pointer(path, pointer)
    today = _parse_date(args.today or _today())
    tags = _read_lines(sys.stdin)
    result = check_tag(
        tag=args.tag,
        file_value=file_value,
        tags=tags,
        tag_prefix=tag_prefix,
        today=today,
    )
    for warning in result.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    if not result.ok:
        print(f"ERROR: {result.reason}", file=sys.stderr)
        return 1
    print(f"version={args.tag[len(tag_prefix) :]}")
    print(f"tag={args.tag}")
    return 0


_ACTIONS = {
    ("version", "get"): _cmd_get,
    ("version", "next"): _cmd_next,
    ("version", "write"): _cmd_write,
    ("version", "check"): _cmd_check,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    # Treat argparse's own SystemExit on missing/unknown subcommand as
    # exit-code 2 (usage error), matching the module's exit-code contract.
    # A real ``--help`` still exits 0 via SystemExit; we honour that too.
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        # argparse already printed usage or help text on stderr/stdout.
        code = error.code
        return code if isinstance(code, int) else 2
    handler = _ACTIONS.get((args.group, args.action))
    if handler is None:  # pragma: no cover -- argparse rejects first
        parser.error(f"unknown command: {args.group} {args.action}")
    try:
        return handler(args)
    except ConfigError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    except DataReleaseError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
