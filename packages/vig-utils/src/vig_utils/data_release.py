"""The ``data-release`` CLI (vig-os/devkit #1754).

A devkit consumer that opts in to the data-release lane (see
``docs/rfcs/ADR-data-release-lane.md``) publishes CalVer ``YYYY.M.MICRO``
data tags from a scalar in a committed file. This module holds the lane's
tool: a single console script with argparse subparsers covering the
whole ADR §5 contract::

    data-release version {get,next,write,check}
    data-release package <outdir> --version V --tag T --repo R [--min-files N]
    data-release sign <outdir> --secret-key FILE [--password-env VAR] [--pubkey FILE]
    data-release verify <target> [--pubkey FILE] [--offline]
                                 [--extracted DIR] [--partial]
                                 [--json] [--repo R]
    data-release reconcile [--report FILE] [--repo R]
    data-release preflight [--repo R]

Signing uses a committed public key (default
``docs/security/data-signing-key.pub``, overridable with
``DEVKIT_DATA_PUBKEY`` or ``--pubkey``). The signing secret is passed as
a path on disk via ``--secret-key``; the workflow is expected to source
it from ``DATA_SIGNING_KEY`` (with an optional
``DATA_SIGNING_KEY_PASSWORD`` for encrypted keys). A manifest signature
that fails to verify against the committed key fails the job before
anything is uploaded (ADR §3).

Exit codes:

- ``0`` ok.
- ``1`` invariant failure, tampering, or a hard gate (file-count floor,
  size ceiling, path safety, set equality, digest mismatch, replay).
- ``2`` usage or configuration error.
- ``3`` ``verify --partial --extracted DIR`` saw missing but not
  tampered files (the consumer has a partial extraction).

Machine output goes to stdout as ``key=value`` lines ready for
``$GITHUB_OUTPUT``; human messages go to stderr.

Refs: #1754
"""

from __future__ import annotations

import argparse
import compression.zstd
import hashlib
import json
import os
import re
import shlex
import shutil
import stat as stat_mod
import subprocess
import sys
import tarfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


DEFAULT_TAG_PREFIX = "data-"
SOURCE_ENV = "DEVKIT_DATA_VERSION_SOURCE"
TAG_PREFIX_ENV = "DEVKIT_DATA_TAG_PREFIX"
PUBKEY_ENV = "DEVKIT_DATA_PUBKEY"
DEFAULT_PUBKEY_PATH = "docs/security/data-signing-key.pub"
SIGNING_KEY_ENV = "DATA_SIGNING_KEY"
SIGNING_KEY_PASSWORD_ENV = "DATA_SIGNING_KEY_PASSWORD"

# ADR §3 size ceiling: GitHub refuses release assets over 2 GiB.
ARCHIVE_SIZE_CEILING = 2 * 1024**3
# Zstandard compression level for the archive (ADR §3).
_ZSTD_LEVEL = 19
# Canonical JSON format for ``MANIFEST.json``: sorted keys, 2-space
# indent, UTF-8, ``\n``-terminated. Fixed so that two builds of the same
# payload produce byte-identical manifests.
_MANIFEST_INDENT = 2

# CalVer: YYYY.M.MICRO -- never zero-padded. Month 1..12, micro >= 0 (no
# leading zeros except "0" itself). ADR §2.
_CALVER_RE = re.compile(r"\A(\d{4})\.([1-9]|1[0-2])\.(0|[1-9]\d*)\Z", re.ASCII)
_DATE_RE = re.compile(r"\A\d{8}\Z", re.ASCII)


class DataReleaseError(Exception):
    """A data-release operation hit an invariant it refuses to cross."""


class ConfigError(DataReleaseError):
    """Usage or configuration is wrong; the operation never ran."""


class IncompleteError(DataReleaseError):
    """``verify --partial`` found missing-but-not-tampered members.

    Mapped to exit code ``3`` by :func:`main`.
    """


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
# Package: deterministic tar.zst + canonical MANIFEST.json
# ────────────────────────────────────────────────────────────────────────────


# Any of these characters in a payload path is rejected outright: they
# break archive readers (NUL), log-scrapers (newline/CR) or shells (tab).
_FORBIDDEN_NAME_CHARS = frozenset("\x00\n\r\t")


