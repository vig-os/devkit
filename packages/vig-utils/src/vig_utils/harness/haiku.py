"""The Haiku API transport of ``harness judge run`` (ADR-harness §4).

One sample is one independent request to the Anthropic Messages API
(``POST /v1/messages``) with the rendered prompt as the only user message.
The reply's text, stripped of surrounding whitespace, must be exactly one of
the type's labels. Plain HTTP through the standard library: the harness adds no
runtime dependency (ADR-harness, Consequences), and one endpoint with one
request shape does not need the SDK.

The model id is the caller's (``judge.model``, which has no devkit default);
the API key is read from ``ANTHROPIC_API_KEY`` by the caller and sent only as
the ``x-api-key`` header. No message here ever contains the key, a prompt or a
reply: a failure names the sample, the HTTP status or network error, and the
API's error type.

There are no retries. A timeout, a network error, a non-2xx status or a reply
that is not a label raises :class:`HaikuError` at the first failed sample, and
the caller applies ADR §4's provider resolution (``auto`` hands the request back
to the calling agent; a ``haiku`` pin is an error). A retry would hide an
outage behind a longer wall time, and the agent fallback already exists.
"""

from __future__ import annotations

import json
import ssl
from http.client import HTTPException, HTTPSConnection
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Collection

HOST = "api.anthropic.com"
PATH = "/v1/messages"
API_VERSION = "2023-06-01"
# Seconds per request. A label is a few tokens; a slower answer is an outage.
TIMEOUT = 30
# The longest label (a triage ``<concern>/<urgency>`` pair) is far below this;
# a reply cut at the cap is not a label, so it fails as one.
MAX_TOKENS = 64
# The most of one response body that is read.
MAX_BODY = 1 << 20


class HaikuError(Exception):
    """A sample that produced no label; the message never holds the key or texts."""


def _error_type(raw: bytes) -> str:
    """The API's ``error.type`` from a non-2xx body, or ``unknown``."""
    try:
        kind = json.loads(raw)["error"]["type"]
    except ValueError, TypeError, KeyError:
        return "unknown"
    return kind if isinstance(kind, str) and kind.isidentifier() else "unknown"


def _post(body: bytes, key: str) -> bytes:
    """POST one Messages request over TLS; return a 2xx body or raise HaikuError.

    ``HTTPSConnection`` can only speak HTTPS to the fixed host, with a context
    from :func:`ssl.create_default_context` that verifies the certificate chain
    and the host name, so the key never travels in plain text and no redirect
    is followed.
    """
    connection = HTTPSConnection(
        HOST, timeout=TIMEOUT, context=ssl.create_default_context()
    )
    bad_headers = False
    try:
        connection.request(
            "POST",
            PATH,
            body=body,
            headers={
                "x-api-key": key,
                "anthropic-version": API_VERSION,
                "content-type": "application/json",
            },
        )
        response = connection.getresponse()
        status, raw = response.status, response.read(MAX_BODY)
    except ValueError:
        # http.client refuses a header value with CR/LF or outside latin-1 and
        # quotes the value. The caller validates the key; this is the backstop,
        # raised outside the handler so no traceback context holds the key.
        bad_headers = True
    except (OSError, HTTPException) as error:  # a timeout is an OSError
        raise HaikuError(f"network error: {type(error).__name__}") from None
    finally:
        connection.close()
    if bad_headers:
        raise HaikuError("the request headers are invalid")
    if not 200 <= status < 300:  # noqa: PLR2004
        raise HaikuError(f"HTTP {status} ({_error_type(raw)})")
    return raw


def _reply_text(raw: bytes) -> str:
    """The concatenated text blocks of one Messages response."""
    try:
        doc: Any = json.loads(raw)
    except ValueError:
        raise HaikuError("the response is not JSON") from None
    content = doc.get("content") if isinstance(doc, dict) else None
    if not isinstance(content, list):
        raise HaikuError("the response has no content list")
    texts = [
        block["text"]
        for block in content
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    ]
    if not texts:
        raise HaikuError("the response has no text")
    return "".join(texts)


def sample(prompt: str, model: str, key: str, labels: Collection[str]) -> str:
    """Ask once; return the label the reply names, or raise :class:`HaikuError`."""
    body = json.dumps(
        {
            "model": model,
            "max_tokens": MAX_TOKENS,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode()
    label = _reply_text(_post(body, key)).strip()
    if label not in labels:
        raise HaikuError("the reply is not one of the type's labels")
    return label


def samples(
    prompt: str, model: str, key: str, labels: Collection[str], count: int
) -> list[str]:
    """``count`` independent samples, in order; the first failure raises."""
    found = []
    for n in range(1, count + 1):
        try:
            found.append(sample(prompt, model, key, labels))
        except HaikuError as error:
            raise HaikuError(f"sample {n} of {count}: {error}") from None
    return found
