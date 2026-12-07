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
import re
import tarfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .errors import DataReleaseError
from .hashing import _sha256_bytes, _sha256_file, _sha256_stream
from .minisign import _parse_trusted_comment, _verify_signature
from .package import format_set_diff

# Archive asset names must be plain basenames; a slash, ``..`` or other
# path syntax in a manifest-supplied name would let a tampered manifest
# escape the workdir on the consumer side (fix-round-1 C3 / F2).
_ARCHIVE_BASENAME_RE = re.compile(r"\A[A-Za-z0-9._-]+\Z")
# ``schema`` values we understand; bumped when the manifest shape changes.
_SUPPORTED_SCHEMAS = frozenset({1})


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
    expected_repo: str | None = None,
) -> None:
    """Enforce manifest ↔ trusted comment ↔ requested-tag identity.

    ``expected_repo`` (fix-round-1 C2) refuses a bundle whose signed
    ``repo`` field disagrees with the caller's: a bundle signed for
    ``vig-os/sample`` must never pass as a release of ``evil-org/stolen``.
    """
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
    if expected_repo is not None and trusted["repo"] != expected_repo:
        raise DataReleaseError(
            f"Repo mismatch: manifest says repo={trusted['repo']!r} but "
            f"caller is verifying as {expected_repo!r} (a signed bundle "
            "from another repo cannot be substituted)"
        )


