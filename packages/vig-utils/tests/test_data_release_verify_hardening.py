"""Fix-round-1 tests for verify ordering, target safety, and manifest shape.

The spike/falsifier flagged several load-bearing regressions in the
reader path. These tests pin the fixes:

- ``verify <path/to/archive.tar.zst>`` must compare the named archive
  to the manifest: a stand-alone file next to the manifest is trusted
  only if its basename is listed in ``archives[*].name`` with a matching
  sha/size (fix-round-1 F1).
- The tag-download path must verify the minisign signature over
  ``MANIFEST.json`` before downloading any archive whose name came from
  the manifest. A path-traversal basename in the (unsigned) manifest
  must never cause a write outside the workdir (fix-round-1 F2 / C3).
- The verifier must enforce ``schema == 1``, ``file_count == len(files)``,
  reject non-normalised / absolute / ``..`` members, reject duplicate
  archive names, and reject non-dict entries without crashing with a
  ``TypeError`` (fix-round-1 F3).
- With ``--extracted``, extra files on disk are reported as tampered
  so a consumer notices a rogue addition.
- ``verify <tag>`` enforces the manifest's ``repo`` equals the repo
  being verified so a different repo's signed bundle cannot be
  substituted (fix-round-1 C2).
- ``gh api`` 404 is classified by HTTP status (``gh api -i``), not by a
  substring match on ``gh``'s stderr (fix-round-1 C6).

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
def minisign_keypair(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    if MINISIGN is None:
        pytest.skip("minisign binary not available")
    key_dir = tmp_path_factory.mktemp("minisign-verify-hardening")
    secret = key_dir / "minisign.key"
    public = key_dir / "minisign.pub"
    subprocess.run(
        [MINISIGN, "-G", "-f", "-W", "-s", str(secret), "-p", str(public)],
        check=True,
        capture_output=True,
    )
    return {"secret": str(secret), "public": str(public)}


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


def _build_sample(tmp_path: Path, keypair: dict[str, str]) -> dict[str, object]:
    payload = tmp_path / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    (payload / "a.txt").write_bytes(b"alpha\n")
    (payload / "b.txt").write_bytes(b"beta\n")
    manifest = dr.build_package(
        tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="vig-os/sample"
    )
    dr.sign_manifest(tmp_path, secret_key=keypair["secret"], pubkey=keypair["public"])
    return manifest


# ── F1: archive-target verify checks the actual archive bytes ──────────────


def test_verify_archive_target_detects_wrong_archive(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    # Stuff an unrelated file over the real archive, keeping its name.
    archive = tmp_path / "sample-data-2026.12.0.tar.zst"
    archive.write_bytes(b"not an archive\n")
    code, _, stderr = _invoke(
        ["verify", str(archive), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "sha256" in stderr.lower() or "archive" in stderr.lower()


def test_verify_archive_target_rejects_unrelated_file(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    # Point verify at a file that is NOT a declared archive.
    stranger = tmp_path / "stranger.tar.zst"
    stranger.write_bytes(b"random bytes\n")
    code, _, stderr = _invoke(
        ["verify", str(stranger), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    # The verifier names the mismatch, not a generic "OK".
    assert "stranger" in stderr or "archive" in stderr.lower()


# ── F2 / C3: path traversal via basename is refused, signature verifies first


def test_verify_tag_refuses_path_traversal_archive_name(
    tmp_path: Path, minisign_keypair: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "payload").mkdir()
    (source / "payload" / "a.txt").write_bytes(b"alpha\n")
    dr.build_package(
        source, version="2026.12.0", tag="data-2026.12.0", repo="vig-os/sample"
    )
    dr.sign_manifest(
        source, secret_key=minisign_keypair["secret"], pubkey=minisign_keypair["public"]
    )
    # Rewrite MANIFEST.json to declare an archive with a traversal name. The
    # signature over the original manifest will NO LONGER verify, so the
    # download loop must never run; but if it did, the basename gate is
    # the second line of defence.
    manifest_path = source / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    manifest["archives"][0]["name"] = "../../ESCAPED"
    manifest_path.write_bytes(
        (
            json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
    )

    files = {
        "MANIFEST.json": manifest_path.read_bytes(),
        "MANIFEST.json.minisig": (source / "MANIFEST.json.minisig").read_bytes(),
    }

    class FakeResponse:
        def __init__(self, data: bytes) -> None:
            self._buf = io.BytesIO(data)

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *_: object) -> None:
            self._buf.close()

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

    def fake_urlopen(request: object, *_: object, **__: object) -> FakeResponse:
        url = request.full_url if hasattr(request, "full_url") else str(request)
        name = url.rsplit("/", 1)[1]
        if name not in files:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return FakeResponse(files[name])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    code, _, _ = _invoke(
        [
            "verify",
            "data-2026.12.0",
            "--pubkey",
            minisign_keypair["public"],
            "--repo",
            "vig-os/sample",
        ]
    )
    # Signature verification happens before archive download now, so we
    # either fail on the signature (tampered manifest) or on the basename
    # allowlist. Either way, nothing is written under ``..``.
    assert code == 1
    assert not (tmp_path.parent.parent / "ESCAPED").exists()


# ── F3: structural manifest validation ────────────────────────────────────


def test_verify_rejects_unknown_schema_version(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    manifest_path = tmp_path / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    manifest["schema"] = 999
    manifest_path.write_bytes(
        (
            json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
    )
    # Resign so the signature is over our mutated manifest.
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "schema" in stderr.lower()


def test_verify_rejects_file_count_mismatch(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    manifest_path = tmp_path / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    manifest["file_count"] = manifest["file_count"] + 10
    manifest_path.write_bytes(
        (
            json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
    )
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "file_count" in stderr


def test_verify_rejects_absolute_path_in_files(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    manifest_path = tmp_path / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    files = manifest["files"]
    first_key = next(iter(files))
    files["/etc/shadow"] = files.pop(first_key)
    manifest["file_count"] = len(files)
    manifest_path.write_bytes(
        (
            json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
    )
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "absolute" in stderr.lower() or "/etc/shadow" in stderr


def test_verify_rejects_duplicate_archive_names(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    manifest_path = tmp_path / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    first = manifest["archives"][0]
    manifest["archives"] = [first, dict(first)]  # duplicate name
    manifest_path.write_bytes(
        (
            json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
    )
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    assert "duplicate" in stderr.lower()


def test_verify_rejects_non_dict_files_entry(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    _build_sample(tmp_path, minisign_keypair)
    manifest_path = tmp_path / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    first_key = next(iter(manifest["files"]))
    manifest["files"][first_key] = "not a dict"
    manifest_path.write_bytes(
        (
            json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")
    )
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    code, _, stderr = _invoke(
        ["verify", str(tmp_path), "--pubkey", minisign_keypair["public"]]
    )
    assert code == 1
    # Must be a clean message, not a TypeError.
    assert "Traceback" not in stderr
    assert first_key in stderr or "dict" in stderr.lower()


# ── Extracted: extras on disk are flagged ─────────────────────────────────


def test_verify_extracted_reports_extra_files(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    payload = tmp_path / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    (payload / "a.txt").write_bytes(b"alpha\n")
    dr.build_package(tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r")
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    # Rogue extra on disk; no manifest entry for it.
    (payload / "extra.txt").write_bytes(b"not in the manifest\n")
    code, _, stderr = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--extracted",
            str(payload),
        ]
    )
    assert code == 1
    assert "extra.txt" in stderr


# ── C2: repo identity against the signed manifest ──────────────────────────


def test_verify_tag_target_rejects_different_repo(
    tmp_path: Path, minisign_keypair: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "payload").mkdir()
    (source / "payload" / "a.txt").write_bytes(b"alpha\n")
    dr.build_package(
        source, version="2026.12.0", tag="data-2026.12.0", repo="vig-os/sample"
    )
    dr.sign_manifest(
        source,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    # Serve the signed-for-sample bundle over a request for an UNRELATED repo.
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

        def __exit__(self, *_: object) -> None:
            self._buf.close()

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

    def fake_urlopen(request: object, *_: object, **__: object) -> FakeResponse:
        url = request.full_url if hasattr(request, "full_url") else str(request)
        name = url.rsplit("/", 1)[1]
        if name not in source_files:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return FakeResponse(source_files[name])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    code, _, stderr = _invoke(
        [
            "verify",
            "data-2026.12.0",
            "--pubkey",
            minisign_keypair["public"],
            "--repo",
            "evil-org/stolen",
        ]
    )
    assert code == 1
    assert "repo" in stderr.lower() or "vig-os/sample" in stderr, stderr


# ── C6: 404 via HTTP status, not stderr substring ──────────────────────────


def test_gh_404_from_http_status_not_substring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Install a fake ``gh`` that returns 1 with an UNINFORMATIVE stderr; the
    # 404 signal must come from the ``-i`` header path, not a substring match.
    captured_argv: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured_argv.append(list(argv))
        return subprocess.CompletedProcess(
            args=argv,
            returncode=1,
            stdout="HTTP/2.0 404 Not Found\n\n",
            stderr="gh: request failed",
        )

    monkeypatch.setattr(dr.github, "_run_gh_api", fake_run)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "catalog.json").write_text(
        '{"data_version": "2026.12.0"}\n', encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, stdout, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    # 404 must be classified as "not published" -> exit 1, not exit 2.
    assert code == 1, stderr
    assert "not found" in stderr.lower() or "not published" in stderr.lower()
    # The ``gh api`` call must have used ``-i`` to get the status line.
    assert any("-i" in argv for argv in captured_argv), captured_argv
