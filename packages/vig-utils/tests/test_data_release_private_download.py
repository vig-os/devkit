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
