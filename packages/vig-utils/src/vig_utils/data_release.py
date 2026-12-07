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
import urllib.error
import urllib.request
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
# Verify: the one reader for packaging, landing, reconcile and consumers
# ────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class VerifyResult:
    """The outcome of :func:`verify_release`.

    ``status`` is one of ``ok`` (exit 0), ``tampered`` (exit 1) or
    ``incomplete`` (exit 3, only possible under ``--partial``).
    """

    status: str
    tag: str
    version: str
    manifest_sha256: str
    files_verified: tuple[str, ...]
    missing: tuple[str, ...] = ()
    tampered: tuple[str, ...] = ()
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"


_TAG_RE = re.compile(r"\Adata-\d{4}\.(?:[1-9]|1[0-2])\.(?:0|[1-9]\d*)\Z")


def _parse_trusted_comment(sig_text: str) -> dict[str, str]:
    """Extract ``key=value`` pairs from the signature's trusted-comment line.

    minisign writes ``trusted comment: repo=… tag=… version=… manifest_sha256=…``
    as the third non-blank line. We do not enforce the full set here --
    :func:`verify_release` does -- just parse everything after ``:``.
    """
    for line in sig_text.splitlines():
        prefix = "trusted comment: "
        if line.startswith(prefix):
            body = line[len(prefix) :]
            out: dict[str, str] = {}
            for pair in body.split():
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    out[k] = v
            return out
    raise DataReleaseError("Signature file has no 'trusted comment:' line")


