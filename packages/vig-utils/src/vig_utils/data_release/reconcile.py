"""Weekly reconcile: check the ADR §4 invariant end-to-end.

Walks from "what the default branch claims the data version is" to "the
release tag is published, complete and verifies" and returns a
:class:`ReconcileResult`. Writes an optional markdown report for the
tracking issue.

Refs: #1754
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import github as _github
from .calver import parse_calver
from .config import resolve_pubkey, resolve_source, resolve_tag_prefix
from .errors import ConfigError, DataReleaseError, TransientDownloadError
from .hashing import _sha256_file
from .json_pointer import read_json_pointer
from .verify import load_manifest


@dataclass(frozen=True)
class ReconcileResult:
    status: str  # ok | violated | undetermined
    tag: str
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def render_reconcile_report(result: ReconcileResult) -> str:
    """Format the ``--report`` body consumed by the tracking issue."""
    lines = [
        f"# Data-release reconcile report for `{result.tag}`",
        "",
        f"**Status:** `{result.status}`",
        "",
    ]
    if result.reasons:
        lines.append("## Reasons")
        lines.extend(f"- {reason}" for reason in result.reasons)
        lines.append("")
    if result.warnings:
        lines.append("## Warnings")
        lines.extend(f"- {warning}" for warning in result.warnings)
        lines.append("")
    return "\n".join(lines)


def _reconcile_assets(
    release: dict[str, object],
    manifest_names: set[str],
    manifest_digests: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Check release assets against the expected manifest.

    Returns ``(reasons, warnings)``: reasons that fail the invariant,
    and warnings (null digest for a declared asset).
    """
    reasons: list[str] = []
    warnings: list[str] = []
    assets = release.get("assets")
    if not isinstance(assets, list):
        reasons.append("Release has no 'assets' list")
        return reasons, warnings
    by_name: dict[str, dict[str, object]] = {}
    for asset in assets:
        if isinstance(asset, dict) and isinstance(asset.get("name"), str):
            by_name[asset["name"]] = asset
    required = manifest_names | {"MANIFEST.json", "MANIFEST.json.minisig"}
    for name in sorted(required):
        if name not in by_name:
            reasons.append(f"Asset missing from release: {name}")
            continue
        asset = by_name[name]
        state = asset.get("state")
        if state != "uploaded":
            reasons.append(f"Asset {name!r} state is {state!r}, expected 'uploaded'")
        digest = asset.get("digest")
        if digest is None:
            warnings.append(
                f"Asset {name!r}: digest is null (GitHub did not fingerprint it)"
            )
        elif name in manifest_digests:
            expected = f"sha256:{manifest_digests[name]}"
            if digest != expected:
                reasons.append(
                    f"Asset {name!r} digest mismatch: release says {digest!r}, "
                    f"manifest says {expected!r}"
                )
    return reasons, warnings


def _fetch_release(repo: str, tag: str) -> dict[str, object]:
    """Pull the release JSON for ``tag`` or raise ConfigError/DataReleaseError.

    A 200 with a non-object body (e.g. an array, as some GitHub endpoints
    emit on misrouted requests) is classified as ``undetermined`` (exit 2),
    not ``violated`` (fix-round-2 S5): the API misbehaved, and nothing is
    known about the invariant yet. The 404 split still raises
    ``_GhNotFoundError`` so the caller can mark that specific state as
    ``violated``.
    """
    try:
        release = _github._gh_api_json(f"repos/{repo}/releases/tags/{tag}")
    except _github._GhNotFoundError:
        raise
    except _github._GhApiError as error:
        # The API itself is down or returned a non-404 error: we cannot
        # determine whether the invariant holds. Maps to exit 2.
        raise ConfigError(
            f"gh api failed while looking up {repo} release {tag}: {error}"
        ) from error
    if not isinstance(release, dict):
        raise ConfigError(
            f"gh api returned non-object for releases/tags/{tag}: "
            f"{type(release).__name__}; cannot determine the invariant"
        )
    return release


