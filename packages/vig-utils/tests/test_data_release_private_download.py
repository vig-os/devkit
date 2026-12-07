"""B1: private-repo downloads authenticate via the API asset endpoint.

Pre-fix, ``_download`` fetched ``https://github.com/{repo}/releases/download/
{tag}/{name}`` with an ``Authorization: token …`` header. Two problems:

1. For a PRIVATE repo, that URL returns 404 — the ``/releases/download/``
   path only authenticates a public release's redirect; a private repo
   must be fetched through the API asset endpoint
   ``https://api.github.com/repos/{repo}/releases/assets/{id}`` with
   ``Accept: application/octet-stream``.
2. ``urllib`` forwards request headers on redirects, which leaks the
   token to the storage host (typically ``objects.githubusercontent.com``)
   the GitHub asset endpoint redirects to.

The fix: when a token is set, resolve asset ids from the release JSON and
download the API asset URL with ``Accept: application/octet-stream`` and
a custom redirect handler that strips ``Authorization`` on a cross-host
redirect. This file pins the exact behaviour with a local HTTP server.

Refs: #1754
"""

from __future__ import annotations

import http.server
import socketserver
import threading
from typing import TYPE_CHECKING

import pytest
from vig_utils import data_release as dr
from vig_utils.data_release import github as dr_github

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


class _AuthRecorder:
    """Shared state across the server threads for an in-test fetch."""

    def __init__(self) -> None:
        self.api_authorization: str | None = None
        self.api_accept: str | None = None
        self.storage_authorization: str | None = None
        self.payload = b"the-real-bytes\n"


@pytest.fixture
def auth_recorder() -> _AuthRecorder:
    return _AuthRecorder()


class _RedirectingServer:
    """Two HTTP servers: api.github.com (step 1) and the storage host (step 2).

    The API endpoint returns a 302 to the storage endpoint. Both servers
    record the incoming ``Authorization`` header so the test can assert
    the token was NOT forwarded by the redirect handler.
    """

    def __init__(self, recorder: _AuthRecorder) -> None:
        self.recorder = recorder
        self.api_httpd: socketserver.TCPServer | None = None
        self.storage_httpd: socketserver.TCPServer | None = None
        self.api_thread: threading.Thread | None = None
        self.storage_thread: threading.Thread | None = None

    def start(self) -> tuple[str, str]:
        rec = self.recorder

        class StorageHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 -- http.server API
                rec.storage_authorization = self.headers.get("Authorization")
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(rec.payload)))
                self.end_headers()
                self.wfile.write(rec.payload)

            def log_message(self, *_a: object) -> None:  # silence
                return

        self.storage_httpd = socketserver.TCPServer(("127.0.0.1", 0), StorageHandler)
        storage_port = self.storage_httpd.server_address[1]
        self.storage_thread = threading.Thread(
            target=self.storage_httpd.serve_forever, daemon=True
        )
        self.storage_thread.start()

        storage_url = f"http://127.0.0.1:{storage_port}/signed-blob"

        class ApiHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 -- http.server API
                rec.api_authorization = self.headers.get("Authorization")
                rec.api_accept = self.headers.get("Accept")
                # Redirect to a DIFFERENT host (different port counts).
                self.send_response(302)
                self.send_header("Location", storage_url)
                self.end_headers()

            def log_message(self, *_a: object) -> None:  # silence
                return

        self.api_httpd = socketserver.TCPServer(("127.0.0.1", 0), ApiHandler)
        api_port = self.api_httpd.server_address[1]
        self.api_thread = threading.Thread(
            target=self.api_httpd.serve_forever, daemon=True
        )
        self.api_thread.start()

        return (f"http://127.0.0.1:{api_port}/asset", storage_url)

    def stop(self) -> None:
        if self.api_httpd is not None:
            self.api_httpd.shutdown()
            self.api_httpd.server_close()
        if self.storage_httpd is not None:
            self.storage_httpd.shutdown()
            self.storage_httpd.server_close()