def _check_manifest_structure(manifest: dict[str, object]) -> None:
    """Structural gates independent of signature / disk state (fix-round-1 F3)."""
    schema = manifest.get("schema")
    if schema not in _SUPPORTED_SCHEMAS:
        raise DataReleaseError(
            f"Manifest schema={schema!r} is not supported "
            f"(known: {sorted(_SUPPORTED_SCHEMAS)})"
        )
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise DataReleaseError("Manifest 'files' map is missing or wrong type")
    declared_count = manifest.get("file_count")
    if declared_count != len(files):
        raise DataReleaseError(
            f"Manifest file_count={declared_count!r} disagrees with "
            f"len(files)={len(files)}"
        )
    for name, entry in files.items():
        if not isinstance(name, str) or not name:
            raise DataReleaseError(
                f"Manifest file key is not a non-empty string: {name!r}"
            )
        if name != unicodedata.normalize("NFC", name):
            raise DataReleaseError(f"Manifest file key {name!r} is not NFC-normalised")
        if name.startswith("/"):
            raise DataReleaseError(
                f"Manifest file key {name!r} is absolute; refuse absolute paths"
            )
        parts = name.split("/")
        if any(part in ("", "..", ".") for part in parts):
            raise DataReleaseError(
                f"Manifest file key {name!r} contains empty, '.' or '..' components"
            )
        if not isinstance(entry, dict):
            raise DataReleaseError(
                f"Manifest 'files[{name!r}]' is not a dict: {entry!r}"
            )
        if not isinstance(entry.get("sha256"), str) or not isinstance(
            entry.get("size"), int
        ):
            raise DataReleaseError(
                f"Manifest 'files[{name!r}]' missing sha256/size fields"
            )
    archives = manifest.get("archives")
    if not isinstance(archives, list) or not archives:
        raise DataReleaseError("Manifest 'archives' list is missing or empty")
    archive_names: set[str] = set()
    for entry in archives:
        if not isinstance(entry, dict):
            raise DataReleaseError(f"Manifest archive entry is not a dict: {entry!r}")
        name = entry.get("name")
        if not isinstance(name, str) or not _ARCHIVE_BASENAME_RE.match(name):
            raise DataReleaseError(
                f"Manifest archive name {name!r} is not a plain basename "
                "(allowed: letters, digits, '.', '_', '-')"
            )
        if name in archive_names:
            raise DataReleaseError(
                f"Manifest 'archives' contains duplicate entries for {name!r}"
            )
        archive_names.add(name)
        if not isinstance(entry.get("sha256"), str) or not isinstance(
            entry.get("size"), int
        ):
            raise DataReleaseError(
                f"Manifest archive {name!r} is missing sha256/size fields"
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


def _walk_extracted_tree(extracted: Path) -> set[str]:
    """Return the relative paths of every regular file under ``extracted``.

    Symlinks are refused (they could escape the tree); other non-regular
    files are refused too, so the walk only ever returns real on-disk
    regular files.
    """
    seen: set[str] = set()
    stack: list[tuple[str, Path]] = [("", extracted)]
    while stack:
        rel_dir, abs_dir = stack.pop()
        for child in abs_dir.iterdir():
            if child.is_symlink():
                raise DataReleaseError(f"Extracted tree contains a symlink: {child}")
            rel = f"{rel_dir}/{child.name}" if rel_dir else child.name
            if child.is_dir():
                stack.append((rel, child))
            elif child.is_file():
                seen.add(rel)
            else:
                raise DataReleaseError(
                    f"Extracted tree contains a non-regular entry: {child}"
                )
    return seen


def _check_extracted_tree(
    manifest: dict[str, object], extracted: Path, *, partial: bool
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Hash each file in ``extracted`` and compare to the manifest.

    Returns ``(verified, missing, tampered)``. With ``partial=False``, a
    non-empty ``missing`` must raise. ``tampered`` always raises.
    Rogue extras (files on disk the manifest does not name) are flagged
    as tampered too (fix-round-1 F3).
    """
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise DataReleaseError("Manifest 'files' map is missing")
    expected = set(files)
    on_disk = _walk_extracted_tree(extracted)
    extras = sorted(on_disk - expected)
    if extras:
        raise DataReleaseError(
            f"Extracted tree carries extra files not in the manifest: "
            f"{', '.join(extras)}"
        )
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
    # With ``partial``, missing files are folded into a ``VerifyResult``
    # (``status=incomplete``) by the caller.
    return tuple(verified), tuple(missing), tuple(tampered)


def verify_release(
    *,
    manifest_path: Path,
    sig_path: Path,
    archive_dir: Path,
    pubkey: str | Path,
    expected_tag: str | None = None,
    expected_repo: str | None = None,
    extracted: Path | None = None,
    partial: bool = False,
    archive_target: Path | None = None,
) -> VerifyResult:
    """Verify a built release against its signature and manifest.

    Order (strict):

    1. minisign signature against ``pubkey``.
    2. Manifest structural gates (schema, file_count, path shape,
       archive basenames, no duplicates). Fix-round-1 F3.
    3. Trusted-comment identity: ``manifest_sha256`` matches, and the
       ``repo``/``tag``/``version`` fields equal the manifest's; if
       ``expected_tag`` is given, the trusted comment's ``tag`` equals it
       (replay of older release fails here). ``expected_repo`` refuses
       a different repo's signed bundle.
    4. Each archive's sha256 and size equal the manifest.
    5. If ``archive_target`` is given, the pointed-at file's basename
       must be a declared archive (fix-round-1 F1).
    6. Members: with ``extracted=None`` the archive is walked; with a
       directory, that tree is hashed instead. ``partial`` only affects
       the extracted-tree case.
    """
    pubkey_path = Path(pubkey)
    _verify_signature(manifest_path, sig_path, pubkey_path)
    manifest, raw = load_manifest(manifest_path)
    _check_manifest_structure(manifest)
    manifest_sha = _sha256_bytes(raw)
    trusted = _parse_trusted_comment(sig_path.read_text("utf-8"))
    _check_identity(manifest, manifest_sha, trusted, expected_tag, expected_repo)
    if archive_target is not None:
        _check_archive_target(manifest, archive_target)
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


def _check_archive_target(manifest: dict[str, object], archive_target: Path) -> None:
    """When verify is pointed at an archive, confirm it's declared.

    Pre-fix, ``verify <archive.tar.zst>`` ignored the named file and
    only trusted the sibling MANIFEST.json (fix-round-1 F1).
    """
    archives = manifest["archives"]  # already validated by structure check
    declared = {entry["name"] for entry in archives}  # type: ignore[union-attr,index]
    if archive_target.name not in declared:
        raise DataReleaseError(
            f"Archive target {archive_target.name!r} is not declared in the "
            f"manifest (archives: {sorted(declared)})"
        )
