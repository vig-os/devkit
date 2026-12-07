"""Everything that shells out to the ``minisign`` binary.

``sign_manifest`` writes ``MANIFEST.json.minisig`` next to the manifest,
binding ``repo``/``tag``/``version``/``manifest_sha256`` in the
trusted-comment line, and immediately self-verifies against the
committed public key.  ``_verify_signature`` is the one entry point for
every other verify path (release-bundle verify, reconcile,
tag-via-download).

Refs: #1754
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .config import resolve_pubkey
from .errors import ConfigError, DataReleaseError
from .hashing import _sha256_bytes

_MINISIGN_PUBKEY_RE = re.compile(r"\A[A-Za-z0-9+/=]{56}\Z")


def _which_minisign() -> str | None:
    """Return the resolved ``minisign`` path, or ``None`` if not on PATH.

    Kept as its own function so tests can monkeypatch the lookup without
    touching the binary cache used by :func:`shutil.which`.
    """
    return shutil.which("minisign")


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


def _parse_trusted_comment(sig_text: str) -> dict[str, str]:
    """Extract ``key=value`` pairs from the signature's trusted-comment line.

    minisign writes ``trusted comment: repo=… tag=… version=… manifest_sha256=…``
    as the third non-blank line. We do not enforce the full set here --
    :func:`vig_utils.data_release.verify.verify_release` does -- just parse
    everything after ``:``.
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


def _read_sign_password(password_env: str | None) -> str | None:
    """Pull the signing key password from ``password_env``, or raise."""
    if not password_env:
        return None
    password = os.environ.get(password_env)
    if password is None:
        raise ConfigError(f"--password-env {password_env}: that env var is not set")
    return password


def _do_sign(
    binary: str,
    secret_key: str,
    manifest_path: Path,
    sig_path: Path,
    trusted_comment: str,
    password: str | None,
) -> None:
    """Produce ``sig_path`` by calling ``minisign -S``; clean up on failure."""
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


def _self_verify(
    binary: str,
    manifest_path: Path,
    sig_path: Path,
    pubkey_path: Path,
) -> None:
    """Verify a just-written signature; delete it and raise on failure."""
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
    pubkey_path = resolve_pubkey(pubkey)
    if not pubkey_path.is_file():
        raise ConfigError(f"Public key file not found: {pubkey_path}")

    password = _read_sign_password(password_env)
    _do_sign(binary, secret_key, manifest_path, sig_path, trusted_comment, password)
    _self_verify(binary, manifest_path, sig_path, pubkey_path)
    return sig_path


def verify_signature(manifest_path: Path, sig_path: Path, pubkey: Path) -> None:
    """Run ``minisign -V`` and raise on failure.

    Package-public name (fix-round-2 S7). ``_verify_signature`` is kept as
    a legacy alias below so pre-fix callers keep working.
    """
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


# Legacy underscored alias retained; prefer ``verify_signature``.
_verify_signature = verify_signature


__all__ = [
    "_is_valid_minisign_pubkey",
    "_parse_trusted_comment",
    "_read_manifest_identity",
    "_run_minisign",
    "_verify_signature",
    "_which_minisign",
    "sign_manifest",
    "verify_signature",
]
