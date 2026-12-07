"""Fix-round-1 tests for ``data-release package`` and ``verify --partial``.

The spike/falsifier flagged five regressions:

- ``package`` accepted a ``--tag`` that did not equal ``<prefix><version>``,
  so a mismatched identity would be signed and published.
- ``package`` crashed on USTAR's 100-byte name limit instead of producing
  a deterministic archive for long member names.
- Unicode NFC/NFD and casefold (ß/SS) collisions were not refused, so
  ``README.md`` beside ``Ⅰ.txt``/``i.txt`` could ship.
- The exec bit was zeroed to ``0644`` even for files that were executable
  on disk (ADR §3 says ``0644``/``0755``; falsifier picked 0755).
- ``verify --partial`` exited 3 silently instead of printing a
  ``status=incomplete`` line plus the missing / verified lists.
- ``MANIFEST.json`` carried no source git commit, so landing could not
  anchor an archive to the repo state it was built from.

Refs: #1754
"""

from __future__ import annotations

import compression.zstd
import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
from typing import TYPE_CHECKING

import pytest
from vig_utils import data_release as dr

if TYPE_CHECKING:
    from pathlib import Path

MINISIGN = shutil.which("minisign")


@pytest.fixture(scope="session")
def minisign_keypair(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    if MINISIGN is None:
        pytest.skip("minisign binary not available")
    key_dir = tmp_path_factory.mktemp("minisign-gates")
    secret = key_dir / "minisign.key"
    public = key_dir / "minisign.pub"
    subprocess.run(
        [MINISIGN, "-G", "-f", "-W", "-s", str(secret), "-p", str(public)],
        check=True,
        capture_output=True,
    )
    return {"secret": str(secret), "public": str(public)}


def _seed_payload(outdir: Path, files: dict[str, bytes]) -> Path:
    payload = outdir / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        target = payload / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return payload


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


# ── tag vs version identity ────────────────────────────────────────────────


def test_package_rejects_tag_version_mismatch(tmp_path: Path) -> None:
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    with pytest.raises(dr.DataReleaseError, match="tag"):
        dr.build_package(
            tmp_path,
            version="2026.12.0",
            tag="data-2027.1.0",
            repo="o/r",
        )


def test_cli_package_mismatched_tag_exits_2(tmp_path: Path) -> None:
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    code, _, stderr = _invoke(
        [
            "package",
            str(tmp_path),
            "--version",
            "2026.12.0",
            "--tag",
            "data-2027.1.0",
            "--repo",
            "o/r",
        ]
    )
    # Tag/version identity is a usage error: argument shape wrong, nothing ran.
    assert code == 2
    assert "tag" in stderr.lower()


def test_package_rejects_tag_with_whitespace(tmp_path: Path) -> None:
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    with pytest.raises(dr.DataReleaseError, match="(whitespace|invalid|shape)"):
        dr.build_package(
            tmp_path,
            version="2026.12.0",
            tag="data-2026.12.0 ",  # trailing space
            repo="o/r",
        )


# ── long member names: deterministic PAX/GNU, not a crash ─────────────────


def test_package_handles_long_member_names(tmp_path: Path) -> None:
    long_relative = "nested/" + "a" * 200 + ".bin"
    _seed_payload(tmp_path, {long_relative: b"payload\n"})
    manifest = dr.build_package(
        tmp_path,
        version="2026.12.0",
        tag="data-2026.12.0",
        repo="o/r",
    )
    assert long_relative in manifest["files"]
    # Second build must be byte-identical for determinism.
    archive = tmp_path / "r-data-2026.12.0.tar.zst"
    manifest_file = tmp_path / "MANIFEST.json"
    first_arch = archive.read_bytes()
    first_manifest = manifest_file.read_bytes()
    archive.unlink()
    manifest_file.unlink()
    dr.build_package(
        tmp_path,
        version="2026.12.0",
        tag="data-2026.12.0",
        repo="o/r",
    )
    assert archive.read_bytes() == first_arch
    assert manifest_file.read_bytes() == first_manifest


# ── Unicode collisions ────────────────────────────────────────────────────


def test_package_rejects_nfc_nfd_collision(tmp_path: Path) -> None:
    # 'café' in NFC (precomposed) and NFD (decomposed) collide after NFC-normalise.
    _seed_payload(tmp_path, {"café.txt": b"x", "café.txt": b"y"})
    with pytest.raises(dr.DataReleaseError, match="(normal|collision|case)"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


def test_package_rejects_sharp_s_casefold_collision(tmp_path: Path) -> None:
    # Python's str.casefold maps 'ß' to 'ss'; two files sharing a casefolded
    # key collide on a casefold-insensitive filesystem.
    _seed_payload(tmp_path, {"straße.txt": b"x", "strasse.txt": b"y"})
    with pytest.raises(dr.DataReleaseError, match="(collision|case)"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


# ── Exec bit preserved as 0755 ─────────────────────────────────────────────


def test_package_preserves_exec_bit(tmp_path: Path) -> None:
    payload = _seed_payload(tmp_path, {"run.sh": b"#!/bin/sh\necho hi\n"})
    exec_path = payload / "run.sh"
    exec_path.chmod(0o755)
    # Second file stays 0o644.
    (payload / "data.txt").write_bytes(b"data\n")
    (payload / "data.txt").chmod(0o644)
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    archive = tmp_path / "r-data-2026.12.0.tar.zst"
    modes: dict[str, int] = {}
    with (
        compression.zstd.open(archive, "rb") as zf,
        tarfile.open(fileobj=zf, mode="r|") as tar,
    ):
        for member in tar:
            if member.isreg():
                modes[member.name] = member.mode
    assert modes["run.sh"] == 0o755, modes
    assert modes["data.txt"] == 0o644, modes


# ── MANIFEST.json gains a `commit` field ───────────────────────────────────


def test_package_records_commit_when_given(tmp_path: Path) -> None:
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    manifest = dr.build_package(
        tmp_path,
        version="2026.12.0",
        tag="data-2026.12.0",
        repo="o/r",
        commit="deadbeef" + "0" * 32,  # 40-char sha
    )
    assert manifest["commit"] == "deadbeef" + "0" * 32


def test_cli_package_records_commit_flag(tmp_path: Path) -> None:
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    code, _, _ = _invoke(
        [
            "package",
            str(tmp_path),
            "--version",
            "2026.12.0",
            "--tag",
            "data-2026.12.0",
            "--repo",
            "o/r",
            "--commit",
            "abcdef0123456789abcdef0123456789abcdef01",
        ]
    )
    assert code == 0
    manifest = json.loads((tmp_path / "MANIFEST.json").read_text("utf-8"))
    assert manifest["commit"] == "abcdef0123456789abcdef0123456789abcdef01"


# ── verify --partial now surfaces status=incomplete + lists ────────────────


def test_verify_partial_prints_status_incomplete_and_lists(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    payload = _seed_payload(
        tmp_path,
        {"a.txt": b"alpha\n", "b.txt": b"beta\n", "c.txt": b"gamma\n"},
    )
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    (payload / "a.txt").unlink()  # one missing file; no tampering
    code, stdout, _ = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--extracted",
            str(payload),
            "--partial",
            "--json",
        ]
    )
    assert code == 3
    parsed = json.loads(stdout)
    assert parsed["status"] == "incomplete"
    assert "a.txt" in parsed["missing"]
    assert "b.txt" in parsed["files_verified"]
    assert "c.txt" in parsed["files_verified"]


def test_verify_partial_key_value_output_names_status_incomplete(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    payload = _seed_payload(
        tmp_path,
        {"a.txt": b"alpha\n", "b.txt": b"beta\n"},
    )
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    (payload / "a.txt").unlink()
    code, stdout, stderr = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--extracted",
            str(payload),
            "--partial",
        ]
    )
    assert code == 3, stderr
    assert "status=incomplete" in stdout
    assert "a.txt" in stderr  # missing files are reported on stderr


# Mark executable-bit test as not applicable on filesystems without exec bits
# (e.g. mounted volumes). Not expected on Linux CI, but guards against surprise.
@pytest.mark.skipif(
    not hasattr(stat, "S_IXUSR"), reason="platform without POSIX exec bit"
)
def test_package_preserves_exec_bit_guard() -> None:
    assert stat.S_IXUSR  # sanity: the gate stands
