"""Build the deterministic ``tar.zst`` + canonical ``MANIFEST.json``.

The packaging step walks ``<outdir>/payload/`` in POSIX lexicographic
order, hashes each regular file, writes a ``USTAR`` tar (member metadata
zeroed, mode ``0o644``, ``mtime=0``) compressed with zstd level 19, then
re-reads the archive to verify every declared member is present. The
hard gates in ADR §3 (file-count floor, path safety, size ceiling, case
collision, set equality) all raise before the archive ships.

Refs: #1754
"""

from __future__ import annotations

import compression.zstd
import json
import stat as stat_mod
import tarfile
from pathlib import Path
from typing import TYPE_CHECKING

from .calver import parse_calver
from .errors import ConfigError, DataReleaseError
from .hashing import _sha256_file

if TYPE_CHECKING:
    from collections.abc import Iterable


# ADR §3 size ceiling: GitHub refuses release assets over 2 GiB.
ARCHIVE_SIZE_CEILING = 2 * 1024**3
# Zstandard compression level for the archive (ADR §3).
_ZSTD_LEVEL = 19
# Canonical JSON format for ``MANIFEST.json``: sorted keys, 2-space
# indent, UTF-8, ``\n``-terminated. Fixed so that two builds of the same
# payload produce byte-identical manifests.
_MANIFEST_INDENT = 2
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


def _canonical_manifest_bytes(manifest: dict[str, object]) -> bytes:
    """Canonical JSON encoding of ``manifest`` (sorted keys, ``\\n``-terminated)."""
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


def format_set_diff(archive_members: set[str], manifest_keys: set[str]) -> str:
    """Return a ``+/-`` listing that names both diff directions.

    Package-public helper so verify can print the same diff without
    reaching into a private attribute (``_format_set_diff`` kept below
    as a legacy alias).
    """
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


# Legacy underscored alias for the pre-fix-round-1 name.
_format_set_diff = format_set_diff


def _collect_payload_files(payload: Path, min_files: int) -> list[tuple[str, Path]]:
    """Walk payload, enforce the file-count floor and case-collision gate."""
    members = _walk_payload(payload)
    if len(members) < min_files:
        raise DataReleaseError(
            f"file_count {len(members)} below minimum {min_files}: refuse to "
            "publish an underfilled dataset"
        )
    _check_case_collisions(rel for rel, _ in members)
    return members


def _hash_payload_members(
    members: list[tuple[str, Path]],
) -> dict[str, dict[str, object]]:
    """Hash every payload file and build the manifest's ``files`` map."""
    files: dict[str, dict[str, object]] = {}
    for relpath, abs_path in members:
        digest, size = _sha256_file(abs_path)
        files[relpath] = {"sha256": digest, "size": size}
    return files


def _write_and_gate_archive(
    archive_path: Path,
    archive_name: str,
    members: list[tuple[str, Path]],
    files: dict[str, dict[str, object]],
) -> tuple[str, int]:
    """Write the deterministic archive and run the size and set-equality gates."""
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
        raise DataReleaseError(format_set_diff(archive_members, manifest_keys))
    return arch_sha, arch_size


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

    members = _collect_payload_files(payload, min_files)
    files = _hash_payload_members(members)
    arch_sha, arch_size = _write_and_gate_archive(
        archive_path, archive_name, members, files
    )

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