@pytest.fixture
def two_host_redirect(
    auth_recorder: _AuthRecorder,
) -> Iterator[tuple[_RedirectingServer, str, str]]:
    server = _RedirectingServer(auth_recorder)
    api_url, storage_url = server.start()
    try:
        yield server, api_url, storage_url
    finally:
        server.stop()


# ── The actual gate ────────────────────────────────────────────────────────


def test_download_strips_authorization_on_cross_host_redirect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    auth_recorder: _AuthRecorder,
    two_host_redirect: tuple[_RedirectingServer, str, str],
) -> None:
    """The token must reach api.github.com and NOT the storage host.

    This is the actual B1 security gate: without a redirect handler that
    strips ``Authorization`` on a cross-host 302, a token leaks to every
    storage host the GitHub asset endpoint rotates through.
    """
    _server, api_url, _storage_url = two_host_redirect
    monkeypatch.setenv("GH_TOKEN", "test-token-xyz")
    target = tmp_path / "out.bin"
    dr.gh_download(api_url, target)
    assert target.read_bytes() == auth_recorder.payload
    assert auth_recorder.api_authorization == "token test-token-xyz", (
        "the API endpoint must receive the token"
    )
    assert auth_recorder.storage_authorization is None, (
        "the storage host must NOT receive the token across a cross-host "
        f"redirect (got {auth_recorder.storage_authorization!r})"
    )


def test_download_without_token_sends_no_authorization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    auth_recorder: _AuthRecorder,
    two_host_redirect: tuple[_RedirectingServer, str, str],
) -> None:
    """Unauthenticated path: no Authorization header at any hop.

    A public release must keep working without a token, and we must not
    invent a header when none is set.
    """
    _server, api_url, _storage_url = two_host_redirect
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    target = tmp_path / "out.bin"
    dr.gh_download(api_url, target)
    assert target.read_bytes() == auth_recorder.payload
    assert auth_recorder.api_authorization is None
    assert auth_recorder.storage_authorization is None


def test_download_same_host_redirect_keeps_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A same-host redirect (e.g. api.github.com -> api.github.com) must keep
    the Authorization header so the final fetch succeeds.

    The stripping rule is "when the host changes", not "always".
    """
    payload = b"same-host-ok\n"
    seen_authorizations: list[str | None] = []

    class SameHostHandler(http.server.BaseHTTPRequestHandler):
        counter = {"hits": 0}

        def do_GET(self) -> None:  # noqa: N802
            seen_authorizations.append(self.headers.get("Authorization"))
            self.counter["hits"] += 1
            if self.counter["hits"] == 1:
                self.send_response(302)
                self.send_header("Location", "/redirected")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_a: object) -> None:  # silence
            return

    httpd = socketserver.TCPServer(("127.0.0.1", 0), SameHostHandler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("GH_TOKEN", "keep-me")
        target = tmp_path / "out.bin"
        dr.gh_download(f"http://127.0.0.1:{port}/asset", target)
        assert target.read_bytes() == payload
        # Both hops on the same host must see the token.
        assert all(a == "token keep-me" for a in seen_authorizations), (
            seen_authorizations
        )
    finally:
        httpd.shutdown()
        httpd.server_close()


# ── Asset-URL resolver ─────────────────────────────────────────────────────
#
# ``_download`` fetching the browser ``/releases/download/<tag>/<name>`` URL
# fails on a PRIVATE repo even with a valid token: that path only
# authenticates a public release's redirect. The lane resolves each asset
# id from the release JSON and downloads via the REST asset endpoint
# ``https://api.github.com/repos/{repo}/releases/assets/{id}`` with
# ``Accept: application/octet-stream``. The redirect-stripping handler
# above protects the token across the asset endpoint's cross-host 302.


def _sample_release() -> dict[str, object]:
    """Minimal release JSON shape mirroring GitHub's REST payload."""
    return {
        "name": "data-2026.12.0",
        "tag_name": "data-2026.12.0",
        "draft": False,
        "assets": [
            {"name": "MANIFEST.json", "id": 101, "state": "uploaded"},
            {"name": "MANIFEST.json.minisig", "id": 102, "state": "uploaded"},
            {
                "name": "sample-data-2026.12.0.tar.zst",
                "id": 103,
                "state": "uploaded",
            },
        ],
    }


