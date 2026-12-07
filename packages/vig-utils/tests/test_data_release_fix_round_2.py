"""Fix-round-2 tests for the data-release CLI.

Covers the second review's merge blockers and should-fix items that live
on the Python side (the workflow-shape ones live in ``tests/``):

- **B3-adjacent** — ``_check_tag_identity`` must compare ``tag == prefix +
  version`` exactly; a dash in the prefix made ``rsplit('-', 1)`` accept
  ``data-evil-2026.12.0`` as ``data-`` + ``2026.12.0``.
- **S1 NFC gate** — packaging must refuse a non-NFC filename up front,
  matching the gate ``verify`` already enforces on the manifest; else a
  signed bundle fails only at the consumer's verify step.
- **S3 ``verify --repo`` honours a local target** — a bundle whose signed
  ``repo`` differs from the caller's must fail with the same identity gate
  that ``verify <tag>`` enforces.
- **S4 ``--commit`` accepts 64-hex** — SHA-256 object format is valid.
- **S5 reconcile exit codes** — a non-object release body returns
  ``undetermined`` (exit 2); a MANIFEST download that surfaces HTTP 5xx is
  undetermined too (API transiently down, not an invariant violation).
- **S6 malformed tombstone** — ``version next`` exits 2, not 1.
- **S7 cross-module privates** — ``verify_signature`` and ``gh_download``
  are exported as package-public names.
- **S10 small-file caps** — ``verify_tag_via_download`` caps MANIFEST.json
  at 64 MiB and ``MANIFEST.json.minisig`` at 4 KiB so a tampered endpoint
  cannot stream GiB into the consumer.

Refs: #1754
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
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
    key_dir = tmp_path_factory.mktemp("minisign-fix-round-2")
    secret = key_dir / "minisign.key"
    public = key_dir / "minisign.pub"
    subprocess.run(
        [require_minisign, "-G", "-f", "-W", "-s", str(secret), "-p", str(public)],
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


def _seed_payload(outdir: Path, files: dict[str, bytes]) -> Path:
    payload = outdir / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        target = payload / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return payload


def _write_version_file(tmp_path: Path, version: str) -> None:
    path = tmp_path / "data" / "catalog.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"data_version": version}, indent=2) + "\n")


# ── S2 Tag identity: exact ``prefix + version`` only ────────────────────────


def test_package_refuses_tag_body_after_last_dash(tmp_path: Path) -> None:
    """``data-evil-2026.12.0`` must not satisfy ``prefix='data-'`` + version.

    Pre-fix, ``_check_tag_identity`` compared ``tag.rsplit('-', 1)[-1]`` to
    the version, which accepted any tag ending in ``-<version>`` regardless
    of what preceded it. Callers rely on the body equality to refuse a
    masked-prefix tag.
    """
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    with pytest.raises(dr.ConfigError, match="prefix|body|identity|does not"):
        dr.build_package(
            tmp_path,
            version="2026.12.0",
            tag="data-evil-2026.12.0",
            repo="o/r",
            tag_prefix="data-",
        )


def test_package_accepts_prefix_plus_version(tmp_path: Path) -> None:
    """The canonical ``prefix + version`` must still pass the gate."""
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    manifest = dr.build_package(
        tmp_path,
        version="2026.12.0",
        tag="data-2026.12.0",
        repo="o/r",
        tag_prefix="data-",
    )
    assert manifest["tag"] == "data-2026.12.0"


# ── S1 NFC filename rejection at package time ──────────────────────────────


def test_package_refuses_non_nfc_payload_filename(tmp_path: Path) -> None:
    """A non-NFC name in ``payload/`` must fail package, not sign+then-verify.

    ``verify`` already refuses a non-NFC key in the manifest. Without the
    symmetric gate on the package side, a payload file whose on-disk name
    is in NFD would be hashed, signed, uploaded, and only then fail the
    consumer's ``verify``.
    """
    # 'café' in NFD (U+0065 LATIN SMALL LETTER E, U+0301 COMBINING ACUTE).
    nfd_name = "café.txt"
    _seed_payload(tmp_path, {nfd_name: b"content\n"})
    with pytest.raises(dr.DataReleaseError, match="(NFC|normal)"):
        dr.build_package(
            tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="o/r"
        )


# ── S3 verify --repo for a local target ─────────────────────────────────────


def test_verify_local_target_refuses_wrong_repo(
    tmp_path: Path, minisign_keypair: dict[str, str]
) -> None:
    """``verify <dir> --repo evil/other`` must enforce the signed repo."""
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    dr.build_package(
        tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="vig-os/sample"
    )
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )
    code, _, stderr = _invoke(
        [
            "verify",
            str(tmp_path),
            "--pubkey",
            minisign_keypair["public"],
            "--repo",
            "evil-org/stolen",
        ]
    )
    assert code == 1
    assert "repo" in stderr.lower() or "vig-os/sample" in stderr


# ── S4 --commit 64-hex ─────────────────────────────────────────────────────


def test_package_accepts_64_hex_commit(tmp_path: Path) -> None:
    """SHA-256 object format (64-hex) is valid for ``--commit``."""
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    sha256_hex = "f" * 64
    manifest = dr.build_package(
        tmp_path,
        version="2026.12.0",
        tag="data-2026.12.0",
        repo="o/r",
        commit=sha256_hex,
    )
    assert manifest["commit"] == sha256_hex


def test_package_refuses_bogus_commit_length(tmp_path: Path) -> None:
    """A non-40 and non-64 hex string is still refused."""
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    with pytest.raises(dr.ConfigError, match="commit|sha"):
        dr.build_package(
            tmp_path,
            version="2026.12.0",
            tag="data-2026.12.0",
            repo="o/r",
            commit="abcd",
        )


# ── S5 reconcile exit codes ─────────────────────────────────────────────────


def test_reconcile_non_object_release_body_is_undetermined(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 200 with a non-object body (e.g. an array) is undetermined (exit 2).

    Pre-fix, the shape check raised ``DataReleaseError`` → exit 1 → called
    ``violated``. That's wrong: the GitHub API is misbehaving, nothing is
    known about the release, so the signal is "couldn't determine".
    """

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=argv,
            returncode=0,
            stdout="HTTP/2.0 200 OK\n\n[]",
            stderr="",
        )

    monkeypatch.setattr(dr.github, "_run_gh_api", fake_run)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    code, stdout, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 2, (code, stderr)


