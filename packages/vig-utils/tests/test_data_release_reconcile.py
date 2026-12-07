"""Tests for the ``data-release reconcile`` and ``preflight`` subcommands.

ADR §5: ``reconcile`` checks that the version claimed on the default
branch is published as ``<prefix><v>``, not draft, carries
``MANIFEST.json`` + ``.minisig`` + every archive, each asset is
``uploaded`` with a ``digest`` that matches the manifest, and the
signature verifies. Exit codes: 0 holds, 1 violated, 2 couldn't
determine.

``preflight`` checks that the version source is readable and valid,
the public key is committed and parses as a minisign key, the signing
secret env vars are present, and the workflow is active.

Refs: #1754
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from vig_utils import data_release as dr

MINISIGN = shutil.which("minisign")


@pytest.fixture(scope="session")
def minisign_keypair(
    tmp_path_factory: pytest.TempPathFactory,
    require_minisign: str,
) -> dict[str, str]:
    key_dir = tmp_path_factory.mktemp("minisign-reconcile")
    secret = key_dir / "minisign.key"
    public = key_dir / "minisign.pub"
    subprocess.run(
        [require_minisign, "-G", "-f", "-W", "-s", str(secret), "-p", str(public)],
        check=True,
        capture_output=True,
    )
    return {"secret": str(secret), "public": str(public)}


def _build_published_release(
    tmp_path: Path, keypair: dict[str, str]
) -> dict[str, object]:
    """Build a signed release the gh-api mocker then serves as 'published'."""
    (tmp_path / "payload").mkdir(parents=True)
    (tmp_path / "payload" / "a.txt").write_bytes(b"alpha\n")
    manifest = dr.build_package(
        tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="vig-os/sample"
    )
    dr.sign_manifest(tmp_path, secret_key=keypair["secret"], pubkey=keypair["public"])
    return manifest


def _make_release_payload(
    tmp_path: Path, manifest: dict[str, object], *, draft: bool = False
) -> dict[str, object]:
    """Shape the fake GET /releases/tags/<tag> response."""
    assets = [
        {
            "name": "MANIFEST.json",
            "state": "uploaded",
            "digest": f"sha256:{dr._sha256_file(tmp_path / 'MANIFEST.json')[0]}",
        },
        {
            "name": "MANIFEST.json.minisig",
            "state": "uploaded",
            "digest": None,  # minisig: unknown digest is a warning, not a fail
        },
    ]
    for entry in manifest["archives"]:  # type: ignore[union-attr]
        assets.append(
            {
                "name": entry["name"],  # type: ignore[index]
                "state": "uploaded",
                "digest": f"sha256:{entry['sha256']}",  # type: ignore[index]
            }
        )
    return {
        "name": manifest["tag"],  # type: ignore[index]
        "tag_name": manifest["tag"],  # type: ignore[index]
        "draft": draft,
        "assets": assets,
    }


def _install_gh_mock(
    monkeypatch: pytest.MonkeyPatch,
    release_body: dict[str, object] | None,
    *,
    http_status: int = 200,
) -> list[list[str]]:
    """Replace ``gh api`` calls with an in-memory response.

    ``None`` body with ``http_status=404`` simulates 'release not found';
    ``http_status=500`` simulates an unavailable API.
    """
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        if argv[0] != "gh":
            raise AssertionError(f"unexpected subprocess call: {argv}")
        if argv[:2] != ["gh", "api"]:
            raise AssertionError(f"unexpected gh args: {argv}")
        # The CLI calls ``gh api -i`` so the status line is in stdout.
        if http_status == 404:
            return subprocess.CompletedProcess(
                args=argv,
                returncode=1,
                stdout="HTTP/2.0 404 Not Found\n\n",
                stderr="gh: Not Found (HTTP 404)",
            )
        if http_status >= 500:
            return subprocess.CompletedProcess(
                args=argv,
                returncode=1,
                stdout=f"HTTP/2.0 {http_status} Internal Server Error\n\n",
                stderr=f"gh: Internal Server Error (HTTP {http_status})",
            )
        body = json.dumps(release_body or {})
        return subprocess.CompletedProcess(
            args=argv,
            returncode=0,
            stdout=f"HTTP/2.0 {http_status} OK\n\n{body}",
            stderr="",
        )

    monkeypatch.setattr(dr.github, "_run_gh_api", fake_run)
    return calls


def _install_download_mock(monkeypatch: pytest.MonkeyPatch, source_dir: Path) -> None:
    """Replace :func:`dr._download` with a filesystem copy from ``source_dir``."""

    def fake_download(
        url: str,
        target: Path,
        *,
        chunk: int = 0,
        max_bytes: int | None = None,
    ) -> None:
        name = url.rsplit("/", 1)[1]
        source = source_dir / name
        if not source.is_file():
            raise dr.DataReleaseError(f"Download failed for {url}: HTTP 404 Not Found")
        target.write_bytes(source.read_bytes())

    monkeypatch.setattr(dr.github, "_download", fake_download)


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


def _write_version_file(tmp_path: Path, version: str) -> None:
    path = tmp_path / "data" / "catalog.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"data_version": version}, indent=2) + "\n")


# ── reconcile ───────────────────────────────────────────────────────────────


def test_reconcile_published_and_complete_exits_0(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _build_published_release(tmp_path, minisign_keypair)
    _install_gh_mock(monkeypatch, _make_release_payload(tmp_path, manifest))
    _install_download_mock(monkeypatch, tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    monkeypatch.setenv("DEVKIT_DATA_PUBKEY", minisign_keypair["public"])
    code, stdout, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 0, stderr
    assert "status=ok" in stdout


def test_reconcile_release_not_found_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_gh_mock(monkeypatch, None, http_status=404)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 1
    assert "not found" in stderr.lower() or "not published" in stderr.lower()


def test_reconcile_server_error_exits_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_gh_mock(monkeypatch, None, http_status=500)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 2
    assert "gh" in stderr.lower() or "api" in stderr.lower()


def test_reconcile_draft_release_exits_1(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _build_published_release(tmp_path, minisign_keypair)
    _install_gh_mock(
        monkeypatch,
        _make_release_payload(tmp_path, manifest, draft=True),
    )
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 1
    assert "draft" in stderr.lower()


def test_reconcile_missing_asset_exits_1(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _build_published_release(tmp_path, minisign_keypair)
    body = _make_release_payload(tmp_path, manifest)
    # Drop the archive.
    body["assets"] = [a for a in body["assets"] if "tar.zst" not in a["name"]]  # type: ignore[index]
    _install_gh_mock(monkeypatch, body)
    _install_download_mock(monkeypatch, tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 1
    assert "sample-data-2026.12.0.tar.zst" in stderr


def test_reconcile_asset_state_not_uploaded_exits_1(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _build_published_release(tmp_path, minisign_keypair)
    body = _make_release_payload(tmp_path, manifest)
    for asset in body["assets"]:  # type: ignore[union-attr]
        if "tar.zst" in asset["name"]:  # type: ignore[index]
            asset["state"] = "new"  # type: ignore[index]
    _install_gh_mock(monkeypatch, body)
    _install_download_mock(monkeypatch, tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 1
    assert "state" in stderr.lower()


def test_reconcile_asset_digest_mismatch_exits_1(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _build_published_release(tmp_path, minisign_keypair)
    body = _make_release_payload(tmp_path, manifest)
    for asset in body["assets"]:  # type: ignore[union-attr]
        if asset["name"] == "MANIFEST.json":  # type: ignore[index]
            asset["digest"] = "sha256:" + "0" * 64  # type: ignore[index]
    _install_gh_mock(monkeypatch, body)
    _install_download_mock(monkeypatch, tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 1
    assert "digest" in stderr.lower() or "sha256" in stderr.lower()


def test_reconcile_asset_digest_null_is_warning_not_failure(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _build_published_release(tmp_path, minisign_keypair)
    body = _make_release_payload(tmp_path, manifest)
    for asset in body["assets"]:  # type: ignore[union-attr]
        if asset["name"] == "MANIFEST.json":  # type: ignore[index]
            asset["digest"] = None  # type: ignore[index]
    _install_gh_mock(monkeypatch, body)
    _install_download_mock(monkeypatch, tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    monkeypatch.setenv("DEVKIT_DATA_PUBKEY", minisign_keypair["public"])
    code, stdout, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 0, stderr
    assert "warning" in stderr.lower() and "MANIFEST.json" in stderr
    assert "status=ok" in stdout


def test_reconcile_invalid_manifest_is_violated_not_undetermined(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fix-round-1 F7: an invalid published manifest is VIOLATED=1.

    Pre-fix, a non-UTF-8 or malformed ``MANIFEST.json`` leaked a raw
    traceback out of reconcile's ``_load_manifest`` call. The reconcile
    layer now folds that into ``reasons`` so the status is ``violated``
    and the exit is 1 (the invariant does not hold), not ``undetermined``
    + exit 2 (which is "couldn't determine, API down").
    """
    release_body: dict[str, object] = {
        "name": "data-2026.12.0",
        "tag_name": "data-2026.12.0",
        "draft": False,
        "assets": [
            {
                "name": "MANIFEST.json",
                "state": "uploaded",
                "digest": None,
            },
            {
                "name": "MANIFEST.json.minisig",
                "state": "uploaded",
                "digest": None,
            },
        ],
    }
    _install_gh_mock(monkeypatch, release_body)

    def fake_download(
        url: str,
        target: Path,
        *,
        chunk: int = 0,
        max_bytes: int | None = None,
    ) -> None:
        if url.endswith("MANIFEST.json"):
            target.write_bytes(b"\xff\xfe not utf-8")
            return
        raise dr.DataReleaseError(f"Download failed for {url}: HTTP 404")

    monkeypatch.setattr(dr.github, "_download", fake_download)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, stdout, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 1, stderr
    assert "status=violated" in stdout
    assert "UTF-8" in stderr or "invalid" in stderr.lower()