def _load_manifest_fingerprints(
    repo: str,
    tag: str,
    workdir: Path,
    *,
    release: dict[str, object] | None = None,
) -> tuple[set[str], dict[str, str], str | None]:
    """Download and parse ``MANIFEST.json`` to collect archive names + digests.

    Returns ``(names, digests, error)``: a download or parse failure
    sets the third slot (string message); on success it is ``None``.
    An invalid published manifest is a VIOLATED state, not API
    weirdness (fix-round-1 F7), so the error is folded into the
    ``reasons`` tuple rather than raising out of reconcile. The
    ``release`` dict is passed through so the URL resolver does not
    re-hit ``gh api`` for the asset-id lookup when a token is set
    (fix-round-3 B1).
    """
    manifest_names: set[str] = set()
    manifest_digests: dict[str, str] = {}
    try:
        manifest_url = _github._resolve_asset_url(
            repo, tag, "MANIFEST.json", release=release
        )
    except DataReleaseError as error:
        return (
            manifest_names,
            manifest_digests,
            f"Could not resolve MANIFEST.json asset URL: {error}",
        )
    try:
        _github._download(manifest_url, workdir / "MANIFEST.json")
    except TransientDownloadError as error:
        # HTTP 5xx / network error: the API is transiently down. Promote
        # to ConfigError so the CLI exits 2 (undetermined) rather than 1
        # (violated) — the invariant is unknown, not broken (fix-round-2 S5).
        raise ConfigError(
            f"Could not download MANIFEST.json for {repo} {tag}: {error}"
        ) from error
    except DataReleaseError as error:
        return (
            manifest_names,
            manifest_digests,
            f"Could not download MANIFEST.json: {error}",
        )
    try:
        manifest, _raw = load_manifest(workdir / "MANIFEST.json")
    except DataReleaseError as error:
        return (
            manifest_names,
            manifest_digests,
            f"Published MANIFEST.json is invalid: {error}",
        )
    archives = manifest.get("archives", [])
    if isinstance(archives, list):
        for entry in archives:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                manifest_names.add(entry["name"])
                if isinstance(entry.get("sha256"), str):
                    manifest_digests[entry["name"]] = entry["sha256"]
    manifest_digests["MANIFEST.json"] = _sha256_file(workdir / "MANIFEST.json")[0]
    return manifest_names, manifest_digests, None


def _reconcile_bundle(
    repo: str,
    tag: str,
    release: dict[str, object],
    pubkey_path: Path,
    workdir: Path,
) -> tuple[list[str], list[str]]:
    """Fetch the manifest, check assets, then verify the whole bundle."""
    reasons: list[str] = []
    warnings: list[str] = []
    if release.get("draft"):
        reasons.append(f"Release {tag!r} is a draft")

    manifest_names, manifest_digests, dl_error = _load_manifest_fingerprints(
        repo, tag, workdir, release=release
    )
    if dl_error is not None:
        reasons.append(dl_error)
    asset_reasons, asset_warnings = _reconcile_assets(
        release, manifest_names, manifest_digests
    )
    reasons.extend(asset_reasons)
    warnings.extend(asset_warnings)

    # If we got this far without a structural problem, verify the
    # whole bundle end-to-end. Pass the pre-fetched release through so
    # the download path does not re-hit ``gh api`` (fix-round-3 B1).
    if not reasons:
        try:
            _github.verify_tag_via_download(
                tag,
                repo=repo,
                pubkey=pubkey_path,
                workdir=workdir,
                release=release,
            )
        except DataReleaseError as error:
            reasons.append(f"verify failed: {error}")
    return reasons, warnings


def reconcile(
    *,
    repo: str,
    source: str | None = None,
    tag_prefix: str | None = None,
    pubkey: str | None = None,
    tag: str | None = None,
) -> ReconcileResult:
    """Check the ADR §4 invariant for a given tag or the default branch.

    With ``tag`` set, that exact tag is checked. The ``landed`` job uses
    this to verify the tag it just pushed without racing the default
    branch update. Without ``tag``, the version source on the default
    branch is read.
    """
    if tag is None:
        path, pointer = resolve_source(source)
        version = read_json_pointer(path, pointer)
        parse_calver(version)
        prefix = resolve_tag_prefix(tag_prefix)
        tag = f"{prefix}{version}"
    try:
        release = _fetch_release(repo, tag)
    except _github._GhNotFoundError:
        reason = f"Release {tag!r} not found on {repo} (HTTP 404)"
        return ReconcileResult(status="violated", tag=tag, reasons=(reason,))

    pubkey_path = Path(pubkey) if pubkey else resolve_pubkey(None)
    workdir = Path(tempfile.mkdtemp(prefix="data-release-reconcile-"))
    try:
        reasons, warnings = _reconcile_bundle(repo, tag, release, pubkey_path, workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    if reasons:
        return ReconcileResult(
            status="violated",
            tag=tag,
            reasons=tuple(reasons),
            warnings=tuple(warnings),
        )
    return ReconcileResult(status="ok", tag=tag, warnings=tuple(warnings))


# Legacy underscored alias retained; prefer ``render_reconcile_report``.
_render_reconcile_report = render_reconcile_report
