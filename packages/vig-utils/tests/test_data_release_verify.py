"""Tests for the ``data-release verify`` subcommand.

See ``docs/rfcs/ADR-data-release-lane.md`` §5 / §6. ``verify`` is the
reference implementation for every reader (packaging, landing,
reconcile, consumers). Order of checks (strict): minisign signature,
trusted comment identity, manifest JSON identity, each archive
sha256/size, each archive member's sha256.

Exit codes: 0 ok; 1 tampering/invariant; 3 ``--partial`` saw missing
files but no tampering.

Refs: #1754
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

import pytest
from vig_utils import data_release as dr

if TYPE_CHECKING:
    from pathlib import Path

MINISIGN = shutil.which("minisign")


@pytest.fixture(scope="session")
def minisign_keypair(
    tmp_path_factory: pytest.TempPathFactory,
    require_minisign: str,
) -> dict[str, str]:
    """A password-less minisign keypair for the test session.

    The ``require_minisign`` conftest fixture skips locally and fails on
    CI (fix-round-1 T1), so a missing binary is never silently hidden.
    """
    key_dir = tmp_path_factory.mktemp("minisign-verify")
    secret = key_dir / "minisign.key"
    public = key_dir / "minisign.pub"
    subprocess.run(
        [require_minisign, "-G", "-f", "-W", "-s", str(secret), "-p", str(public)],
        check=True,
        capture_output=True,
    )
    return {"secret": str(secret), "public": str(public)}


def _build_sample(tmp_path: Path, keypair: dict[str, str]) -> dict[str, object]:
    """Build a signed release in ``tmp_path`` and return the manifest dict."""
    payload = tmp_path / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    (payload / "a.txt").write_bytes(b"alpha\n")
    (payload / "b.txt").write_bytes(b"beta\n")
    (payload / "nested").mkdir()
    (payload / "nested" / "c.bin").write_bytes(b"\x00\x01\x02")
    manifest = dr.build_package(
        tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="vig-os/sample"
    )
    dr.sign_manifest(tmp_path, secret_key=keypair["secret"], pubkey=keypair["public"])
    return manifest


def _invoke(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    old_out, old_err = os.sys.stdout, os.sys.stderr
    os.sys.stdout, os.sys.stderr = out, err
    try:
        code = dr.main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
    finally:
        os.sys.stdout, os.sys.stderr = old_out, old_err
    return code, out.getvalue(), err.getvalue()


# ── happy path ───────────────────────────────────────────────────────────────


def test_verify_directory_happy_path(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    code, stdout, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 0, stderr
    assert "status=ok" in stdout


def test_verify_archive_target_happy_path(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    archive = tmp_path / "sample-data-2026.12.0.tar.zst"
    code, stdout, _ = _invoke(
        ["verify", str(archive), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 0
    assert "status=ok" in stdout


def test_verify_json_output(tmp_path: Path, minisign_keypair: dict[str, str]) -> None:
    _build_sample(tmp_path, minisign_keypair)
    code, stdout, _ = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--json",
        ]
    )
    assert code == 0
    parsed = json.loads(stdout)
    assert parsed["status"] == "ok"
    assert parsed["tag"] == "data-2026.12.0"
    assert parsed["version"] == "2026.12.0"
    assert set(parsed["files_verified"]) >= {"a.txt", "b.txt", "nested/c.bin"}


# ── tamper cases ─────────────────────────────────────────────────────────────


def test_verify_detects_flipped_archive_byte(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    archive = tmp_path / "sample-data-2026.12.0.tar.zst"
    data = bytearray(archive.read_bytes())
    data[-5] ^= 0xFF
    archive.write_bytes(bytes(data))
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "archive" in stderr.lower() or "sha256" in stderr.lower()


def test_verify_detects_flipped_manifest_byte(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    manifest = tmp_path / "MANIFEST.json"
    raw = manifest.read_text("utf-8")
    manifest.write_text(raw.replace("2026.12.0", "2026.12.1"), encoding="utf-8")
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "signature" in stderr.lower() or "verify" in stderr.lower()


def test_verify_detects_replay_with_old_tag(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    """A valid signature over an older release must not pass as a newer tag.

    Exercises the ``expected_tag`` check directly through
    :func:`verify_release`: the trusted comment names the manifest's own
    (older) tag, but the caller wants a newer tag -- the replay case
    fails here instead of silently accepting the bundle.
    """
    _build_sample(tmp_path, minisign_keypair)
    with pytest.raises(dr.DataReleaseError, match="tag"):
        dr.verify_release(
            manifest_path=tmp_path / "MANIFEST.json",
            sig_path=tmp_path / "MANIFEST.json.minisig",
            archive_dir=tmp_path,
            pubkey=minisign_keypair["public"],
            expected_tag="data-2027.1.0",
        )


def test_verify_detects_trusted_comment_tampering(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    sig = tmp_path / "MANIFEST.json.minisig"
    raw = sig.read_text("utf-8")
    # Flip the tag in the trusted comment; signature over trusted comment
    # must now fail.
    tampered = raw.replace("tag=data-2026.12.0", "tag=data-2027.1.0")
    sig.write_text(tampered, encoding="utf-8")
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "signature" in stderr.lower() or "verify" in stderr.lower()


def test_verify_detects_member_tampering_via_extracted(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    # Flip a byte in the extracted copy, then verify --extracted.
    (tmp_path / "payload" / "a.txt").write_bytes(b"CORRUPT\n")
    code, _, stderr = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--extracted",
            str(tmp_path / "payload"),
        ]
    )
    assert code == 1
    assert "a.txt" in stderr


# ── --extracted + --partial ─────────────────────────────────────────────────


def test_verify_partial_missing_file_is_exit_3(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    (tmp_path / "payload" / "a.txt").unlink()
    code, _, stderr = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--extracted",
            str(tmp_path / "payload"),
            "--partial",
        ]
    )
    assert code == 3
    assert "a.txt" in stderr
    assert "missing" in stderr.lower()


def test_verify_partial_mix_missing_and_tampered(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    (tmp_path / "payload" / "a.txt").unlink()
    (tmp_path / "payload" / "b.txt").write_bytes(b"CORRUPT")
    code, _, stderr = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--extracted",
            str(tmp_path / "payload"),
            "--partial",
        ]
    )
    # tampering takes precedence over missing (exit 1).
    assert code == 1
    assert "b.txt" in stderr


# ── --offline ───────────────────────────────────────────────────────────────


def test_verify_offline_refuses_network(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    code, _, stderr = _invoke(
        [
            "verify",
            "data-2026.12.0",
            "--pubkey",
            minisign_keypair["public"],
            "--offline",
            "--repo",
            "vig-os/sample",
        ]
    )
    assert code == 2
    assert "offline" in stderr.lower() or "network" in stderr.lower()


# ── tag-target with mocked download ─────────────────────────────────────────


def test_verify_tag_target_downloads_and_verifies(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "payload").mkdir()
    (source / "payload" / "a.txt").write_bytes(b"alpha\n")
    dr.build_package(
        source,
        version="2026.12.0",
        tag="data-2026.12.0",
        repo="vig-os/sample",
    )
    dr.sign_manifest(
        source,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    # Intercept urllib.request.urlopen and serve bytes from ``source/``.
    source_files = {
        "MANIFEST.json": (source / "MANIFEST.json").read_bytes(),
        "MANIFEST.json.minisig": (source / "MANIFEST.json.minisig").read_bytes(),
        "sample-data-2026.12.0.tar.zst": (
            source / "sample-data-2026.12.0.tar.zst"
        ).read_bytes(),
    }

    class FakeResponse:
        def __init__(self, data: bytes) -> None:
            self._buf = io.BytesIO(data)

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            self._buf.close()

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

    def fake_urlopen(request: object, *args: object, **kwargs: object) -> FakeResponse:
        url = request.full_url if hasattr(request, "full_url") else str(request)
        name = url.rsplit("/", 1)[1]
        if name not in source_files:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return FakeResponse(source_files[name])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    code, stdout, stderr = _invoke(
        [
            "verify",
            "data-2026.12.0",
            "--pubkey",
            minisign_keypair["public"],
            "--repo",
            "vig-os/sample",
        ]
    )
    assert code == 0, stderr
    assert "status=ok" in stdout


# ── Public helpers for reconcile reuse ──────────────────────────────────────


def test_verify_release_bundle_pure_api(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    """The verifier is exposed as ``verify_release`` for programmatic reuse."""
    _build_sample(tmp_path, minisign_keypair)
    result = dr.verify_release(
        manifest_path=tmp_path / "MANIFEST.json",
        sig_path=tmp_path / "MANIFEST.json.minisig",
        archive_dir=tmp_path,
        pubkey=minisign_keypair["public"],
        expected_tag="data-2026.12.0",
    )
    assert result.ok
    assert result.tag == "data-2026.12.0"
    assert set(result.files_verified) >= {"a.txt", "b.txt", "nested/c.bin"}