def test_resolve_asset_url_without_token_returns_browser_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unauthenticated callers keep the public browser URL (ADR §6).

    Public releases must keep working without a token; the API asset
    endpoint also requires a token, so we never route public callers
    through it.
    """
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    url = dr_github._resolve_asset_url(
        "vig-os/sample", "data-2026.12.0", "MANIFEST.json"
    )
    assert url == (
        "https://github.com/vig-os/sample/releases/download/"
        "data-2026.12.0/MANIFEST.json"
    )


def test_resolve_asset_url_with_token_returns_api_asset_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With a token, resolve the asset id from the release JSON.

    The caller passes the already-fetched release dict so reconcile does
    not re-hit the API for every asset it downloads.
    """
    monkeypatch.setenv("GH_TOKEN", "test-token")
    release = _sample_release()
    url = dr_github._resolve_asset_url(
        "vig-os/sample",
        "data-2026.12.0",
        "sample-data-2026.12.0.tar.zst",
        release=release,
    )
    assert url == ("https://api.github.com/repos/vig-os/sample/releases/assets/103")


def test_resolve_asset_url_with_token_fetches_release_when_omitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without a pre-fetched release, resolve by calling ``gh api``.

    Reconcile passes the release through; the standalone ``verify <tag>``
    path has no release dict yet and fetches it here.
    """
    monkeypatch.setenv("GH_TOKEN", "test-token")
    release = _sample_release()
    observed: list[str] = []

    def fake_gh_api_json(path: str) -> object:
        observed.append(path)
        return release

    monkeypatch.setattr(dr_github, "_gh_api_json", fake_gh_api_json)
    url = dr_github._resolve_asset_url(
        "vig-os/sample", "data-2026.12.0", "MANIFEST.json.minisig"
    )
    assert observed == ["repos/vig-os/sample/releases/tags/data-2026.12.0"]
    assert url == ("https://api.github.com/repos/vig-os/sample/releases/assets/102")


def test_resolve_asset_url_unknown_name_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A manifest-named asset not in the release must fail loudly.

    Reconcile exits 1 (``violated``) and ``verify <tag>`` exits 1 — the
    invariant does not hold, and the caller gets a message that names
    the missing asset instead of a bare HTTP 404.
    """
    monkeypatch.setenv("GH_TOKEN", "test-token")
    release = _sample_release()
    with pytest.raises(dr.DataReleaseError) as excinfo:
        dr_github._resolve_asset_url(
            "vig-os/sample",
            "data-2026.12.0",
            "ghost-asset.tar.zst",
            release=release,
        )
    msg = str(excinfo.value)
    assert "ghost-asset.tar.zst" in msg
    assert "data-2026.12.0" in msg


def test_gh_download_sends_octet_stream_accept_with_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    auth_recorder: _AuthRecorder,
    two_host_redirect: tuple[_RedirectingServer, str, str],
) -> None:
    """The authenticated fetch must carry ``Accept: application/octet-stream``.

    The GitHub REST contract requires that header for a release-asset
    download to return the asset bytes (the default is JSON metadata).
    The B1 test above does not assert this; we pin it here so a future
    refactor of ``gh_download`` cannot silently drop the Accept header.
    """
    _server, api_url, _storage_url = two_host_redirect
    monkeypatch.setenv("GH_TOKEN", "test-token-abc")
    target = tmp_path / "out.bin"
    dr.gh_download(api_url, target)
    assert auth_recorder.api_accept == "application/octet-stream"
