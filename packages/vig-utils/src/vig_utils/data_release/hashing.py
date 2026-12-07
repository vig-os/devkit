"""Shared sha256 streaming helpers.

The data-release lane hashes bytes in three contexts:

- A file on disk (``_sha256_file``), e.g. a packaged archive or an
  extracted payload member.
- A byte string already in memory (``_sha256_bytes``), e.g. the
  canonical manifest encoded for the trusted-comment binding.
- A file-like reader produced by ``tarfile.TarFile.extractfile``
  (``_sha256_stream``), e.g. a member streamed out of a ``.tar.zst``
  archive without being written to disk.

Refs: #1754
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path
    from typing import IO


_CHUNK = 1024 * 1024


def _sha256_stream(reader: IO[bytes]) -> tuple[str, int]:
    """Return ``(hex_digest, size)`` after streaming ``reader`` to EOF."""
    hasher = hashlib.sha256()
    size = 0
    while chunk := reader.read(_CHUNK):
        hasher.update(chunk)
        size += len(chunk)
    return hasher.hexdigest(), size


def _sha256_file(path: Path) -> tuple[str, int]:
    """Return ``(hex_digest, size)`` for ``path``; streams in 1 MiB chunks."""
    with path.open("rb") as fh:
        return _sha256_stream(fh)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