def _repo_short_name(repo: str) -> str:
    """Return ``nucl-parquet`` from ``vig-os/nucl-parquet``.

    An unqualified name is accepted as-is; anything with a slash must
    have a non-empty tail.
    """
    if "/" not in repo:
        return repo
    tail = repo.rsplit("/", 1)[1]
    if not tail:
        raise ConfigError(f"Invalid repo spelling: {repo!r} (expected 'owner/name')")
    return tail


def _check_path_safety(relpath: str, abs_path: Path) -> None:
    """Raise :class:`DataReleaseError` if ``relpath`` fails ADR §3 safety."""
    if relpath == "" or relpath == ".":
        raise DataReleaseError(f"Empty relative path in payload: {abs_path}")
    if any(ch in _FORBIDDEN_NAME_CHARS for ch in relpath):
        raise DataReleaseError(
            f"Path {relpath!r}: contains a NUL, newline, CR or tab (control "
            "character in name)"
        )
    if relpath.startswith("/"):
        raise DataReleaseError(f"Path {relpath!r}: absolute paths are refused")
    parts = relpath.split("/")
    if any(part in ("", "..", ".") for part in parts):
        raise DataReleaseError(
            f"Path {relpath!r}: must have no empty, '.' or '..' components"
        )
    try:
        info = abs_path.lstat()
    except OSError as error:
        raise DataReleaseError(f"Path {relpath!r}: cannot stat ({error})") from error
    mode = info.st_mode
    if stat_mod.S_ISLNK(mode):
        raise DataReleaseError(f"Path {relpath!r}: symlinks are refused")
    if not stat_mod.S_ISREG(mode):
        raise DataReleaseError(
            f"Path {relpath!r}: refusing non-regular file (special file, "
            "fifo, device or socket)"
        )


def _walk_payload(payload: Path) -> list[tuple[str, Path]]:
    """Return ``[(relpath, abs_path), ...]`` for every regular file.

    Members are returned in POSIX lexicographic order. Symlinks and
    special files are refused via :func:`_check_path_safety`, so a return
    always corresponds to a real on-disk regular file.
    """
    out: list[tuple[str, Path]] = []
    stack: list[tuple[str, Path]] = [("", payload)]
    while stack:
        rel_dir, abs_dir = stack.pop()
        try:
            entries = sorted(abs_dir.iterdir(), key=lambda p: p.name)
        except OSError as error:
            raise DataReleaseError(
                f"Cannot read payload dir {abs_dir}: {error}"
            ) from error
        for entry in entries:
            rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
            info = entry.lstat()
            if stat_mod.S_ISDIR(info.st_mode):
                stack.append((rel, entry))
            else:
                _check_path_safety(rel, entry)
                out.append((rel, entry))
    out.sort(key=lambda item: item[0])
    return out


def _check_case_collisions(relpaths: Iterable[str]) -> None:
    """Refuse a payload that contains two files whose names collide case-insensitively."""
    buckets: dict[str, list[str]] = {}
    for rel in relpaths:
        buckets.setdefault(rel.lower(), []).append(rel)
    for group in buckets.values():
        if len(group) > 1:
            names = ", ".join(repr(n) for n in sorted(group))
            raise DataReleaseError(
                f"Path collision (case-insensitive): {names} map to the same "
                "name on case-folding filesystems"
            )


def _sha256_file(path: Path) -> tuple[str, int]:
    """Return ``(hex_digest, size)`` for ``path``; streams in 1 MiB chunks."""
    hasher = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            hasher.update(chunk)
            size += len(chunk)
    return hasher.hexdigest(), size


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_manifest_bytes(manifest: dict[str, object]) -> bytes:
    """Canonical JSON encoding of ``manifest`` (sorted keys, ``\n``-terminated)."""
    return (
        json.dumps(
            manifest,
            sort_keys=True,
            indent=_MANIFEST_INDENT,
            ensure_ascii=False,
        )
        + "\n"
    ).encode("utf-8")


def _tar_info_for_file(relpath: str, size: int) -> tarfile.TarInfo:
    """A reset ``TarInfo`` for a regular payload file (ADR §3 determinism)."""
    info = tarfile.TarInfo(name=relpath)
    info.size = size
    info.mtime = 0
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.mode = 0o644
    info.type = tarfile.REGTYPE
    return info