def test_reconcile_manifest_download_5xx_is_undetermined(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A MANIFEST download that fails 5xx is undetermined, not violated."""
    # Build a signed release so the release-tags API resolves.
    _seed_payload(tmp_path, {"a.txt": b"a\n"})
    manifest = dr.build_package(
        tmp_path, version="2026.12.0", tag="data-2026.12.0", repo="vig-os/sample"
    )
    dr.sign_manifest(
        tmp_path,
        secret_key=minisign_keypair["secret"],
        pubkey=minisign_keypair["public"],
    )

    body = {
        "name": "data-2026.12.0",
        "tag_name": "data-2026.12.0",
        "draft": False,
        "assets": [
            {
                "name": "MANIFEST.json",
                "state": "uploaded",
                "digest": f"sha256:{dr._sha256_file(tmp_path / 'MANIFEST.json')[0]}",
            },
            {
                "name": "MANIFEST.json.minisig",
                "state": "uploaded",
                "digest": None,
            },
        ],
    }
    for arch in manifest["archives"]:
        body["assets"].append(
            {
                "name": arch["name"],
                "state": "uploaded",
                "digest": f"sha256:{arch['sha256']}",
            }
        )

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=argv,
            returncode=0,
            stdout=f"HTTP/2.0 200 OK\n\n{json.dumps(body)}",
            stderr="",
        )

    def fake_download(
        url: str, target: Path, *, chunk: int = 0, max_bytes: int | None = None
    ) -> None:
        # The real ``_download`` raises TransientDownloadError on HTTP 5xx
        # and network errors (fix-round-2 S5); reconcile treats that as
        # undetermined so the invariant is reported as unknown, not broken.
        from vig_utils.data_release.errors import TransientDownloadError

        raise TransientDownloadError(f"Download failed for {url}: HTTP 502 Bad Gateway")

    monkeypatch.setattr(dr.github, "_run_gh_api", fake_run)
    monkeypatch.setattr(dr.github, "_download", fake_download)
    _write_version_file(tmp_path, "2026.12.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    monkeypatch.setenv("DEVKIT_DATA_PUBKEY", minisign_keypair["public"])
    code, stdout, stderr = _invoke(["reconcile", "--repo", "vig-os/sample"])
    assert code == 2, (code, stderr)
    assert "status=undetermined" in stdout


# ── S6 malformed tombstone exits 2 ─────────────────────────────────────────


def test_version_next_with_bad_tombstone_exits_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A malformed tombstone line is a config error (exit 2), not a crash (exit 1).

    The operator hand-edits the tombstone list; a bad line is a config
    error, not an invariant failure.
    """
    _write_version_file(tmp_path, "2026.12.0")
    tombstones = tmp_path / "tombstones.txt"
    # A line that would otherwise be accepted as a data tag if its calver
    # were valid; ``01.0`` is zero-padded and should be refused.
    tombstones.write_text("data-2026.01.0\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEVKIT_DATA_VERSION_SOURCE", "data/catalog.json#/data_version")
    # Feed no tags on stdin.
    old_stdin = os.sys.stdin
    os.sys.stdin = io.StringIO("")
    try:
        code, _, stderr = _invoke(
            [
                "version",
                "next",
                "--date",
                "20270115",
                "--tombstoned",
                str(tombstones),
            ]
        )
    finally:
        os.sys.stdin = old_stdin
    assert code == 2, (code, stderr)


# ── S7 package-public names ────────────────────────────────────────────────


def test_public_names_for_cross_module_helpers() -> None:
    """``verify_signature`` and ``gh_download`` are package-public exports.

    The cross-module private imports (``from .minisign import
    _verify_signature``; ``from . import github as _github``'s
    ``_github._download``) were the C7 leftover: package internals reaching
    into each other by underscored name. A single public entry point per
    helper keeps ``reconcile`` / ``github`` out of each other's privates.
    """
    assert hasattr(dr, "verify_signature")
    assert hasattr(dr, "gh_download")


# ── S10 small-file caps on MANIFEST.json / .minisig downloads ──────────────


def test_verify_tag_download_caps_manifest_and_sig_sizes(
    tmp_path: Path,
    minisign_keypair: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The MANIFEST + .minisig downloads must pass tight max_bytes caps.

    Without the caps, a tampered endpoint could stream GiB of filler into
    a consumer's ``verify <tag>`` call. MANIFEST.json is JSON (a few MiB
    at most in the many-small regime); ``.minisig`` is a few hundred bytes.
    Cap them at 64 MiB and 4 KiB.
    """
    # Build a real signed bundle so the tag path has something plausible to
    # fetch when we intercept the download.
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
    source_files = {
        "MANIFEST.json": (source / "MANIFEST.json").read_bytes(),
        "MANIFEST.json.minisig": (source / "MANIFEST.json.minisig").read_bytes(),
        "sample-data-2026.12.0.tar.zst": (
            source / "sample-data-2026.12.0.tar.zst"
        ).read_bytes(),
    }

    calls: list[tuple[str, int | None]] = []

    def recording_download(
        url: str, target: Path, *, chunk: int = 0, max_bytes: int | None = None
    ) -> None:
        name = url.rsplit("/", 1)[-1]
        calls.append((name, max_bytes))
        if name not in source_files:
            raise dr.DataReleaseError(f"Download failed for {url}: HTTP 404")
        target.write_bytes(source_files[name])

    monkeypatch.setattr(dr.github, "_download", recording_download)
    code, _, stderr = _invoke(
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
    # Manifest cap: ≤ 64 MiB. Minisig cap: ≤ 4 KiB. Archives: either
    # None (use the global ceiling) or the declared size, never larger
    # than the global ceiling.
    caps = dict(calls)
    manifest_cap = caps.get("MANIFEST.json")
    sig_cap = caps.get("MANIFEST.json.minisig")
    assert manifest_cap is not None and manifest_cap <= 64 * 1024 * 1024, caps
    assert sig_cap is not None and sig_cap <= 4 * 1024, caps
