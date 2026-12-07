"""Pure CalVer core: parse / compare / compute next / validate.

The data lane spells versions as ``YYYY.M.MICRO`` (see ADR §2); this
module owns parsing, canonical suggestions for mis-padded input, the
``next_version`` policy (bump MICRO within month, reset to ``.0`` on a
new UTC month) and the ``check`` validation used before cutting a tag.
Everything here is pure: no IO, no env, no subprocesses.

Refs: #1754
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from .config import DEFAULT_TAG_PREFIX
from .errors import ConfigError, DataReleaseError

if TYPE_CHECKING:
    from collections.abc import Iterable


# CalVer: YYYY.M.MICRO -- never zero-padded. Month 1..12, micro >= 0 (no
# leading zeros except "0" itself). ADR §2.
_CALVER_RE = re.compile(r"\A(\d{4})\.([1-9]|1[0-2])\.(0|[1-9]\d*)\Z", re.ASCII)
_DATE_RE = re.compile(r"\A\d{8}\Z", re.ASCII)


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


def _parse_tag(
    tag: str, tag_prefix: str, *, strict: bool = False
) -> tuple[int, int, int] | None:
    """Return the CalVer of ``tag`` or ``None`` if it is not a data tag.

    ``strict=True`` raises on a non-canonical line (used for the
    tombstone list, where the operator typed the names and a silent drop
    hides a typo). ``strict=False`` silently skips (stdin may carry
    adjacent code tags whose spelling we don't police).

    A strict-mode failure is a :class:`ConfigError` (fix-round-2 S6): the
    operator hand-edited the tombstone list and a malformed line is a
    usage/config error (exit 2), not an invariant violation (exit 1).
    """
    tag = tag.strip()
    if not tag:
        return None
    if not tag.startswith(tag_prefix):
        if strict:
            raise ConfigError(
                f"Tombstone line {tag!r} does not start with configured "
                f"prefix {tag_prefix!r}"
            )
        return None
    body = tag[len(tag_prefix) :]
    if not _CALVER_RE.match(body):
        if strict:
            # ``parse_calver`` raises DataReleaseError with the canonical
            # spelling suggestion; in strict mode we restate it as a
            # ConfigError so the CLI exits 2.
            try:
                parse_calver(body)
            except DataReleaseError as error:
                raise ConfigError(f"Tombstone line {tag!r}: {error}") from error
        return None
    return parse_calver(body)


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


def _check_prefix(tag: str, tag_prefix: str) -> CheckResult | None:
    if not tag.startswith(tag_prefix):
        return CheckResult(
            ok=False,
            reason=(
                f"Tag {tag!r} does not start with configured prefix {tag_prefix!r}"
            ),
        )
    return None


def _check_file_match(
    tag: str, tag_body: str, file_value: str, tag_prefix: str
) -> CheckResult | None:
    if tag_body != file_value:
        return CheckResult(
            ok=False,
            reason=(
                f"Tag {tag!r} does not equal {tag_prefix}{file_value}: the "
                "file's claimed data_version and the pushed tag must match"
            ),
        )
    return None


def _check_strictly_newer(
    tag: str,
    tag_version: tuple[int, int, int],
    tags: Iterable[str],
    tag_prefix: str,
) -> CheckResult | None:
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
    return None


def check_tag(
    *,
    tag: str,
    file_value: str,
    tags: Iterable[str],
    tag_prefix: str,
    today: tuple[int, int, int],
) -> CheckResult:
    """``validate`` step: tag matches file, is well-spelled, and strictly newest."""
    prefix_fail = _check_prefix(tag, tag_prefix)
    if prefix_fail is not None:
        return prefix_fail
    tag_body = tag[len(tag_prefix) :]
    try:
        tag_version = parse_calver(tag_body)
    except DataReleaseError as error:
        return CheckResult(ok=False, reason=str(error))
    try:
        parse_calver(file_value)
    except DataReleaseError as error:
        return CheckResult(ok=False, reason=str(error))
    file_fail = _check_file_match(tag, tag_body, file_value, tag_prefix)
    if file_fail is not None:
        return file_fail
    newer_fail = _check_strictly_newer(tag, tag_version, tags, tag_prefix)
    if newer_fail is not None:
        return newer_fail
    warnings: list[str] = []
    if (today[0], today[1]) > (tag_version[0], tag_version[1]):
        warnings.append(
            f"Data version {tag_body} is in a stale UTC month "
            f"(today is {today[0]}-{today[1]:02d}); the identifier is "
            "still valid"
        )
    return CheckResult(ok=True, warnings=tuple(warnings))