def _write_deterministic_archive(
    archive_path: Path, members: list[tuple[str, Path]]
) -> tuple[str, int]:
    """Write a deterministic tar.zst to ``archive_path``.

    Returns ``(sha256_hex, size_bytes)`` of the final on-disk file. The
    tar members are written in the order of ``members`` (which the caller
    has sorted); metadata is zeroed as in :func:`_tar_info_for_file`;
    compression is zstd level 19 via stdlib ``compression.zstd``.
    """
    with (
        archive_path.open("wb") as raw_fh,
        compression.zstd.ZstdFile(raw_fh, mode="w", level=_ZSTD_LEVEL) as zfh,
        tarfile.open(fileobj=zfh, mode="w|", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for relpath, abs_path in members:
            info = _tar_info_for_file(relpath, abs_path.stat().st_size)
            with abs_path.open("rb") as member_fh:
                tar.addfile(info, fileobj=member_fh)
    return _sha256_file(archive_path)


def _read_archive_members(archive_path: Path) -> list[str]:
    """Return the member names of a tar.zst archive, in file order."""
    names: list[str] = []
    with (
        compression.zstd.open(archive_path, "rb") as zfh,
        tarfile.open(fileobj=zfh, mode="r|") as tar,
    ):
        for member in tar:
            if member.isreg():
                names.append(member.name)
            elif member.isdir():
                continue
            else:
                raise DataReleaseError(
                    f"Archive {archive_path.name} carries non-regular member "
                    f"{member.name!r}: refusing"
                )
    return names


def _format_set_diff(archive_members: set[str], manifest_keys: set[str]) -> str:
    """Return a ``+/-`` listing that names both diff directions."""
    missing = sorted(manifest_keys - archive_members)
    extra = sorted(archive_members - manifest_keys)
    lines = ["Archive members and manifest keys disagree:"]
    if missing:
        lines.append("  in manifest but not in archive:")
        lines.extend(f"    - {name}" for name in missing)
    if extra:
        lines.append("  in archive but not in manifest:")
        lines.extend(f"    + {name}" for name in extra)
    return "\n".join(lines)


def build_package(
    outdir: Path,
    *,
    version: str,
    tag: str,
    repo: str,
    min_files: int = 1,
) -> dict[str, object]:
    """Build the archive and manifest from ``<outdir>/payload/``.

    Side effects: writes ``<outdir>/MANIFEST.json`` and
    ``<outdir>/<repo-name>-data-<version>.tar.zst``.  Enforces the ADR §3
    hard gates (file-count floor, path safety, size ceiling, set
    equality).  Returns the manifest as a dict.
    """
    outdir = Path(outdir)
    payload = outdir / "payload"
    if not payload.is_dir():
        raise ConfigError(
            f"payload directory not found: {payload} (expected "
            "<outdir>/payload/ built by `just data-pack`)"
        )
    parse_calver(version)
    short = _repo_short_name(repo)
    archive_name = f"{short}-data-{version}.tar.zst"
    archive_path = outdir / archive_name

    members = _walk_payload(payload)
    if len(members) < min_files:
        raise DataReleaseError(
            f"file_count {len(members)} below minimum {min_files}: refuse to "
            "publish an underfilled dataset"
        )
    relpaths = [rel for rel, _ in members]
    _check_case_collisions(relpaths)

    files: dict[str, dict[str, object]] = {}
    for relpath, abs_path in members:
        digest, size = _sha256_file(abs_path)
        files[relpath] = {"sha256": digest, "size": size}

    arch_sha, arch_size = _write_deterministic_archive(archive_path, members)
    if arch_size > ARCHIVE_SIZE_CEILING:
        archive_path.unlink(missing_ok=True)
        raise DataReleaseError(
            f"Archive {archive_name} is {arch_size} bytes, over the "
            f"{ARCHIVE_SIZE_CEILING}-byte (2 GiB) per-asset ceiling; "
            "sharding is not supported yet"
        )

    # Set-equality gate: re-read what we just wrote.
    archive_members = set(_read_archive_members(archive_path))
    manifest_keys = set(files)
    if archive_members != manifest_keys:
        raise DataReleaseError(_format_set_diff(archive_members, manifest_keys))

    manifest: dict[str, object] = {
        "schema": 1,
        "repo": repo,
        "tag": tag,
        "version": version,
        "file_count": len(files),
        "files": files,
        "archives": [
            {"name": archive_name, "sha256": arch_sha, "size": arch_size},
        ],
    }
    (outdir / "MANIFEST.json").write_bytes(_canonical_manifest_bytes(manifest))
    return manifest


# ────────────────────────────────────────────────────────────────────────────
# Sign: shell out to minisign, then self-verify
# ────────────────────────────────────────────────────────────────────────────


def _which_minisign() -> str | None:
    """Return the resolved ``minisign`` path, or ``None`` if not on PATH.

    Kept as its own function so tests can monkeypatch the lookup without
    touching the binary cache used by :func:`shutil.which`.
    """
    return shutil.which("minisign")


def _resolve_pubkey(flag: str | None, root: Path | None = None) -> Path:
    """Resolve the committed public key path.

    Precedence: ``--pubkey`` > ``DEVKIT_DATA_PUBKEY`` >
    ``docs/security/data-signing-key.pub`` under ``root`` / cwd.
    """
    raw = flag or os.environ.get(PUBKEY_ENV) or DEFAULT_PUBKEY_PATH
    path = Path(raw)
    if not path.is_absolute():
        path = (root or Path.cwd()) / path
    return path


def _read_manifest_identity(outdir: Path) -> dict[str, str]:
    """Pull (repo, tag, version, manifest_sha256) out of a built MANIFEST."""
    manifest_path = outdir / "MANIFEST.json"
    if not manifest_path.is_file():
        raise ConfigError(f"MANIFEST.json not found in {outdir}; run `package` first")
    raw = manifest_path.read_bytes()
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as error:
        raise DataReleaseError(
            f"{manifest_path}: not valid JSON ({error.msg})"
        ) from error
    for key in ("repo", "tag", "version"):
        if not isinstance(manifest.get(key), str):
            raise DataReleaseError(f"{manifest_path}: missing or non-string {key!r}")
    return {
        "repo": manifest["repo"],
        "tag": manifest["tag"],
        "version": manifest["version"],
        "manifest_sha256": _sha256_bytes(raw),
    }


def _run_minisign(
    argv: list[str],
    *,
    password: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``minisign`` with ``password`` fed over stdin when set."""
    stdin = (password + "\n") if password is not None else None
    return subprocess.run(  # noqa: S603 -- argv built from literals + resolved paths
        argv,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def sign_manifest(
    outdir: Path,
    *,
    secret_key: str,
    pubkey: str | None = None,
    password_env: str | None = None,
) -> Path:
    """Sign ``MANIFEST.json`` with minisign and self-verify.

    Writes ``MANIFEST.json.minisig`` next to the manifest. The trusted
    comment binds ``repo``/``tag``/``version``/``manifest_sha256``. After
    signing, the signature is immediately verified against the committed
    public key (``DEVKIT_DATA_PUBKEY`` / default); a failed verify raises
    :class:`DataReleaseError` with the minisign output in the message.
    """
    outdir = Path(outdir)
    binary = _which_minisign()
    if binary is None:
        raise ConfigError(
            "minisign binary not found on PATH; install it (nix: "
            "`nix shell nixpkgs#minisign -c data-release sign …`)"
        )
    manifest_path = outdir / "MANIFEST.json"
    sig_path = outdir / "MANIFEST.json.minisig"
    identity = _read_manifest_identity(outdir)
    trusted_comment = (
        f"repo={identity['repo']} tag={identity['tag']} "
        f"version={identity['version']} manifest_sha256={identity['manifest_sha256']}"
    )
    pubkey_path = _resolve_pubkey(pubkey)
    if not pubkey_path.is_file():
        raise ConfigError(f"Public key file not found: {pubkey_path}")

    password: str | None = None
    if password_env:
        password = os.environ.get(password_env)
        if password is None:
            raise ConfigError(f"--password-env {password_env}: that env var is not set")

    sign_cmd = [
        binary,
        "-S",
        "-s",
        secret_key,
        "-m",
        str(manifest_path),
        "-x",
        str(sig_path),
        "-t",
        trusted_comment,
    ]
    signed = _run_minisign(sign_cmd, password=password)
    if signed.returncode != 0:
        sig_path.unlink(missing_ok=True)
        raise DataReleaseError(
            f"minisign -S failed (exit {signed.returncode}):\n{signed.stderr.strip()}"
        )

    verify_cmd = [
        binary,
        "-V",
        "-m",
        str(manifest_path),
        "-x",
        str(sig_path),
        "-p",
        str(pubkey_path),
        "-q",
    ]
    verified = _run_minisign(verify_cmd)
    if verified.returncode != 0:
        sig_path.unlink(missing_ok=True)
        raise DataReleaseError(
            "Signature we just wrote does not verify against the committed "
            f"public key ({pubkey_path}): refusing to upload. minisign said:"
            f"\n{verified.stderr.strip() or verified.stdout.strip()}"
        )
    return sig_path


# ────────────────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="data-release",
        description=(
            "Manage the data release lane (ADR-data-release-lane). "
            "Subcommand groups: version, package, sign, verify, "
            "reconcile, preflight."
        ),
    )
    subparsers = parser.add_subparsers(dest="group", required=True)

    _add_version_group(subparsers)
    _add_package_parser(subparsers)
    _add_sign_parser(subparsers)

    return parser


def _add_version_group(subparsers: argparse._SubParsersAction) -> None:
    """``data-release version {get,next,write,check}``."""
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


def _add_package_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release package <outdir> --version V --tag T --repo R``."""
    p = subparsers.add_parser(
        "package",
        help="Build the deterministic tar.zst and canonical MANIFEST.json",
    )
    p.add_argument("outdir", help="Output directory (holds payload/ already)")
    p.add_argument("--version", required=True, help="CalVer version (e.g. 2026.12.0)")
    p.add_argument("--tag", required=True, help="Full data tag (prefix + version)")
    p.add_argument("--repo", required=True, help="owner/name (archive stem = name)")
    p.add_argument(
        "--min-files",
        type=int,
        default=1,
        help="Minimum number of payload files to accept (default: 1)",
    )


def _add_sign_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release sign <outdir> --secret-key FILE``."""
    p = subparsers.add_parser(
        "sign",
        help="Sign MANIFEST.json with minisign and self-verify against the committed key",
    )
    p.add_argument("outdir", help="Directory containing the built MANIFEST.json")
    p.add_argument(
        "--secret-key",
        required=True,
        help=(
            "Path to the minisign secret key file (CI sources this from "
            f"${SIGNING_KEY_ENV})"
        ),
    )
    p.add_argument(
        "--password-env",
        default=None,
        help=(
            "Env var carrying the key password (defaults to feeding none; "
            f"CI uses ${SIGNING_KEY_PASSWORD_ENV})"
        ),
    )
    p.add_argument(
        "--pubkey",
        default=None,
        help=(
            "Public key to verify against after signing (overrides "
            f"${PUBKEY_ENV}; default: {DEFAULT_PUBKEY_PATH})"
        ),
    )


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


def _cmd_package(args: argparse.Namespace) -> int:
    outdir = Path(args.outdir)
    manifest = build_package(
        outdir,
        version=args.version,
        tag=args.tag,
        repo=args.repo,
        min_files=args.min_files,
    )
    manifest_bytes = (outdir / "MANIFEST.json").read_bytes()
    print(f"version={manifest['version']}")
    print(f"tag={manifest['tag']}")
    archive = manifest["archives"][0]
    print(f"archive={archive['name']}")
    print(f"archive_sha256={archive['sha256']}")
    print(f"archive_size={archive['size']}")
    print(f"file_count={manifest['file_count']}")
    print(f"manifest_sha256={_sha256_bytes(manifest_bytes)}")
    return 0


def _cmd_sign(args: argparse.Namespace) -> int:
    outdir = Path(args.outdir)
    sig = sign_manifest(
        outdir,
        secret_key=args.secret_key,
        pubkey=args.pubkey,
        password_env=args.password_env,
    )
    print("signature=ok")
    print(f"signature_path={sig}")
    return 0


# Groups with a single action pass through ``action=None`` from argparse;
# the lookup key uses an empty string so the table stays uniform.
_ACTIONS = {
    ("version", "get"): _cmd_get,
    ("version", "next"): _cmd_next,
    ("version", "write"): _cmd_write,
    ("version", "check"): _cmd_check,
    ("package", None): _cmd_package,
    ("sign", None): _cmd_sign,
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
    action = getattr(args, "action", None)
    handler = _ACTIONS.get((args.group, action))
    if handler is None:  # pragma: no cover -- argparse rejects first
        parser.error(f"unknown command: {args.group} {action}")
    try:
        return handler(args)
    except ConfigError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    except IncompleteError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 3
    except DataReleaseError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
