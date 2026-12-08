"""The inputs of :meth:`vig_utils.harness.emit.Stamp.from_config` (ADR-harness §3).

Every value is read from one source (:mod:`.source`), so a git ref gives the
same stamp on every host. Each function fails closed with a :class:`ConfigError`.

- :func:`manifest_value` reads one key of the consumer's ``.vig-os``: flat
  ``KEY=value`` lines, ``#`` comments, values quoted as a shell would. A key
  that is missing, empty or set twice is an error.
- :func:`files_hash` hashes the files matched by ``harness_files``. Globs use
  ``*`` within one path segment and ``**`` across segments (ADR-harness §2).
  Each matched file contributes ``path\\0content\\0``, sorted by path, to one
  sha256. A glob that matches no file is an error, and so is a matched symlink
  or a file that is not UTF-8.

Known limit: a working tree is read as it is on disk, so a broad glob such as
``**`` also hashes untracked files (``.harness/events.jsonl`` among them) and
the hash then moves with them. A git ref hashes tracked files only. Keep
``harness_files`` to the config files it names by default.
"""

from __future__ import annotations

import hashlib
import shlex
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from vig_utils.harness.errors import ConfigError

if TYPE_CHECKING:
    from collections.abc import Iterable

    from vig_utils.harness.source import GitRef, WorkTree

    Source = WorkTree | GitRef

MANIFEST_PATH = ".vig-os"
_WILDCARDS = frozenset("*?[")


def manifest_value(source: Source, key: str, default: str | None = None) -> str:
    """The value of ``key`` in ``.vig-os``; raise ConfigError when missing, empty or repeated.

    With a ``default``, a missing or empty key reads as that default instead.
    """
    text = source.read(MANIFEST_PATH)
    if text is None:
        raise ConfigError([f"{MANIFEST_PATH}: not found"])
    values = []
    for line in text.splitlines():
        if line.startswith(f"{key}="):
            try:
                values.append(shlex.split(line.split("=", 1)[1], comments=True))
            except ValueError:
                raise ConfigError([f"{MANIFEST_PATH}: {key} is malformed"]) from None
    if len(values) > 1:
        raise ConfigError([f"{MANIFEST_PATH}: {key} is set twice"])
    if not values or not values[0]:
        if default is not None:
            return default
        raise ConfigError([f"{MANIFEST_PATH}: {key} is missing"])
    if len(values[0]) != 1:
        raise ConfigError([f"{MANIFEST_PATH}: {key} is malformed"])
    return values[0][0]


def _literal_prefix(glob: str) -> str:
    """The directory part of ``glob`` before its first wildcard segment."""
    literal = []
    for segment in glob.split("/")[:-1]:
        if _WILDCARDS & set(segment):
            break
        literal.append(segment)
    return "/".join(literal)


def expand(source: Source, glob: str) -> list[str]:
    """The files ``glob`` matches in ``source``, sorted."""
    if not _WILDCARDS & set(glob):
        return [glob] if source.read(glob) is not None else []
    pattern = PurePosixPath(glob)
    return [
        path
        for path in source.walk(_literal_prefix(glob))
        if PurePosixPath(path).full_match(pattern)
    ]


def files_hash(source: Source, globs: Iterable[str]) -> str:
    """``sha256:<hex>`` over ``path\\0content\\0`` of every matched file, sorted by path."""
    paths: set[str] = set()
    for glob in globs:
        matched = expand(source, glob)
        if not matched:
            raise ConfigError([f"harness_files: {glob!r} matches no file"])
        paths.update(matched)
    digest = hashlib.sha256()
    for path in sorted(paths):
        text = source.read(path)
        if text is None:
            raise ConfigError([f"{path}: not a regular file"])
        digest.update(f"{path}\0{text}\0".encode())
    return f"sha256:{digest.hexdigest()}"
