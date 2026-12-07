"""GitHub helpers: release-asset URL, download, and ``gh api``.

The consumer path for ``data-release verify <tag>`` (ADR §6) pulls
``MANIFEST.json``, ``.minisig`` and every archive, verifies the
signature over the manifest FIRST, then downloads the archives named in
the (now signed-over) manifest. An ``Authorization`` header is added
when ``GH_TOKEN`` or ``GITHUB_TOKEN`` is in the environment so private
repos work; unauthenticated otherwise (ADR §6).

``gh api`` is called with ``-i`` so the 404 vs. non-200 split is read
from the response status line rather than a substring match on stderr
(fix-round-1 C6).

Refs: #1754
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import TYPE_CHECKING

from .errors import ConfigError, DataReleaseError, TransientDownloadError
from .verify import VerifyResult, load_manifest, verify_release

if TYPE_CHECKING:
    from pathlib import Path


# Archive basename allowlist (matches verify._ARCHIVE_BASENAME_RE): refuse
# any manifest-named asset whose filename would escape the workdir.
_ARCHIVE_BASENAME_RE = re.compile(r"\A[A-Za-z0-9._-]+\Z")
# Hard ceiling on a single downloaded file.  Public releases can post a
# 2 GiB asset at most; this is the asset size ceiling + a healthy margin.
# Serves as a fail-safe so an invalid ``Content-Length`` cannot drive the
# reader to OOM.
_DOWNLOAD_HARD_CEILING = 4 * 1024**3  # 4 GiB
# urlopen timeout in seconds (fix-round-1 F8). Cuts off a hung peer.
_DOWNLOAD_TIMEOUT = 60.0
# Small-file caps for the MANIFEST / .minisig downloads (fix-round-2 S10).
# MANIFEST.json is a JSON file; a healthy many-small-files regime produces a
# manifest on the order of tens of MiB. 64 MiB covers that with a wide margin
# while keeping a tampered endpoint from streaming GiB of filler.
_MANIFEST_MAX_BYTES = 64 * 1024 * 1024
# A minisign signature over a sha256 is ~128 bytes; the trusted comment adds a
# few hundred more. 4 KiB is wildly more than needed and still a hard cap.
_MINISIG_MAX_BYTES = 4 * 1024


class _GhNotFoundError(Exception):
    """``gh api`` returned a 404."""


class _GhApiError(Exception):
    """``gh api`` returned something that is not 200 or 404."""


def _browser_asset_url(repo: str, tag: str, name: str) -> str:
    """The public ``/releases/download/{tag}/{name}`` URL.

    Works for a PUBLIC repo unauthenticated. Returns HTTP 404 on a PRIVATE
    repo even with a valid ``Authorization: token …`` header: that path
    only authenticates a public release's redirect. Private callers must
    go through :func:`_resolve_asset_url` instead, which routes them to
    the REST asset endpoint.
    """
    return f"https://github.com/{repo}/releases/download/{tag}/{name}"


def _api_asset_url(repo: str, asset_id: int) -> str:
    """The REST ``/repos/{repo}/releases/assets/{id}`` endpoint.

    Works for PUBLIC and PRIVATE repos when requested with
    ``Accept: application/octet-stream`` and a token; the endpoint
    returns an HTTP 302 to a short-lived signed storage URL on a
    different host. :class:`_AuthStrippingRedirectHandler` strips the
    ``Authorization`` header on that cross-host hop so the token never
    reaches the storage host.
    """
    return f"https://api.github.com/repos/{repo}/releases/assets/{asset_id}"


def _asset_id_for_name(release: dict[str, object], name: str) -> int | None:
    """Return the id of the asset called ``name`` in ``release``, or ``None``.

    Walks ``release["assets"]`` once and matches by ``name`` + an integer
    ``id``. The release-JSON shape is pinned by the REST contract
    (https://docs.github.com/en/rest/releases/assets#get-a-release-asset):
    each asset carries ``id`` (int), ``name`` (str), ``url`` (the REST
    asset URL) and ``browser_download_url`` (the public URL).
    """
    assets = release.get("assets")
    if not isinstance(assets, list):
        return None
    for asset in assets:
        if (
            isinstance(asset, dict)
            and asset.get("name") == name
            and isinstance(asset.get("id"), int)
        ):
            return asset["id"]
    return None


def _resolve_asset_url(
    repo: str,
    tag: str,
    name: str,
    *,
    release: dict[str, object] | None = None,
) -> str:
    """Return the download URL for the ``name`` asset on ``repo`` at ``tag``.

    Without a token in the environment, returns the public browser URL —
    public releases keep working unauthenticated and the REST asset
    endpoint also requires a token, so we never route public callers
    through it.

    With a token in the environment, returns the REST asset URL
    ``https://api.github.com/repos/{repo}/releases/assets/{id}``. The id
    is looked up in ``release``; when the caller does not yet have one
    (standalone ``verify <tag>``), we fetch it via ``gh api`` once per
    call. Reconcile already fetched the release for its own asset checks
    and passes it through so we do not double-hit the API.

    The ``/releases/download/{tag}/{name}`` URL that was used before this
    fix returned HTTP 404 on PRIVATE repos even with a valid admin token
    — the ``landed`` job and the weekly reconcile always failed on
    private repos. The REST asset endpoint is the only private-asset
    path the GitHub REST contract blesses.

    Raises :class:`DataReleaseError` when the release cannot be reached
    or does not carry ``name`` — the caller sees a message naming the
    missing asset (reconcile: ``violated`` + exit 1; verify: exit 1),
    not a bare HTTP 404 from the storage host.
    """
    if not _auth_token():
        return _browser_asset_url(repo, tag, name)
    if release is None:
        try:
            fetched = _gh_api_json(f"repos/{repo}/releases/tags/{tag}")
        except _GhNotFoundError as error:
            raise DataReleaseError(
                f"Release {tag!r} not found on {repo} (HTTP 404)"
            ) from error
        except _GhApiError as error:
            raise DataReleaseError(
                f"Could not look up {repo} release {tag}: {error}"
            ) from error
        if not isinstance(fetched, dict):
            raise DataReleaseError(
                f"gh api returned non-object for releases/tags/{tag}: "
                f"{type(fetched).__name__}"
            )
        release = fetched
    asset_id = _asset_id_for_name(release, name)
    if asset_id is None:
        raise DataReleaseError(f"Release {tag!r} on {repo} has no asset named {name!r}")
    return _api_asset_url(repo, asset_id)


def _auth_token() -> str | None:
    """Return a GitHub token from the environment, or ``None``.

    Prefers ``GH_TOKEN`` (the ``gh`` CLI's canonical variable) over
    ``GITHUB_TOKEN`` (set in-workflow by ``actions/checkout`` and the
    runner). Public releases work unauthenticated, so ``None`` is fine.
    """
    return os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")


class _AuthStrippingRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Strip ``Authorization`` on a cross-host redirect (fix-round-2 B1).

    GitHub's private-asset endpoint redirects from ``api.github.com`` to a
    short-lived signed storage URL on a different host; urllib's default
    behaviour forwards every request header, leaking the token to the
    storage host. This handler removes ``Authorization`` whenever the
    next hop's host differs from the previous one, and leaves it in
    place for same-host redirects (api.github.com -> api.github.com).
    """

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> urllib.request.Request | None:
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is None:
            return None
        if _same_host(req.full_url, newurl):
            return new_req
        # Rebuild with the Authorization header stripped. urllib's Request
        # has both unredirected_hdrs and headers dicts; we remove the
        # header from both so the next urlopen call does not re-add it.
        new_req.remove_header("Authorization")
        with contextlib.suppress(AttributeError):  # pragma: no cover -- defensive
            new_req.unredirected_hdrs.pop("Authorization", None)
        return new_req


def _same_host(url_a: str, url_b: str) -> bool:
    """True when ``url_a`` and ``url_b`` share scheme+host+port.

    Compared case-insensitively on the host; a ``None`` port equals the
    scheme's default (443 for https, 80 for http) so ``https://host`` and
    ``https://host:443`` are the same.
    """
    pa = urllib.parse.urlsplit(url_a)
    pb = urllib.parse.urlsplit(url_b)
    if pa.scheme != pb.scheme:
        return False
    if (pa.hostname or "").lower() != (pb.hostname or "").lower():
        return False
    default_port = {"https": 443, "http": 80}.get(pa.scheme, 0)
    return (pa.port or default_port) == (pb.port or default_port)


# Hosts for which ``http://`` is allowed as a defense-in-depth exemption.
# Only the loopback literals: a remote attacker cannot inject a URL that
# points at the operator's own loopback interface and the local tests of
# the redirect-handler need plain HTTP to run under ``socketserver``.
_LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def gh_download(
    url: str,
    target: Path,
    *,
    chunk: int = 1024 * 1024,
    max_bytes: int | None = None,
) -> None:
    """Fetch ``url`` to ``target`` streaming in 1 MiB chunks.

    When ``GH_TOKEN`` / ``GITHUB_TOKEN`` is set the request carries an
    ``Authorization: token <t>`` header plus ``Accept:
    application/octet-stream`` (the GitHub REST contract for private
    release-asset downloads). Redirects to a different host strip the
    Authorization header so the token never reaches the storage CDN —
    the fix-round-2 B1 gate.

    Everything else (timeout, size cap, broad HTTP/URL error catch) is
    the fix-round-1 F8 hardening.
    """
    # Defense-in-depth: refuse an injected non-https URL. The loopback
    # literals are exempted so the auth-stripping tests can exercise the
    # redirect handler end-to-end against a local HTTP server.
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme == "https"
        or parsed.scheme == "http"
        and (parsed.hostname or "").lower() in _LOCAL_HOSTS
    ):
        pass
    else:
        raise ConfigError(f"Refusing to fetch non-https URL: {url!r}")
    request = urllib.request.Request(url)  # noqa: S310 - https pinned above
    token = _auth_token()
    if token:
        request.add_header("Authorization", f"token {token}")
        request.add_header("Accept", "application/octet-stream")
    # Build an opener with the auth-stripping redirect handler so a 302
    # to a different host does NOT forward the token (B1).
    opener = urllib.request.build_opener(_AuthStrippingRedirectHandler())
    ceiling = max_bytes if max_bytes is not None else _DOWNLOAD_HARD_CEILING
    try:
        with (
            opener.open(  # noqa: S310 - https pinned above # nosec B310
                request, timeout=_DOWNLOAD_TIMEOUT
            ) as response,
            target.open("wb") as fh,
        ):
            headers = getattr(response, "headers", None)
            length_header = (
                headers.get("Content-Length") if headers is not None else None
            )
            if length_header is not None:
                try:
                    declared = int(length_header)
                except ValueError:
                    declared = None
                if declared is not None and declared > ceiling:
                    raise DataReleaseError(
                        f"Download {url} declares Content-Length {declared} "
                        f"> ceiling {ceiling}"
                    )
            total = 0
            while True:
                buf = response.read(chunk)
                if not buf:
                    break
                total += len(buf)
                if total > ceiling:
                    raise DataReleaseError(
                        f"Download {url} exceeded size ceiling {ceiling} bytes"
                    )
                fh.write(buf)
    except urllib.error.HTTPError as error:
        # HTTP 5xx is "API transiently down": raise the transient subclass
        # so reconcile can distinguish it from a 4xx (fix-round-2 S5).
        klass = TransientDownloadError if 500 <= error.code < 600 else DataReleaseError
        raise klass(
            f"Download failed for {url}: HTTP {error.code} {error.reason}"
        ) from error
    except urllib.error.URLError as error:
        raise TransientDownloadError(
            f"Download failed for {url}: {error.reason}"
        ) from error
    except (http.client.HTTPException, TimeoutError, OSError) as error:
        raise TransientDownloadError(f"Download failed for {url}: {error}") from error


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


_HTTP_STATUS_RE = re.compile(r"\AHTTP/[0-9.]+\s+(\d{3})\b")


def _http_status_from_i_stdout(stdout: str) -> int | None:
    """Parse the HTTP status from ``gh api -i`` output.

    ``-i`` prepends the status line and headers before the body. We read
    the first line and return the 3-digit status code, or ``None`` if the
    output is malformed.
    """
    first = stdout.lstrip().splitlines()[0] if stdout.strip() else ""
    match = _HTTP_STATUS_RE.match(first)
    return int(match.group(1)) if match else None


def _split_i_body(stdout: str) -> str:
    """Return the JSON body from ``gh api -i`` output (strips the headers).

    ``gh api -i`` separates headers and body with a blank line.
    """
    try:
        _headers, body = stdout.split("\n\n", 1)
    except ValueError:
        return stdout
    return body


def _gh_api_json(path: str) -> object:
    """``gh api -i <path>``: returns parsed JSON, raises on 404/non-200.

    The 404 vs. non-200 distinction drives the reconcile exit-code
    contract: 404 is "not published" (exit 1), everything else is
    "couldn't determine" (exit 2). We read the HTTP status from
    ``gh``'s own ``-i`` headers rather than matching a substring in
    stderr, so an uninformative error message cannot misclassify
    (fix-round-1 C6).
    """
    result = _run_gh_api(["gh", "api", "-i", path])
    status = _http_status_from_i_stdout(result.stdout)
    if status == 404:
        raise _GhNotFoundError(f"gh api {path}: 404 Not Found")
    if status is not None and 200 <= status < 300 and result.returncode == 0:
        body = _split_i_body(result.stdout)
        try:
            return json.loads(body)
        except json.JSONDecodeError as error:
            raise _GhApiError(f"gh api {path}: bad JSON ({error.msg})") from error
    stderr = (result.stderr or "").strip()
    raise _GhApiError(
        f"gh api {path} returned HTTP {status}: "
        f"{stderr or f'exited {result.returncode}'}"
    )


def _validate_archive_basename(name: str) -> None:
    """Refuse an archive name that is not a plain, well-formed basename.

    The consumer path for ``verify <tag>`` downloads files whose names
    come from the UNSIGNED manifest (we haven't verified the signature
    yet at this point in the pipeline). A path-traversal basename would
    let the manifest escape the workdir on a consumer host, so we gate
    the shape before writing anything (fix-round-1 C3 / F2).
    """
    if not isinstance(name, str) or not _ARCHIVE_BASENAME_RE.match(name):
        raise DataReleaseError(
            f"Manifest archive name {name!r} is not a plain basename "
            "(allowed: letters, digits, '.', '_', '-'); refusing to download"
        )


def _download_archives(
    repo: str,
    tag: str,
    manifest: dict[str, object],
    workdir: Path,
    *,
    release: dict[str, object] | None = None,
) -> None:
    """Fetch each archive declared in ``manifest`` into ``workdir``.

    Each archive name is checked against the basename allowlist and its
    declared size is used as the per-download size cap, so a tampered
    manifest cannot drive the reader to consume more than it signed for.
    When a token is set the URL is resolved via the REST asset endpoint
    using ``release`` (passed from reconcile to avoid a second fetch);
    when no release is passed, :func:`_resolve_asset_url` fetches one.
    """
    archives = manifest.get("archives", [])
    if not isinstance(archives, list):
        raise DataReleaseError("Manifest 'archives' is not a list")
    for entry in archives:
        if not isinstance(entry, dict):
            raise DataReleaseError(f"Bad archive entry: {entry!r}")
        name = entry.get("name")
        _validate_archive_basename(name if isinstance(name, str) else "")
        size = entry.get("size")
        max_bytes = size if isinstance(size, int) and size > 0 else None
        # Call through ``_download`` (the module-level alias of
        # :func:`gh_download`) so a ``monkeypatch.setattr(..., "_download")``
        # in tests still intercepts the archive fetch.
        _download(
            _resolve_asset_url(repo, tag, name, release=release),
            workdir / name,
            max_bytes=max_bytes,
        )


def verify_tag_via_download(
    tag: str,
    *,
    repo: str,
    pubkey: str | Path,
    workdir: Path,
    release: dict[str, object] | None = None,
) -> VerifyResult:
    """Download ``MANIFEST.json``, ``.minisig`` and archives, then verify.

    Order: fetch ``MANIFEST.json`` + ``.minisig``, verify the signature
    before any manifest-driven write, then fetch each archive from the
    now-signed-over manifest. Fix-round-1 F2/C3: pre-fix, archives were
    downloaded under their UNSIGNED manifest-supplied names first and a
    path-traversal basename could escape the workdir.

    When a token is set, URLs for all three asset groups (manifest,
    signature, archives) are resolved via the REST asset endpoint so
    PRIVATE repos work (fix-round-3 B1 follow-up). Reconcile passes its
    already-fetched ``release`` through so we do not re-hit ``gh api``;
    the standalone ``verify <tag>`` path leaves it ``None`` and the
    resolver fetches it once.
    """
    import pathlib

    from .minisign import _verify_signature

    # Fetch the release JSON once up front when a token is set and the
    # caller has not passed one through. Reconcile DOES pass it, so this
    # fetch only happens for the standalone ``verify <tag>`` path.
    if release is None and _auth_token():
        try:
            fetched = _gh_api_json(f"repos/{repo}/releases/tags/{tag}")
        except _GhNotFoundError as error:
            raise DataReleaseError(
                f"Release {tag!r} not found on {repo} (HTTP 404)"
            ) from error
        except _GhApiError as error:
            raise DataReleaseError(
                f"Could not look up {repo} release {tag}: {error}"
            ) from error
        if not isinstance(fetched, dict):
            raise DataReleaseError(
                f"gh api returned non-object for releases/tags/{tag}: "
                f"{type(fetched).__name__}"
            )
        release = fetched

    manifest_url = _resolve_asset_url(repo, tag, "MANIFEST.json", release=release)
    sig_url = _resolve_asset_url(repo, tag, "MANIFEST.json.minisig", release=release)
    manifest_path = workdir / "MANIFEST.json"
    sig_path = workdir / "MANIFEST.json.minisig"
    # Small-file caps (fix-round-2 S10): MANIFEST.json is JSON (a few MiB
    # at most in the many-small regime); ``.minisig`` is a few hundred bytes.
    # Without the caps, a tampered endpoint could stream GiB of filler into
    # a consumer's verify. The archive loop below uses the declared size.
    # Call via the ``_download`` module alias so tests that patch the
    # underscored attribute still hit this code path.
    _download(manifest_url, manifest_path, max_bytes=_MANIFEST_MAX_BYTES)
    _download(sig_url, sig_path, max_bytes=_MINISIG_MAX_BYTES)
    # Verify the signature BEFORE acting on manifest contents (fix-round-1 F2):
    # a tampered manifest otherwise names the archives to download, including
    # names that traverse out of the workdir.
    pubkey_path = (
        pubkey if isinstance(pubkey, pathlib.Path) else pathlib.Path(str(pubkey))
    )
    _verify_signature(manifest_path, sig_path, pubkey_path)
    manifest, _ = load_manifest(manifest_path)
    _download_archives(repo, tag, manifest, workdir, release=release)
    return verify_release(
        manifest_path=manifest_path,
        sig_path=sig_path,
        archive_dir=workdir,
        pubkey=pubkey,
        expected_tag=tag,
        expected_repo=repo,
    )


# Legacy underscored alias retained; prefer ``gh_download``. fix-round-2 S7.
_download = gh_download
