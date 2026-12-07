"""The one reader used by packaging self-verify, landing, reconcile and consumers.

:func:`verify_release` runs the strict verification order from ADR §6:

1. minisign signature against the committed public key.
2. Trusted-comment identity (``manifest_sha256`` matches, and the
   ``repo``/``tag``/``version`` fields equal the manifest's; if an
   ``expected_tag`` is given, a tag mismatch catches a replay of an
   older release).
3. Each archive's sha256 and size equal the manifest.
4. Members: with ``extracted=None`` the archive is walked; with a
   directory, that tree is hashed instead. ``partial`` only affects
   the extracted-tree case.

Refs: #1754
"""

from __future__ import annotations

import compression.zstd
import json
import tarfile
from dataclasses import dataclass
from pathlib import Path

from .errors import DataReleaseError
from .hashing import _sha256_bytes, _sha256_file, _sha256_stream
from .minisign import _parse_trusted_comment, _verify_signature
from .package import format_set_diff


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


def load_manifest(path: Path) -> tuple[dict[str, object], bytes]:
    """Load ``MANIFEST.json`` and return ``(parsed, raw_bytes)``.

    Exposed as a package-public helper (no leading underscore) so
    ``reconcile`` and ``github`` do not need to reach across a private
    boundary.
    """
    if not path.is_file():
        raise DataReleaseError(f"Manifest file not found: {path}")
    raw = path.read_bytes()
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise DataReleaseError(
            f"{path}: not valid UTF-8 ({error.reason} at byte {error.start})"
        ) from error
    except json.JSONDecodeError as error:
        raise DataReleaseError(f"{path}: not valid JSON ({error.msg})") from error
    if not isinstance(parsed, dict):
        raise DataReleaseError(f"{path}: top-level value must be an object")
    return parsed, raw


# Legacy underscored alias retained for callers that reached into the
# private name; prefer ``load_manifest``.
_load_manifest = load_manifest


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


def _hash_tar_member(tar: tarfile.TarFile, member: tarfile.TarInfo) -> tuple[str, int]:
    """Stream a tar member through sha256; raise if it cannot be read."""
    reader = tar.extractfile(member)
    if reader is None:
        raise DataReleaseError(f"Cannot read member {member.name!r} from archive")
    return _sha256_stream(reader)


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
                digest, size = _hash_tar_member(tar, member)
                if digest != want["sha256"] or size != want["size"]:
                    tampered.append(member.name)
    missing = expected - seen
    if tampered:
        raise DataReleaseError(
            f"Archive members tampered: {', '.join(sorted(tampered))}"
        )
    if missing or (seen - expected):
        raise DataReleaseError(format_set_diff(seen, expected))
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
    # With ``partial``, missing files are no longer an exception: the
    # caller (:func:`verify_release`) folds them into a ``VerifyResult``
    # whose ``status`` is ``incomplete``. The pre-fix behaviour raised
    # :class:`IncompleteError`, which the CLI caught too early to print
    # the missing/verified lists (fix-round-1 F5).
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