def _verify_signature(manifest_path: Path, sig_path: Path, pubkey: Path) -> None:
    """Run ``minisign -V`` and raise on failure."""
    binary = _which_minisign()
    if binary is None:
        raise ConfigError(
            "minisign binary not found on PATH; install it to verify "
            "signatures (nix: `nix shell nixpkgs#minisign -c data-release verify …`)"
        )
    if not sig_path.is_file():
        raise DataReleaseError(f"Signature file not found: {sig_path}")
    if not pubkey.is_file():
        raise ConfigError(f"Public key file not found: {pubkey}")
    result = _run_minisign(
        [
            binary,
            "-V",
            "-m",
            str(manifest_path),
            "-x",
            str(sig_path),
            "-p",
            str(pubkey),
            "-q",
        ]
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise DataReleaseError(
            f"minisign signature does not verify against {pubkey}: {detail}"
        )


def _load_manifest(path: Path) -> tuple[dict[str, object], bytes]:
    """Load ``MANIFEST.json`` and return ``(parsed, raw_bytes)``."""
    if not path.is_file():
        raise DataReleaseError(f"Manifest file not found: {path}")
    raw = path.read_bytes()
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as error:
        raise DataReleaseError(f"{path}: not valid JSON ({error.msg})") from error
    if not isinstance(parsed, dict):
        raise DataReleaseError(f"{path}: top-level value must be an object")
    return parsed, raw


def _check_identity(
    manifest: dict[str, object],
    manifest_sha: str,
    trusted: dict[str, str],
    expected_tag: str | None,
) -> None:
    """Enforce manifest ↔ trusted comment ↔ requested-tag identity."""
    required = ("repo", "tag", "version", "manifest_sha256")
    for key in required:
        if key not in trusted:
            raise DataReleaseError(f"Trusted comment is missing {key!r}: {trusted}")
    if trusted["manifest_sha256"] != manifest_sha:
        raise DataReleaseError(
            "Trusted-comment manifest_sha256 does not match the actual "
            f"manifest bytes ({trusted['manifest_sha256']} vs {manifest_sha})"
        )
    for key in ("repo", "tag", "version"):
        mval = manifest.get(key)
        if mval != trusted[key]:
            raise DataReleaseError(
                f"Manifest {key}={mval!r} disagrees with trusted "
                f"comment {key}={trusted[key]!r}"
            )
    if expected_tag is not None and trusted["tag"] != expected_tag:
        raise DataReleaseError(
            f"Tag mismatch: trusted comment says tag={trusted['tag']!r} "
            f"but caller requested {expected_tag!r} (looks like a replay of "
            "an older release)"
        )


def _check_archives(manifest: dict[str, object], archive_dir: Path) -> None:
    """Hash each archive and compare to the manifest's declared digests + size."""
    archives = manifest.get("archives")
    if not isinstance(archives, list) or not archives:
        raise DataReleaseError("Manifest 'archives' list is missing or empty")
    for entry in archives:
        if not isinstance(entry, dict):
            raise DataReleaseError(f"Manifest archive entry is not a dict: {entry!r}")
        name = entry.get("name")
        want_sha = entry.get("sha256")
        want_size = entry.get("size")
        if not isinstance(name, str):
            raise DataReleaseError("Archive entry missing string 'name'")
        archive_path = archive_dir / name
        if not archive_path.is_file():
            raise DataReleaseError(f"Archive asset not found: {archive_path}")
        got_sha, got_size = _sha256_file(archive_path)
        if got_sha != want_sha:
            raise DataReleaseError(
                f"Archive sha256 mismatch for {name}: expected {want_sha}, "
                f"got {got_sha}"
            )
        if got_size != want_size:
            raise DataReleaseError(
                f"Archive size mismatch for {name}: expected {want_size}, "
                f"got {got_size}"
            )


def _check_archive_members(
    manifest: dict[str, object], archive_dir: Path
) -> tuple[str, ...]:
    """Check every member inside every archive: equal to manifest + right sha256."""
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise DataReleaseError("Manifest 'files' map is missing")
    archives = manifest["archives"]
    expected = set(files)
    seen: set[str] = set()
    tampered: list[str] = []
    for entry in archives:  # type: ignore[union-attr]
        archive_path = archive_dir / entry["name"]  # type: ignore[index]
        with (
            compression.zstd.open(archive_path, "rb") as zfh,
            tarfile.open(fileobj=zfh, mode="r|") as tar,
        ):
            for member in tar:
                if member.isdir():
                    continue
                if not member.isreg():
                    raise DataReleaseError(
                        f"Archive member {member.name!r} is not a regular file"
                    )
                seen.add(member.name)
                want = files.get(member.name)
                if not isinstance(want, dict):
                    raise DataReleaseError(
                        f"Archive member {member.name!r} not declared in manifest"
                    )
                reader = tar.extractfile(member)
                if reader is None:
                    raise DataReleaseError(
                        f"Cannot read member {member.name!r} from archive"
                    )
                hasher = hashlib.sha256()
                size = 0
                while chunk := reader.read(1024 * 1024):
                    hasher.update(chunk)
                    size += len(chunk)
                if hasher.hexdigest() != want["sha256"] or size != want["size"]:
                    tampered.append(member.name)
    missing = expected - seen
    if tampered:
        raise DataReleaseError(
            f"Archive members tampered: {', '.join(sorted(tampered))}"
        )
    if missing or (seen - expected):
        raise DataReleaseError(_format_set_diff(seen, expected))
    return tuple(sorted(expected))


def _check_extracted_tree(
    manifest: dict[str, object], extracted: Path, *, partial: bool
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Hash each file in ``extracted`` and compare to the manifest.

    Returns ``(verified, missing, tampered)``. With ``partial=False``, a
    non-empty ``missing`` must raise. ``tampered`` always raises.
    """
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise DataReleaseError("Manifest 'files' map is missing")
    verified: list[str] = []
    missing: list[str] = []
    tampered: list[str] = []
    for relpath, entry in sorted(files.items()):
        target = extracted / relpath
        if not target.is_file():
            missing.append(relpath)
            continue
        got_sha, got_size = _sha256_file(target)
        if got_sha != entry["sha256"] or got_size != entry["size"]:  # type: ignore[index]
            tampered.append(relpath)
        else:
            verified.append(relpath)
    if tampered:
        raise DataReleaseError(
            f"Extracted files tampered: {', '.join(sorted(tampered))}"
        )
    if missing and not partial:
        raise DataReleaseError(
            f"Extracted tree missing files: {', '.join(sorted(missing))}"
        )
    if missing and partial:
        raise IncompleteError(
            f"Extracted tree missing files (--partial): {', '.join(sorted(missing))}"
        )
    return tuple(verified), tuple(missing), tuple(tampered)


def verify_release(
    *,
    manifest_path: Path,
    sig_path: Path,
    archive_dir: Path,
    pubkey: str | Path,
    expected_tag: str | None = None,
    extracted: Path | None = None,
    partial: bool = False,
) -> VerifyResult:
    """Verify a built release against its signature and manifest.

    Order (strict):

    1. minisign signature against ``pubkey``.
    2. Trusted-comment identity: ``manifest_sha256`` matches, and the
       ``repo``/``tag``/``version`` fields equal the manifest's; if
       ``expected_tag`` is given, the trusted comment's ``tag`` equals it
       (replay of older release fails here).
    3. Each archive's sha256 and size equal the manifest.
    4. Members: with ``extracted=None`` the archive is walked; with a
       directory, that tree is hashed instead. ``partial`` only affects
       the extracted-tree case.
    """
    pubkey_path = Path(pubkey)
    _verify_signature(manifest_path, sig_path, pubkey_path)
    manifest, raw = _load_manifest(manifest_path)
    manifest_sha = _sha256_bytes(raw)
    trusted = _parse_trusted_comment(sig_path.read_text("utf-8"))
    _check_identity(manifest, manifest_sha, trusted, expected_tag)
    _check_archives(manifest, archive_dir)
    missing: tuple[str, ...] = ()
    if extracted is None:
        verified = _check_archive_members(manifest, archive_dir)
    else:
        verified, missing, _ = _check_extracted_tree(
            manifest, extracted, partial=partial
        )
    return VerifyResult(
        status="ok" if not missing else "incomplete",
        tag=str(manifest["tag"]),
        version=str(manifest["version"]),
        manifest_sha256=manifest_sha,
        files_verified=verified,
        missing=missing,
    )


# ── verify: tag → download helper ───────────────────────────────────────────


def _github_asset_url(repo: str, tag: str, name: str) -> str:
    return f"https://github.com/{repo}/releases/download/{tag}/{name}"


def _download(url: str, target: Path, *, chunk: int = 1024 * 1024) -> None:
    """Fetch ``url`` to ``target`` streaming in 1 MiB chunks (unauthenticated).

    ADR §6: consumers verify a published release over the public
    ``https://github.com/.../releases/download/...`` URL. The scheme is
    pinned by :func:`_github_asset_url`.
    """
    if not url.startswith("https://"):  # defence-in-depth against injected URLs
        raise ConfigError(f"Refusing to fetch non-https URL: {url!r}")
    try:
        with (
            urllib.request.urlopen(url) as response,  # noqa: S310 - https pinned above # nosec B310
            target.open("wb") as fh,
        ):
            while True:
                buf = response.read(chunk)
                if not buf:
                    break
                fh.write(buf)
    except urllib.error.HTTPError as error:
        raise DataReleaseError(
            f"Download failed for {url}: HTTP {error.code} {error.reason}"
        ) from error
    except urllib.error.URLError as error:
        raise DataReleaseError(f"Download failed for {url}: {error.reason}") from error


def _resolve_repo(flag: str | None) -> str:
    """Resolve ``owner/name`` from ``--repo`` > ``GITHUB_REPOSITORY`` > git remote."""
    if flag:
        return flag
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    try:
        result = subprocess.run(  # noqa: S603, S607 -- git on PATH
            ["git", "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as error:
        raise ConfigError(
            "Could not resolve repo: pass --repo or export GITHUB_REPOSITORY"
        ) from error
    if result.returncode != 0:
        raise ConfigError(
            "Could not resolve repo: pass --repo or export GITHUB_REPOSITORY"
        )
    url = result.stdout.strip()
    match = re.search(r"[:/]([^:/]+/[^:/]+?)(?:\.git)?\Z", url)
    if not match:
        raise ConfigError(
            f"Could not parse owner/name from git remote {url!r}: pass --repo"
        )
    return match.group(1)


def verify_tag_via_download(
    tag: str,
    *,
    repo: str,
    pubkey: str | Path,
    workdir: Path,
) -> VerifyResult:
    """Download ``MANIFEST.json``, ``.minisig`` and archives, then verify."""
    manifest_url = _github_asset_url(repo, tag, "MANIFEST.json")
    sig_url = _github_asset_url(repo, tag, "MANIFEST.json.minisig")
    manifest_path = workdir / "MANIFEST.json"
    sig_path = workdir / "MANIFEST.json.minisig"
    _download(manifest_url, manifest_path)
    _download(sig_url, sig_path)
    manifest, _ = _load_manifest(manifest_path)
    archives = manifest.get("archives", [])
    if not isinstance(archives, list):
        raise DataReleaseError("Manifest 'archives' is not a list")
    for entry in archives:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise DataReleaseError(f"Bad archive entry: {entry!r}")
        _download(
            _github_asset_url(repo, tag, entry["name"]),
            workdir / entry["name"],
        )
    return verify_release(
        manifest_path=manifest_path,
        sig_path=sig_path,
        archive_dir=workdir,
        pubkey=pubkey,
        expected_tag=tag,
    )


# ────────────────────────────────────────────────────────────────────────────
# Reconcile: the weekly invariant check (uses gh api)
# ────────────────────────────────────────────────────────────────────────────


def _run_gh_api(
    argv: list[str],
    **kwargs: object,
) -> subprocess.CompletedProcess[str]:
    """Run a ``gh api`` command.

    Kept as a module-level function so tests can monkeypatch the exact
    attribute instead of the global :mod:`subprocess` symbol.
    """
    return subprocess.run(  # noqa: S603, S607 -- gh on PATH; argv built from literals
        argv,
        capture_output=True,
        text=True,
        check=False,
    )


class _GhNotFoundError(Exception):
    """``gh api`` returned a 404."""


class _GhApiError(Exception):
    """``gh api`` returned something that is not 200 or 404."""


def _gh_api_json(path: str) -> object:
    """``gh api <path>``: returns parsed JSON, raises :class:`_GhNotFoundError` on 404.

    Anything else that isn't success raises :class:`_GhApiError`. The
    404 vs. 500 distinction drives the reconcile exit-code contract:
    404 is "not published" (exit 1), 500 is "couldn't determine" (exit 2).
    """
    result = _run_gh_api(["gh", "api", path])
    if result.returncode == 0:
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise _GhApiError(f"gh api {path}: bad JSON ({error.msg})") from error
    stderr = (result.stderr or "").strip()
    if "404" in stderr or "Not Found" in stderr:
        raise _GhNotFoundError(stderr)
    raise _GhApiError(stderr or f"gh api {path} exited {result.returncode}")


@dataclass(frozen=True)
class ReconcileResult:
    status: str  # ok | violated | undetermined
    tag: str
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def _render_reconcile_report(result: ReconcileResult) -> str:
    """Format the ``--report`` body consumed by the tracking issue."""
    lines = [
        f"# Data-release reconcile report for `{result.tag}`",
        "",
        f"**Status:** `{result.status}`",
        "",
    ]
    if result.reasons:
        lines.append("## Reasons")
        lines.extend(f"- {reason}" for reason in result.reasons)
        lines.append("")
    if result.warnings:
        lines.append("## Warnings")
        lines.extend(f"- {warning}" for warning in result.warnings)
        lines.append("")
    return "\n".join(lines)


def _reconcile_assets(
    release: dict[str, object],
    manifest_names: set[str],
    manifest_digests: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Check release assets against the expected manifest.

    Returns ``(reasons, warnings)``: reasons that fail the invariant,
    and warnings (null digest for a declared asset).
    """
    reasons: list[str] = []
    warnings: list[str] = []
    assets = release.get("assets")
    if not isinstance(assets, list):
        reasons.append("Release has no 'assets' list")
        return reasons, warnings
    by_name: dict[str, dict[str, object]] = {}
    for asset in assets:
        if isinstance(asset, dict) and isinstance(asset.get("name"), str):
            by_name[asset["name"]] = asset
    required = manifest_names | {"MANIFEST.json", "MANIFEST.json.minisig"}
    for name in sorted(required):
        if name not in by_name:
            reasons.append(f"Asset missing from release: {name}")
            continue
        asset = by_name[name]
        state = asset.get("state")
        if state != "uploaded":
            reasons.append(f"Asset {name!r} state is {state!r}, expected 'uploaded'")
        digest = asset.get("digest")
        if digest is None:
            warnings.append(
                f"Asset {name!r}: digest is null (GitHub did not fingerprint it)"
            )
        elif name in manifest_digests:
            expected = f"sha256:{manifest_digests[name]}"
            if digest != expected:
                reasons.append(
                    f"Asset {name!r} digest mismatch: release says {digest!r}, "
                    f"manifest says {expected!r}"
                )
    return reasons, warnings


def reconcile(
    *,
    repo: str,
    source: str | None = None,
    tag_prefix: str | None = None,
    pubkey: str | None = None,
) -> ReconcileResult:
    """Check the ADR §4 invariant for the version claimed on the default branch."""
    path, pointer = resolve_source(source)
    version = read_json_pointer(path, pointer)
    parse_calver(version)
    prefix = resolve_tag_prefix(tag_prefix)
    tag = f"{prefix}{version}"
    try:
        release = _gh_api_json(f"repos/{repo}/releases/tags/{tag}")
    except _GhNotFoundError:
        reason = f"Release {tag!r} not found on {repo} (HTTP 404)"
        return ReconcileResult(status="violated", tag=tag, reasons=(reason,))
    except _GhApiError as error:
        # The API itself is down or returned a non-404 error: we cannot
        # determine whether the invariant holds. Maps to exit 2.
        raise ConfigError(
            f"gh api failed while looking up {repo} release {tag}: {error}"
        ) from error
    if not isinstance(release, dict):
        raise DataReleaseError(
            f"gh api returned non-object for releases/tags/{tag}: {type(release).__name__}"
        )
    reasons: list[str] = []
    warnings: list[str] = []
    if release.get("draft"):
        reasons.append(f"Release {tag!r} is a draft")
    # Pull the manifest's own view of the assets to check digests.
    manifest_names: set[str] = set()
    manifest_digests: dict[str, str] = {}
    pubkey_path = Path(pubkey) if pubkey else _resolve_pubkey(None)
    # Download MANIFEST.json alone so we can enumerate the archives
    # without pulling the whole release. We need the archive digests
    # from the manifest to check the assets' GitHub digests.
    import tempfile

    workdir = Path(tempfile.mkdtemp(prefix="data-release-reconcile-"))
    try:
        try:
            _download(
                _github_asset_url(repo, tag, "MANIFEST.json"),
                workdir / "MANIFEST.json",
            )
        except DataReleaseError as error:
            reasons.append(f"Could not download MANIFEST.json: {error}")
        else:
            manifest, _raw = _load_manifest(workdir / "MANIFEST.json")
            archives = manifest.get("archives", [])
            if isinstance(archives, list):
                for entry in archives:
                    if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                        manifest_names.add(entry["name"])
                        if isinstance(entry.get("sha256"), str):
                            manifest_digests[entry["name"]] = entry["sha256"]
            manifest_digests["MANIFEST.json"] = _sha256_file(workdir / "MANIFEST.json")[
                0
            ]
        asset_reasons, asset_warnings = _reconcile_assets(
            release, manifest_names, manifest_digests
        )
        reasons.extend(asset_reasons)
        warnings.extend(asset_warnings)
        # If we got this far without a structural problem, verify the
        # whole bundle end-to-end.
        if not reasons:
            try:
                verify_tag_via_download(
                    tag, repo=repo, pubkey=pubkey_path, workdir=workdir
                )
            except DataReleaseError as error:
                reasons.append(f"verify failed: {error}")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    if reasons:
        return ReconcileResult(
            status="violated",
            tag=tag,
            reasons=tuple(reasons),
            warnings=tuple(warnings),
        )
    return ReconcileResult(status="ok", tag=tag, warnings=tuple(warnings))


# ────────────────────────────────────────────────────────────────────────────
# Preflight: what must be true before a release-lane job can start
# ────────────────────────────────────────────────────────────────────────────


def _file_is_tracked_by_git(path: Path) -> bool:
    """Return True when ``git ls-files --error-unmatch`` finds ``path``."""
    try:
        result = subprocess.run(  # noqa: S603, S607
            ["git", "ls-files", "--error-unmatch", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return False
    return result.returncode == 0


_MINISIGN_PUBKEY_RE = re.compile(r"\A[A-Za-z0-9+/=]{56}\Z")


def _is_valid_minisign_pubkey(path: Path) -> bool:
    """Return True when ``path`` holds a plausible minisign public key.

    minisign writes an untrusted comment followed by a single
    base64-encoded line. We require that line to be 56 characters,
    matching the 42-byte Ed25519 payload.
    """
    try:
        lines = [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("untrusted comment:")
        ]
    except OSError, UnicodeDecodeError:
        return False
    if not lines:
        return False
    return bool(_MINISIGN_PUBKEY_RE.match(lines[0]))


@dataclass(frozen=True)
class PreflightResult:
    pairs: tuple[tuple[str, str], ...]
    reasons: tuple[str, ...]


def preflight(
    *,
    source: str | None = None,
    pubkey: str | None = None,
    repo: str | None = None,
) -> PreflightResult:
    """Collect every precondition check for a release-lane job."""
    pairs: list[tuple[str, str]] = []
    reasons: list[str] = []

    # Version source.
    try:
        path, pointer = resolve_source(source)
        value = read_json_pointer(path, pointer)
        parse_calver(value)
    except DataReleaseError as error:
        pairs.append(("version_source", "invalid"))
        reasons.append(str(error))
    else:
        pairs.append(("version_source", "ok"))
        pairs.append(("version", value))

    # Public key committed + parses.
    pubkey_path = Path(pubkey) if pubkey else _resolve_pubkey(None)
    if not pubkey_path.is_file():
        pairs.append(("pubkey", "missing"))
        reasons.append(f"Public key file missing: {pubkey_path}")
    elif not _is_valid_minisign_pubkey(pubkey_path):
        pairs.append(("pubkey", "unparsable"))
        reasons.append(f"Public key file does not parse as minisign: {pubkey_path}")
    else:
        pairs.append(("pubkey", "ok"))
    if pubkey_path.is_file():
        tracked = _file_is_tracked_by_git(pubkey_path)
        pairs.append(("pubkey_tracked", "ok" if tracked else "no"))
        if not tracked:
            reasons.append(
                f"Public key is not tracked by git: commit {pubkey_path} "
                "so consumers verify against a committed key"
            )

    # Signing secret env vars.
    pairs.append(("signing_key_env", SIGNING_KEY_ENV))
    pairs.append(("signing_key_password_env", SIGNING_KEY_PASSWORD_ENV))
    pairs.append(
        (
            "signing_key_present",
            "yes" if os.environ.get(SIGNING_KEY_ENV) else "no",
        )
    )

    # Workflow state (only when repo is known).
    if repo:
        try:
            info = _gh_api_json(f"repos/{repo}/actions/workflows/data-release.yml")
            state = info.get("state") if isinstance(info, dict) else None
            pairs.append(("workflow", str(state or "unknown")))
            if state != "active":
                reasons.append(
                    f"Workflow data-release.yml is {state!r}, expected 'active'"
                )
        except _GhNotFoundError:
            pairs.append(("workflow", "missing"))
            reasons.append("Workflow data-release.yml not found on repo")
        except _GhApiError as error:
            pairs.append(("workflow", "undetermined"))
            reasons.append(f"Could not read workflow state: {error}")

    return PreflightResult(pairs=tuple(pairs), reasons=tuple(reasons))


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
    _add_verify_parser(subparsers)
    _add_reconcile_parser(subparsers)
    _add_preflight_parser(subparsers)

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


def _add_verify_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release verify <target>``."""
    p = subparsers.add_parser(
        "verify",
        help=(
            "Verify a release bundle (dir, archive or data-tag) against the "
            "manifest, archives and committed public key"
        ),
    )
    p.add_argument(
        "target",
        help=(
            "A directory holding the built assets, a path to an archive "
            "(assets looked up beside it), or a data tag (e.g. "
            "'data-2026.12.0') to resolve via GitHub"
        ),
    )
    p.add_argument(
        "--pubkey",
        default=None,
        help=(
            "Public key to verify against (overrides "
            f"${PUBKEY_ENV}; default: {DEFAULT_PUBKEY_PATH})"
        ),
    )
    p.add_argument(
        "--repo",
        default=None,
        help=(
            "owner/name; required for a tag target when no git remote and "
            "no $GITHUB_REPOSITORY is set"
        ),
    )
    p.add_argument(
        "--offline",
        action="store_true",
        help="Never attempt a network fetch; a tag target then fails fast",
    )
    p.add_argument(
        "--extracted",
        default=None,
        help="Verify this extracted tree against the manifest instead of the archive",
    )
    p.add_argument(
        "--partial",
        action="store_true",
        help=(
            "With --extracted, missing files exit 3 (incomplete) rather "
            "than 1 (tampered); tampered files always exit 1"
        ),
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Emit a JSON result on stdout instead of key=value lines",
    )


def _add_reconcile_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release reconcile [--report FILE] [--repo R]``."""
    p = subparsers.add_parser(
        "reconcile",
        help=(
            "Check that the version claimed on the default branch is "
            "published, complete and verified"
        ),
    )
    p.add_argument(
        "--repo",
        default=None,
        help="owner/name (default: resolved from $GITHUB_REPOSITORY or git remote)",
    )
    p.add_argument(
        "--source",
        default=None,
        help=(
            "'<repo-relative path>#<RFC 6901 JSON pointer>' (overrides "
            f"${SOURCE_ENV} and .vig-os)"
        ),
    )
    p.add_argument(
        "--tag-prefix",
        default=None,
        help=f"Data tag prefix (overrides ${TAG_PREFIX_ENV}; default 'data-')",
    )
    p.add_argument(
        "--pubkey",
        default=None,
        help=(
            "Public key to verify against (overrides "
            f"${PUBKEY_ENV}; default: {DEFAULT_PUBKEY_PATH})"
        ),
    )
    p.add_argument(
        "--report",
        default=None,
        help="Write a markdown report for the tracking issue to this path",
    )


def _add_preflight_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release preflight [--repo R]``."""
    p = subparsers.add_parser(
        "preflight",
        help="Check every precondition for a release-lane job",
    )
    p.add_argument(
        "--repo",
        default=None,
        help="owner/name; when set, the workflow's 'state' is checked too",
    )
    p.add_argument(
        "--source",
        default=None,
        help=(
            "'<repo-relative path>#<RFC 6901 JSON pointer>' (overrides "
            f"${SOURCE_ENV} and .vig-os)"
        ),
    )
    p.add_argument(
        "--pubkey",
        default=None,
        help=(
            "Public key to check (overrides "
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


def _resolve_verify_target(
    target: str, workdir: Path
) -> tuple[Path, Path, Path, str | None]:
    """Turn ``target`` into ``(manifest, sig, archive_dir, expected_tag)``.

    A directory holds every asset; an archive path pairs with its
    sibling ``MANIFEST.json`` / ``.minisig``; a ``data-…`` tag triggers
    a download into ``workdir``.
    """
    path = Path(target)
    if path.is_dir():
        return (
            path / "MANIFEST.json",
            path / "MANIFEST.json.minisig",
            path,
            None,
        )
    if path.is_file():
        parent = path.parent
        return (
            parent / "MANIFEST.json",
            parent / "MANIFEST.json.minisig",
            parent,
            None,
        )
    if _TAG_RE.match(target):
        return (Path(), Path(), workdir, target)
    raise ConfigError(
        f"verify target not found and is not a 'data-YYYY.M.MICRO' tag: {target}"
    )


def _format_verify_result(result: VerifyResult, use_json: bool) -> str:
    if use_json:
        return (
            json.dumps(
                {
                    "status": result.status,
                    "tag": result.tag,
                    "version": result.version,
                    "manifest_sha256": result.manifest_sha256,
                    "files_verified": list(result.files_verified),
                    "missing": list(result.missing),
                },
                sort_keys=True,
                indent=2,
            )
            + "\n"
        )
    return (
        f"status={result.status}\n"
        f"tag={result.tag}\n"
        f"version={result.version}\n"
        f"manifest_sha256={result.manifest_sha256}\n"
        f"files_verified={len(result.files_verified)}\n"
    )


def _cmd_reconcile(args: argparse.Namespace) -> int:
    repo = _resolve_repo(args.repo)
    try:
        result = reconcile(
            repo=repo,
            source=args.source,
            tag_prefix=args.tag_prefix,
            pubkey=args.pubkey,
        )
    except DataReleaseError as error:
        if args.report:
            Path(args.report).write_text(
                _render_reconcile_report(
                    ReconcileResult(
                        status="undetermined",
                        tag="<unknown>",
                        reasons=(str(error),),
                    )
                ),
                encoding="utf-8",
            )
        raise
    if args.report:
        Path(args.report).write_text(_render_reconcile_report(result), encoding="utf-8")
    for warning in result.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    for reason in result.reasons:
        print(f"ERROR: {reason}", file=sys.stderr)
    print(f"status={result.status}")
    print(f"tag={result.tag}")
    if result.status == "ok":
        return 0
    return 1


def _cmd_preflight(args: argparse.Namespace) -> int:
    result = preflight(source=args.source, pubkey=args.pubkey, repo=args.repo)
    for key, value in result.pairs:
        print(f"{key}={value}")
    for reason in result.reasons:
        print(f"ERROR: {reason}", file=sys.stderr)
    return 0 if not result.reasons else 1


def _cmd_verify(args: argparse.Namespace) -> int:
    manifest_path, sig_path, archive_dir, expected_tag = _resolve_verify_target(
        args.target, Path(args.target).parent or Path.cwd()
    )
    pubkey_path = Path(args.pubkey) if args.pubkey else _resolve_pubkey(None)
    if expected_tag is not None:
        if args.offline:
            raise ConfigError(
                f"--offline forbids a tag target ({expected_tag}); point "
                "verify at a directory or archive instead"
            )
        repo = _resolve_repo(args.repo)
        import tempfile

        workdir = Path(tempfile.mkdtemp(prefix="data-release-verify-"))
        try:
            result = verify_tag_via_download(
                expected_tag, repo=repo, pubkey=pubkey_path, workdir=workdir
            )
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    else:
        result = verify_release(
            manifest_path=manifest_path,
            sig_path=sig_path,
            archive_dir=archive_dir,
            pubkey=pubkey_path,
            expected_tag=None,
            extracted=Path(args.extracted) if args.extracted else None,
            partial=args.partial,
        )
    print(_format_verify_result(result, args.json), end="")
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
    ("verify", None): _cmd_verify,
    ("reconcile", None): _cmd_reconcile,
    ("preflight", None): _cmd_preflight,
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