def test_reconcile_writes_report(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_gh_mock(monkeypatch, None, http_status=404)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    report = tmp_path / "report.md"
    code, _, _ = _invoke(
        [
            "reconcile",
            "--repo",
            "vig-os/sample",
            "--report",
            str(report),
        ]
    )
    assert code == 1
    body = report.read_text("utf-8")
    assert "data-2026.12.0" in body
    assert "not found" in body.lower() or "not published" in body.lower()


# ── preflight ───────────────────────────────────────────────────────────────


def _init_git_repo(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)


def test_preflight_reports_checks(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init_git_repo(tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    # Commit the pubkey so it's "tracked".
    pubkey_dest = tmp_path / "docs" / "security" / "data-signing-key.pub"
    pubkey_dest.parent.mkdir(parents=True, exist_ok=True)
    pubkey_dest.write_bytes(Path(minisign_keypair["public"]).read_bytes())
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "seed"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    monkeypatch.setenv("DATA_SIGNING_KEY", "/nonexistent/but/env/is/set")
    code, stdout, stderr = _invoke(["preflight"])
    assert code == 0, stderr
    pairs = dict(
        line.split("=", 1) for line in stdout.strip().splitlines() if "=" in line
    )
    assert pairs["version_source"] == "ok"
    assert pairs["version"] == "2026.12.0"
    assert pairs["pubkey"] == "ok"
    assert pairs["pubkey_tracked"] == "ok"
    assert pairs["signing_key_env"] == "DATA_SIGNING_KEY"
    assert pairs["signing_key_password_env"] == "DATA_SIGNING_KEY_PASSWORD"
    assert pairs["signing_key_present"] == "yes"


def test_preflight_fails_when_pubkey_untracked(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init_git_repo(tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    # Pubkey on disk but not committed.
    pubkey_dest = tmp_path / "docs" / "security" / "data-signing-key.pub"
    pubkey_dest.parent.mkdir(parents=True, exist_ok=True)
    pubkey_dest.write_bytes(Path(minisign_keypair["public"]).read_bytes())
    subprocess.run(["git", "add", "data/"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "seed"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["preflight"])
    assert code == 1
    assert "tracked" in stderr.lower() or "committed" in stderr.lower()


def test_preflight_fails_when_version_source_invalid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_version_file(tmp_path, "not-calver")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, _, stderr = _invoke(["preflight"])
    assert code == 1
    assert "calver" in stderr.lower() or "version" in stderr.lower()


def test_preflight_checks_workflow_state(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init_git_repo(tmp_path)
    _write_version_file(tmp_path, "2026.12.0")
    pubkey_dest = tmp_path / "docs" / "security" / "data-signing-key.pub"
    pubkey_dest.parent.mkdir(parents=True, exist_ok=True)
    pubkey_dest.write_bytes(Path(minisign_keypair["public"]).read_bytes())
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "seed"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")

    def fake_gh(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        # Workflow API returns a state field; CLI calls ``gh api -i`` so
        # the status line is prepended in stdout.
        body = json.dumps({"state": "active"})
        return subprocess.CompletedProcess(
            args=argv,
            returncode=0,
            stdout=f"HTTP/2.0 200 OK\n\n{body}",
            stderr="",
        )

    monkeypatch.setattr(dr.github, "_run_gh_api", fake_gh)
    code, stdout, _ = _invoke(["preflight", "--repo", "vig-os/sample"])
    assert code == 0
    pairs = dict(
        line.split("=", 1) for line in stdout.strip().splitlines() if "=" in line
    )
    assert pairs["workflow"] == "active"
