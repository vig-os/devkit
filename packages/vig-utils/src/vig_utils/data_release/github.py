"""GitHub helpers: release-asset URL, download, and ``gh api``.

The consumer path for ``data-release verify <tag>`` (ADR §6) pulls
``MANIFEST.json``, ``.minisig`` and every archive over the unauthenticated
``https://github.com/.../releases/download/...`` URL and then hands them
to :func:`vig_utils.data_release.verify.verify_release`.

``gh api`` is called with a 404 vs. non-200 split so reconcile can map
"release not found" to exit 1 and "API error" to exit 2.

Refs: #1754
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

from .errors import ConfigError, DataReleaseError
from .verify import VerifyResult, _load_manifest, verify_release

if TYPE_CHECKING:
    from pathlib import Path


class _GhNotFoundError(Exception):
    """``gh api`` returned a 404."""


class _GhApiError(Exception):
    """``gh api`` returned something that is not 200 or 404."""


def _github_asset_url(repo: str, tag: str, name: str) -> str:
    return f"https://github.com/{repo}/releases/download/{tag}/{name}"


def _download(url: str, target: Path, *, chunk: int = 1024 * 1024) -> None:
    """Fetch ``url`` to ``target`` streaming in 1 MiB chunks (unauthenticated).

    ADR §6: consumers verify a published release over the public
    ``https://github.com/.../releases/download/...`` URL. The scheme is
    pinned by :func:`_github_asset_url`.
    """
    if not url.startswith("https://"):  # defence-in-depth against injected URLs
        raise ConfigError(f"Refusing to fetch non-https URL: {url!r}")
    try:
        with (
            urllib.request.urlopen(url) as response,  # noqa: S310 - https pinned above # nosec B310
            target.open("wb") as fh,
        ):
            while True:
                buf = response.read(chunk)
                if not buf:
                    break
                fh.write(buf)
    except urllib.error.HTTPError as error:
        raise DataReleaseError(
            f"Download failed for {url}: HTTP {error.code} {error.reason}"
        ) from error
    except urllib.error.URLError as error:
        raise DataReleaseError(f"Download failed for {url}: {error.reason}") from error


def _run_gh_api(
    argv: list[str],
    **kwargs: object,
) -> subprocess.CompletedProcess[str]:
    """Run a ``gh api`` command.

    Kept as a module-level function so tests can monkeypatch the exact
    attribute instead of the global :mod:`subprocess` symbol.
    """
    return subprocess.run(  # noqa: S603, S607 -- gh on PATH; argv built from literals
        argv,
        capture_output=True,
        text=True,
        check=False,
    )


def _gh_api_json(path: str) -> object:
    """``gh api <path>``: returns parsed JSON, raises :class:`_GhNotFoundError` on 404.

    Anything else that isn't success raises :class:`_GhApiError`. The
    404 vs. 500 distinction drives the reconcile exit-code contract:
    404 is "not published" (exit 1), 500 is "couldn't determine" (exit 2).
    """
    result = _run_gh_api(["gh", "api", path])
    if result.returncode == 0:
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise _GhApiError(f"gh api {path}: bad JSON ({error.msg})") from error
    stderr = (result.stderr or "").strip()
    if "404" in stderr or "Not Found" in stderr:
        raise _GhNotFoundError(stderr)
    raise _GhApiError(stderr or f"gh api {path} exited {result.returncode}")


def _download_archives(
    repo: str, tag: str, manifest: dict[str, object], workdir: Path
) -> None:
    """Fetch each archive declared in ``manifest`` into ``workdir``."""
    archives = manifest.get("archives", [])
    if not isinstance(archives, list):
        raise DataReleaseError("Manifest 'archives' is not a list")
    for entry in archives:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise DataReleaseError(f"Bad archive entry: {entry!r}")
        _download(
            _github_asset_url(repo, tag, entry["name"]),
            workdir / entry["name"],
        )


def verify_tag_via_download(
    tag: str,
    *,
    repo: str,
    pubkey: str | Path,
    workdir: Path,
) -> VerifyResult:
    """Download ``MANIFEST.json``, ``.minisig`` and archives, then verify."""
    manifest_url = _github_asset_url(repo, tag, "MANIFEST.json")
    sig_url = _github_asset_url(repo, tag, "MANIFEST.json.minisig")
    manifest_path = workdir / "MANIFEST.json"
    sig_path = workdir / "MANIFEST.json.minisig"
    _download(manifest_url, manifest_path)
    _download(sig_url, sig_path)
    manifest, _ = _load_manifest(manifest_path)
    _download_archives(repo, tag, manifest, workdir)
    return verify_release(
        manifest_path=manifest_path,
        sig_path=sig_path,
        archive_dir=workdir,
        pubkey=pubkey,
        expected_tag=tag,
    )
