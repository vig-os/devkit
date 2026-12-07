"""Tests for the ``data-release package`` and ``sign`` subcommands.

See ``docs/rfcs/ADR-data-release-lane.md`` §3 for the package format and
hard gates.  ``package`` builds a deterministic ``tar.zst`` of
``<outdir>/payload/`` plus a canonical ``MANIFEST.json``; ``sign`` shells
out to ``minisign`` with a trusted comment that binds the release identity,
then immediately verifies against the committed public key.  The whole
point of the lane is that every byte the consumer downloads is covered by
a single signature over a manifest that names the release.

Refs: #1754
"""

from __future__ import annotations

import compression.zstd
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
from typing import TYPE_CHECKING

import pytest
from vig_utils import data_release as dr

if TYPE_CHECKING:
    from pathlib import Path

# A throwaway minisign keypair is generated for the test session when the
# binary is available; otherwise signing tests are skipped cleanly.
MINISIGN = shutil.which("minisign")


@pytest.fixture(scope="session")
def minisign_keypair(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """A password-less minisign keypair for the test session."""
    if MINISIGN is None:
        pytest.skip("minisign binary not available")
    key_dir = tmp_path_factory.mktemp("minisign")
    secret = key_dir / "minisign.key"
    public = key_dir / "minisign.pub"
    subprocess.run(
        [MINISIGN, "-G", "-f", "-W", "-s", str(secret), "-p", str(public)],
        check=True,
        capture_output=True,
    )
    return {"secret": str(secret), "public": str(public)}


# ── Payload builders ────────────────────────────────────────────────────────


def _build_payload(outdir: Path, files: dict[str, bytes]) -> Path:
    """Create ``outdir/payload/`` and populate it with ``files``."""
    payload = outdir / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        target = payload / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return payload


def _sample_payload(outdir: Path) -> Path:
    """A minimal three-file tree used by many tests."""
    return _build_payload(
        outdir,
        {
            "a.txt": b"alpha payload\n",
            "nested/b.json": b'{"k": "v"}\n',
            "nested/c.bin": b"\x00\x01\x02binary",
        },
    )


# ── package: happy path ─────────────────────────────────────────────────────


def test_package_builds_archive_and_manifest(tmp_path: Path) -> None:
    _sample_payload(tmp_path)
    manifest = dr.build_package(
        tmp_path,
        version="2026.12.0",
        tag="data-2026.12.0",
        repo="vig-os/nucl-parquet",
    )
    archive = tmp_path / "nucl-parquet-data-2026.12.0.tar.zst"
    manifest_file = tmp_path / "MANIFEST.json"
    assert archive.is_file()
    assert manifest_file.is_file()
    assert manifest["schema"] == 1
    assert manifest["repo"] == "vig-os/nucl-parquet"
    assert manifest["tag"] == "data-2026.12.0"
    assert manifest["version"] == "2026.12.0"
    assert manifest["file_count"] == 3
    assert set(manifest["files"]) == {"a.txt", "nested/b.json", "nested/c.bin"}
    for entry in manifest["files"].values():
        assert set(entry) == {"sha256", "size"}
        assert len(entry["sha256"]) == 64
        assert entry["size"] >= 0
    assert len(manifest["archives"]) == 1
    arch_entry = manifest["archives"][0]
    assert arch_entry["name"] == "nucl-parquet-data-2026.12.0.tar.zst"
    assert len(arch_entry["sha256"]) == 64
    assert arch_entry["size"] == archive.stat().st_size


def test_package_file_hashes_match_disk(tmp_path: Path) -> None:
    payload = _sample_payload(tmp_path)
    manifest = dr.build_package(
        tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
    )
    for rel, entry in manifest["files"].items():
        actual = hashlib.sha256((payload / rel).read_bytes()).hexdigest()
        assert entry["sha256"] == actual
        assert entry["size"] == (payload / rel).stat().st_size


def test_package_writes_canonical_manifest_json(tmp_path: Path) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    raw = (tmp_path / "MANIFEST.json").read_bytes()
    # newline-terminated and canonically ordered
    assert raw.endswith(b"\n")
    parsed = json.loads(raw)
    # Re-serialize with the same options and compare bytes to confirm the
    # file on disk is byte-for-byte canonical.
    expected = (
        json.dumps(parsed, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    assert raw == expected


def test_package_is_deterministic_second_build_is_byte_identical(
    tmp_path: Path,
) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    archive_bytes = (tmp_path / "o-data-2026.12.0.tar.zst").read_bytes()
    manifest_bytes = (tmp_path / "MANIFEST.json").read_bytes()
    # Scrub generated outputs, keep payload, build again.
    (tmp_path / "o-data-2026.12.0.tar.zst").unlink()
    (tmp_path / "MANIFEST.json").unlink()
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    assert (tmp_path / "o-data-2026.12.0.tar.zst").read_bytes() == archive_bytes
    assert (tmp_path / "MANIFEST.json").read_bytes() == manifest_bytes


def test_package_archive_members_equal_manifest_keys(tmp_path: Path) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    archive = tmp_path / "o-data-2026.12.0.tar.zst"
    with (
        compression.zstd.open(archive, "rb") as zf,
        tarfile.open(fileobj=zf, mode="r|") as tar,
    ):
        members = sorted(m.name for m in tar if m.isreg() and not m.name.endswith("/"))
    manifest = json.loads((tmp_path / "MANIFEST.json").read_text("utf-8"))
    assert set(members) == set(manifest["files"])


def test_package_tar_members_have_zeroed_metadata(tmp_path: Path) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    archive = tmp_path / "o-data-2026.12.0.tar.zst"
    with (
        compression.zstd.open(archive, "rb") as zf,
        tarfile.open(fileobj=zf, mode="r|") as tar,
    ):
        for member in tar:
            assert member.mtime == 0, member.name
            assert member.uid == 0, member.name
            assert member.gid == 0, member.name
            assert member.uname == "", member.name
            assert member.gname == "", member.name
            if member.isreg():
                assert member.mode == 0o644, member.name
            elif member.isdir():
                assert member.mode == 0o755, member.name
            else:
                pytest.fail(f"unexpected member type: {member.name}")


def test_package_members_are_sorted(tmp_path: Path) -> None:
    _build_payload(
        tmp_path,
        {
            "z.txt": b"z",
            "a.txt": b"a",
            "m/x.txt": b"x",
            "m/a.txt": b"a",
        },
    )
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    archive = tmp_path / "o-data-2026.12.0.tar.zst"
    with (
        compression.zstd.open(archive, "rb") as zf,
        tarfile.open(fileobj=zf, mode="r|") as tar,
    ):
        names = [m.name for m in tar if m.isreg()]
    assert names == sorted(names)


# ── package: gates ──────────────────────────────────────────────────────────


def test_package_rejects_empty_payload(tmp_path: Path) -> None:
    (tmp_path / "payload").mkdir()
    with pytest.raises(dr.DataReleaseError, match="file_count"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


def test_package_rejects_below_min_files(tmp_path: Path) -> None:
    _sample_payload(tmp_path)  # 3 files
    with pytest.raises(dr.DataReleaseError, match="file_count"):
        dr.build_package(
            tmp_path,
            version="2026.12.0",
            tag="data-2026.12.0",
            repo="o/r",
            min_files=10,
        )


def test_package_rejects_missing_payload_dir(tmp_path: Path) -> None:
    with pytest.raises(dr.ConfigError, match="payload"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


def test_package_rejects_symlinks(tmp_path: Path) -> None:
    payload = _sample_payload(tmp_path)
    (payload / "link").symlink_to("a.txt")
    with pytest.raises(dr.DataReleaseError, match="symlink"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


def test_package_rejects_fifo(tmp_path: Path) -> None:
    payload = _sample_payload(tmp_path)
    try:
        os.mkfifo(payload / "pipe")
    except OSError, NotImplementedError:
        pytest.skip("cannot create a fifo on this platform")
    with pytest.raises(dr.DataReleaseError, match="(special|regular)"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


def test_package_rejects_case_insensitive_collision(tmp_path: Path) -> None:
    _build_payload(tmp_path, {"README.md": b"x", "readme.md": b"y"})
    with pytest.raises(dr.DataReleaseError) as exc:
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )
    assert "README.md" in str(exc.value)
    assert "readme.md" in str(exc.value)


def test_package_rejects_newline_in_filename(tmp_path: Path) -> None:
    payload = _sample_payload(tmp_path)
    (payload / "bad\nname").write_bytes(b"x")
    with pytest.raises(dr.DataReleaseError, match="newline|control"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


def test_package_rejects_oversized_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sample_payload(tmp_path)
    # Pretend any archive we write is 3 GiB on disk.
    orig_stat = os.stat

    def fake_stat(path: object, *args: object, **kwargs: object) -> object:
        info = orig_stat(path, *args, **kwargs)
        name = os.fspath(path)
        if name.endswith(".tar.zst"):
            return os.stat_result(
                (
                    info.st_mode,
                    info.st_ino,
                    info.st_dev,
                    info.st_nlink,
                    info.st_uid,
                    info.st_gid,
                    3 * 1024**3,
                    info.st_atime,
                    info.st_mtime,
                    info.st_ctime,
                )
            )
        return info

    monkeypatch.setattr(os, "stat", fake_stat)
    with pytest.raises(dr.DataReleaseError, match="sharding"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


# ── package: CLI wiring ─────────────────────────────────────────────────────


def _invoke(argv: list[str], **kwargs: object) -> tuple[int, str, str]:
    """Run ``data_release.main`` and capture stdout/stderr/exit code."""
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


def test_cli_package_happy_path(tmp_path: Path) -> None:
    _sample_payload(tmp_path)
    code, stdout, _ = _invoke(
        [
            "package",
            str(tmp_path),
            "--version",
            "2026.12.0",
            "--tag",
            "data-2026.12.0",
            "--repo",
            "o/r",
        ]
    )
    assert code == 0
    # key=value lines
    lines = dict(line.split("=", 1) for line in stdout.strip().splitlines())
    assert lines["version"] == "2026.12.0"
    assert lines["tag"] == "data-2026.12.0"
    assert lines["archive"] == "o-data-2026.12.0.tar.zst"
    assert len(lines["manifest_sha256"]) == 64


def test_cli_package_min_files_flag(tmp_path: Path) -> None:
    _sample_payload(tmp_path)  # 3 files
    code, _, stderr = _invoke(
        [
            "package",
            str(tmp_path),
            "--version",
            "2026.12.0",
            "--tag",
            "data-2026.12.0",
            "--repo",
            "o/r",
            "--min-files",
            "10",
        ]
    )
    assert code == 1
    assert "file_count" in stderr


# ── sign ────────────────────────────────────────────────────────────────────


def test_sign_produces_minisig_and_self_verifies(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    sig = tmp_path / "MANIFEST.json.minisig"
    assert sig.is_file()
    # Independent re-verify with the binary confirms what we wrote.
    result = subprocess.run(
        [
            MINISIGN,
            "-V",
            "-m",
            str(tmp_path / "MANIFEST.json"),
            "-x",
            str(sig),
            "-p",
            minisign_keypair["public"],
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_sign_trusted_comment_binds_release_identity(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    # The trusted comment is the second non-sig line in the file.
    sig_text = (tmp_path / "MANIFEST.json.minisig").read_text("utf-8")
    assert "repo=o/r" in sig_text
    assert "tag=data-2026.12.0" in sig_text
    assert "version=2026.12.0" in sig_text
    assert "manifest_sha256=" in sig_text


def test_sign_rejects_mismatched_pubkey(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    if MINISIGN is None:
        pytest.skip("minisign not available")
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    # Generate a different key, verify against it instead of the one we
    # signed with. The immediate re-verify step must fail.
    other = tmp_path / "other"
    other.mkdir()
    other_pub = other / "minisign.pub"
    other_sec = other / "minisign.key"
    subprocess.run(
        [MINISIGN, "-G", "-f", "-W", "-s", str(other_sec), "-p", str(other_pub)],
        check=True,
        capture_output=True,
    )
    with pytest.raises(dr.DataReleaseError, match="verify|signature"):
        dr.sign_manifest(
            tmp_path,
            secret_key=minisign_keypair["secret"],
            pubkey=str(other_pub),
        )


def test_cli_sign_happy_path(tmp_path: Path, minisign_keypair: dict[str, str]) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    code, stdout, stderr = _invoke(
        [
            "sign",
            str(tmp_path),
            "--secret-key",
            minisign_keypair["secret"],
            "--pubkey",
            minisign_keypair["public"],
        ]
    )
    assert code == 0, stderr
    assert (tmp_path / "MANIFEST.json.minisig").is_file()
    assert "signature=ok" in stdout


def test_cli_sign_skips_when_binary_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sample_payload(tmp_path)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    monkeypatch.setattr(dr, "_which_minisign", lambda: None)
    code, _, stderr = _invoke(
        [
            "sign",
            str(tmp_path),
            "--secret-key",
            "/does/not/matter",
        ]
    )
    assert code == 2
    assert "minisign" in stderr
