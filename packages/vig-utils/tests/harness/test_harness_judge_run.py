"""``harness judge run``: the script path and the Haiku API (ADR-harness §4).

No test reaches the network: ``vig_utils.harness.haiku.urlopen`` is replaced by
:class:`FakeAPI`, which records every request and answers from a script. The
oracles are ADR §4's provider resolution ("In a script, ``harness judge run``
resolves ``auto`` as ``haiku`` (when ``ANTHROPIC_API_KEY`` and ``judge.model``
are set), else ``self``. ``self`` in a script means exit 3 with the request
printed"; "A pinned provider that is unavailable is an error, not a fallback";
"``run`` with ``provider: s1`` is always an error") and its confidence table
(the share of ``judge.haiku_samples`` samples that agree with the majority).
"""

from __future__ import annotations

import http.client
import io
import json
import ssl
from typing import TYPE_CHECKING

import pytest
from harness_fixtures import consumer
from vig_utils.harness import events, haiku
from vig_utils.harness.cli import main

if TYPE_CHECKING:
    from pathlib import Path

KEY = "Q7zX9vK2mW4pR8tY3nB6hJ5c"
MODEL = "Haiku-Test-Model"
INPUTS = ("--input=finding=new text", "--input=candidate=old text")


class FakeAPI:
    """Stands in for ``HTTPSConnection``: records each request, answers from ``replies``.

    A reply is a label (a 200 with that text), an ``int`` (that HTTP status with
    an API error body), ``bytes`` (a 200 with that raw body) or an exception
    instance (raised by ``getresponse``). Every connection must be closed.
    """

    def __init__(self) -> None:
        self.replies: list = []
        self.requests: list[dict] = []
        self.connections: list[dict] = []
        self.open = 0

    def __call__(self, host, timeout=None, **kwargs):
        self.open += 1
        self.connections.append(kwargs)
        return _Connection(self, host, timeout)


class _Connection:
    def __init__(self, api: FakeAPI, host: str, timeout) -> None:
        self.api, self.host, self.timeout = api, host, timeout

    def request(self, method, path, body=None, headers=None):
        self.api.requests.append(
            {
                "url": f"https://{self.host}{path}",
                "method": method,
                "headers": {k.lower(): v for k, v in headers.items()},
                "body": json.loads(body),
                "timeout": self.timeout,
            }
        )

    def getresponse(self):
        reply = self.api.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, int):
            body = {"type": "error", "error": {"type": "overloaded_error"}}
            return _Response(json.dumps(body).encode(), reply)
        if isinstance(reply, str):
            reply = json.dumps(
                {
                    "id": f"msg_{len(self.api.requests)}",
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "text", "text": reply}],
                    "stop_reason": "end_turn",
                }
            ).encode()
        return _Response(reply, 200)

    def close(self):
        self.api.open -= 1


class _Response(io.BytesIO):
    def __init__(self, body: bytes, status: int) -> None:
        super().__init__(body)
        self.status = status


@pytest.fixture
def api(monkeypatch):
    """Install a FakeAPI with no replies; tests set ``api.replies``.

    Guards the transport too: the real class is HTTPS-only, and no
    connection is left open after a run.
    """
    assert haiku.HTTPSConnection is http.client.HTTPSConnection
    fake = FakeAPI()
    monkeypatch.setattr(haiku, "HTTPSConnection", fake)
    yield fake
    assert fake.open == 0


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)


def judge_root(tmp_path: Path, judge: str = f"{{model: {MODEL}}}") -> Path:
    return consumer(tmp_path, f"judge: {judge}\n")


def run(capsys, root: Path, *argv: str) -> tuple[int, object, str]:
    """Run ``harness judge run``; return the exit code, parsed stdout (or None), stderr."""
    try:
        code = main(["judge", "run", *argv, "--root", str(root)])
    except SystemExit as exit_:  # argparse usage errors
        code = exit_.code
    out, err = capsys.readouterr()
    return code, json.loads(out) if out.strip() else None, err


def dedupe(capsys, root: Path) -> tuple[int, object, str]:
    return run(capsys, root, "findings.dedupe", *INPUTS)


def emitted(root: Path) -> list[tuple[str, dict]]:
    """Every event in the sink, decoded and validated: (eventName, plain attributes)."""
    path = root / ".harness/events.jsonl"
    found = []
    for line in path.read_text().splitlines() if path.exists() else []:
        doc = events.validate(json.loads(line))
        rec = doc["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
        plain = {k: next(iter(v.values())) for k, v in rec["attributes"].items()}
        found.append((rec["eventName"], plain))
    return found


def state_files(root: Path) -> dict[str, str]:
    """Every file under .harness/, by relative path, with its text."""
    base = root / ".harness"
    return {
        str(p.relative_to(base)): p.read_text()
        for p in sorted(base.rglob("*"))
        if p.is_file()
    }


def fragments(key: str, size: int = 6) -> set[str]:
    """Every ``size``-character substring of ``key``: a partial leak is a leak."""
    return {key[i : i + size] for i in range(len(key) - size + 1)}


def assert_no_secret(root: Path, *texts: str, key: str = KEY) -> None:
    """No 6+ character piece of ``key`` in ``texts``, state or events."""
    for text in (*texts, *state_files(root).values()):
        leaked = [piece for piece in fragments(key) if piece in text]
        assert leaked == [], leaked


# --- the Haiku path ------------------------------------------------------------


@pytest.mark.usefixtures("keyed")
def test_unanimous_samples_record_a_confident_haiku_call(capsys, tmp_path, api):
    """Guards run's composition: prepare, judge.haiku_samples API calls, then record."""
    root = judge_root(tmp_path)
    api.replies = ["duplicate"] * 3
    code, out, err = dedupe(capsys, root)
    assert code == 0
    assert "harness: judge:" not in err
    assert out["label"] == "duplicate"
    assert out["confidence"] == 1.0
    assert (out["escalate"], out["to"]) == (False, None)
    assert len(api.requests) == 3
    ((name, attrs),) = emitted(root)
    assert name == "harness.judge"
    assert attrs["call_id"] == out["call_id"]
    assert attrs["provider"] == "haiku"
    assert attrs["model"] == MODEL.lower()
    assert attrs["samples"] == 3
    assert attrs["confidence"] == 1.0
    assert "provider_call_id" not in attrs
    assert f"judge/{out['call_id']}.recorded.json" in state_files(root)


@pytest.mark.usefixtures("keyed")
@pytest.mark.parametrize(
    ("replies", "label"),
    [
        (["distinct", "duplicate", "duplicate"], "duplicate"),
        (["duplicate", "distinct", "distinct"], "distinct"),
        (["distinct", "distinct", "duplicate"], "distinct"),
    ],
)
def test_disagreeing_samples_take_the_majority_and_escalate(
    capsys, tmp_path, api, replies, label
):
    """Guards the majority count: every sample counts, wherever the minority sits."""
    root = judge_root(tmp_path)
    api.replies = replies
    code, out, _ = dedupe(capsys, root)
    assert code == 0
    assert out["label"] == label
    assert out["confidence"] == pytest.approx(2 / 3)
    assert (out["escalate"], out["to"]) == (True, "agent")
    ((_, attrs),) = emitted(root)
    assert attrs["escalation_reason"] == "low_confidence"
    assert attrs["samples"] == 3


@pytest.mark.usefixtures("keyed")
def test_every_one_of_haiku_samples_is_requested(capsys, tmp_path, api):
    """Guards a skipped sample: judge.haiku_samples requests, each counted."""
    root = judge_root(
        tmp_path, f"{{model: {MODEL}, haiku_samples: 5, min_confidence: 0.5}}"
    )
    api.replies = ["duplicate", "distinct", "duplicate", "distinct", "distinct"]
    code, out, _ = dedupe(capsys, root)
    assert code == 0
    assert len(api.requests) == 5
    assert (out["label"], out["confidence"]) == ("distinct", 0.6)
    assert emitted(root)[0][1]["samples"] == 5


@pytest.mark.usefixtures("keyed")
def test_each_sample_is_one_independent_messages_request(capsys, tmp_path, api):
    """Guards the request: the configured model, the rendered prompt, the key header, a timeout."""
    root = judge_root(tmp_path)
    api.replies = ["duplicate"] * 3
    dedupe(capsys, root)
    for request in api.requests:
        assert request["url"] == "https://api.anthropic.com/v1/messages"
        assert request["method"] == "POST"
        assert request["headers"]["x-api-key"] == KEY
        assert request["headers"]["anthropic-version"] == "2023-06-01"
        assert request["headers"]["content-type"] == "application/json"
        assert request["timeout"] is not None
        assert request["timeout"] > 0
        body = request["body"]
        assert body["model"] == MODEL.lower(), "the id record stores is the id sent"
        assert body["max_tokens"] > 0
        ((message,),) = [body["messages"]]
        assert message["role"] == "user"
        assert "new text" in message["content"]
        assert "old text" in message["content"]
        assert "- duplicate:" in message["content"]


@pytest.mark.usefixtures("keyed")
def test_a_reply_with_surrounding_whitespace_is_its_label(capsys, tmp_path, api):
    """Guards the reply parse: a trailing newline is not a different answer."""
    root = judge_root(tmp_path)
    api.replies = ["duplicate\n", " duplicate", "duplicate"]
    code, out, _ = dedupe(capsys, root)
    assert (code, out["label"], out["confidence"]) == (0, "duplicate", 1.0)


@pytest.mark.usefixtures("keyed")
def test_the_key_never_reaches_stdout_stderr_state_or_events(capsys, tmp_path, api):
    """Guards ADR §4's env-only key: it is sent as a header and written nowhere."""
    root = judge_root(tmp_path)
    api.replies = ["duplicate", "distinct", 500]
    _, _, err = dedupe(capsys, root)
    api.replies = ["duplicate"] * 3
    code, out, err2 = dedupe(capsys, root)
    assert code == 0
    assert_no_secret(root, err, err2, json.dumps(out))
    assert any(r["headers"]["x-api-key"] == KEY for r in api.requests)


# --- failures: never a silent pass, never a crash --------------------------------

FAILURES = {
    "429": 429,
    "500": 500,
    "529": 529,
    "timeout": TimeoutError("timed out"),
    "socket timeout": TimeoutError("timed out"),
    "unreachable": OSError("Name or service not known"),
    "connection reset": ConnectionResetError("reset"),
    "bad status line": http.client.BadStatusLine("garbage"),
    "not json": b"<html>bad gateway</html>",
    "no content": json.dumps({"id": "msg_1", "type": "message"}).encode(),
    "empty content": json.dumps({"id": "msg_1", "content": []}).encode(),
    "content not a list": json.dumps({"content": "duplicate"}).encode(),
    "not a label": "Duplicate, because both describe the same crash.",
    "json array": b"[1, 2]",
    "blank text": "  \n",
    "no text block": json.dumps(
        {"content": [{"type": "tool_use", "id": "t"}]}
    ).encode(),
    "text not a string": json.dumps(
        {"content": [{"type": "text", "text": 1}]}
    ).encode(),
}


@pytest.mark.usefixtures("keyed")
@pytest.mark.parametrize("failure", list(FAILURES.values()), ids=list(FAILURES))
def test_a_failed_sample_under_auto_hands_the_request_back(
    capsys, tmp_path, api, failure
):
    """Guards ADR §4's fallback: auto falls to self, and self in a script is exit 3."""
    root = judge_root(tmp_path)
    api.replies = ["duplicate", failure, "duplicate"]
    code, out, err = dedupe(capsys, root)
    assert code == 3
    assert out["type"] == "findings.dedupe"
    assert out["labels"] == ["duplicate", "distinct"]
    assert "new text" in out["prompt"]
    assert "haiku" in err
    assert len(api.requests) == 2, "the first failure stops the sampling"
    assert emitted(root) == []
    assert set(state_files(root)) == {f"judge/{out['call_id']}.prepared.json"}
    assert_no_secret(root, err, json.dumps(out))


@pytest.mark.usefixtures("keyed")
@pytest.mark.parametrize("failure", [429, TimeoutError("timed out"), b"{}"])
def test_a_handed_back_call_can_be_recorded_by_the_agent(
    capsys, tmp_path, api, failure
):
    """Guards the exit-3 contract: the printed call_id is a live, unrecorded call."""
    root = judge_root(tmp_path)
    api.replies = [failure]
    _, request, _ = dedupe(capsys, root)
    code = main(
        [
            "judge",
            "record",
            "--call-id",
            request["call_id"],
            "--provider",
            "self",
            "--label",
            "distinct",
            "--root",
            str(root),
        ]
    )
    capsys.readouterr()
    assert code == 0
    assert emitted(root)[0][1]["provider"] == "self"


@pytest.mark.usefixtures("keyed")
@pytest.mark.parametrize("failure", [429, 503, TimeoutError("timed out"), b"nope"])
def test_a_failed_sample_under_a_haiku_pin_is_an_error(capsys, tmp_path, api, failure):
    """Guards ADR §4's pin: an unavailable pinned provider is an error, not a fallback."""
    root = judge_root(tmp_path, f"{{provider: haiku, model: {MODEL}}}")
    api.replies = [failure]
    code, out, err = dedupe(capsys, root)
    assert (code, out) == (1, None)
    assert "harness: judge:" in err
    (call,) = [p for p in state_files(root) if p.endswith(".prepared.json")]
    assert call.removeprefix("judge/").removesuffix(".prepared.json") in err
    assert emitted(root) == []
    assert_no_secret(root, err)


@pytest.mark.usefixtures("keyed")
def test_an_http_error_names_its_status(capsys, tmp_path, api):
    """Guards a diagnosable failure: the status and the API's error type are reported."""
    root = judge_root(tmp_path)
    api.replies = [429]
    _, _, err = dedupe(capsys, root)
    assert "429" in err
    assert "overloaded_error" in err


# --- provider resolution ----------------------------------------------------------


@pytest.mark.parametrize(
    ("env_key", "judge"),
    [
        (None, f"{{model: {MODEL}}}"),
        ("", f"{{model: {MODEL}}}"),
        (KEY, "{}"),
        (KEY, "{provider: self}"),
        (KEY, f"{{provider: self, model: {MODEL}}}"),
    ],
    ids=["no key", "empty key", "no model", "self pinned", "self pinned with model"],
)
def test_self_in_a_script_prints_the_request_and_exits_3(
    capsys, tmp_path, api, monkeypatch, env_key, judge
):
    """Guards zero setup: no key or no model resolves auto to self; no request is sent."""
    if env_key is None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_API_KEY", env_key)
    root = judge_root(tmp_path, judge)
    code, out, err = dedupe(capsys, root)
    assert code == 3
    assert set(out) >= {"call_id", "prompt", "labels", "kind", "use_case"}
    assert "self" in err
    assert api.requests == []
    assert emitted(root) == []
    assert set(state_files(root)) == {f"judge/{out['call_id']}.prepared.json"}


@pytest.mark.parametrize(
    ("env_key", "judge", "needs"),
    [
        (None, f"{{provider: haiku, model: {MODEL}}}", "ANTHROPIC_API_KEY"),
        (KEY, "{provider: haiku}", "judge.model"),
        (KEY, f"{{provider: s1, model: {MODEL}}}", "s1"),
    ],
    ids=["haiku pinned, no key", "haiku pinned, no model", "s1 pinned"],
)
def test_a_pinned_provider_run_cannot_reach_is_an_error(
    capsys, tmp_path, api, monkeypatch, env_key, judge, needs
):
    """Guards ADR §4: a pin is a statement; run with s1 is always an error. Nothing is prepared."""
    if env_key is None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_API_KEY", env_key)
    root = judge_root(tmp_path, judge)
    code, out, err = dedupe(capsys, root)
    assert (code, out) == (1, None)
    assert needs in err
    assert api.requests == []
    assert state_files(root) == {}


@pytest.mark.usefixtures("keyed")
def test_a_model_the_event_cannot_carry_is_a_config_error(capsys, tmp_path, api):
    """Guards judge.model up front: a bad id fails before any API call or state."""
    root = judge_root(tmp_path, "{model: 'haiku model!'}")
    code, out, err = dedupe(capsys, root)
    assert (code, out) == (1, None)
    assert "judge.model" in err
    assert api.requests == []
    assert state_files(root) == {}


@pytest.mark.usefixtures("keyed")
@pytest.mark.parametrize(
    "argv",
    [
        ("no.such_type", *INPUTS),
        ("findings.dedupe", "--input=finding=x"),
        ("findings.dedupe", *INPUTS, "--input=extra=y"),
    ],
    ids=["unknown type", "missing input", "unknown input"],
)
def test_a_refused_request_is_exit_2_with_no_api_call(capsys, tmp_path, api, argv):
    """Guards prepare's checks inside run: a bad request never reaches the API."""
    root = judge_root(tmp_path)
    code, out, err = run(capsys, root, *argv)
    assert (code, out) == (2, None)
    assert "harness: judge:" in err
    assert api.requests == []


@pytest.mark.usefixtures("keyed")
def test_run_applies_the_types_escalation(capsys, tmp_path, api):
    """Guards record's reuse: an owner_only label escalates to the owner even when unanimous."""
    root = judge_root(tmp_path)
    api.replies = ["not_derivable"] * 3
    code, out, _ = run(
        capsys,
        root,
        "owner_question.derivable",
        "--input=question=Which port?",
        "--input=principles=None.",
    )
    assert code == 0
    assert (out["label"], out["confidence"]) == ("not_derivable", 1.0)
    assert (out["escalate"], out["to"]) == (True, "owner")
    assert emitted(root)[0][1]["escalation_reason"] == "owner_only"


@pytest.mark.usefixtures("keyed")
def test_the_connection_verifies_the_server_certificate(capsys, tmp_path, api):
    """Guards TLS: every connection gets a context that checks the chain and host."""
    root = judge_root(tmp_path)
    api.replies = ["duplicate"] * 3
    dedupe(capsys, root)
    assert len(api.connections) == 3
    for kwargs in api.connections:
        context = kwargs["context"]
        assert isinstance(context, ssl.SSLContext)
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True


# --- a malformed key never reaches a header, a traceback or a log -------------

BAD_KEYS = {
    "trailing CR": "Zr8Kq2Vw7Xn4Bt9Lm3Pj\r",
    "inner LF": "Hy6Dc1Fg8\nSw5Ue2Ra7Qk",
    "non-ASCII": "Mv3Nx9Jb4\u00fcTp6Wz1Gs",
    "non-latin-1": "Ck5Ld8Ef2\u2603Yh7Oa4Iu",
    "inner space": "Bn2Vc6Xz9 Ka3Sd7Fg1Hj",
}
# The keys http.client itself rejects in ``request``, before it connects.
HEADER_ERRORS = ("trailing CR", "inner LF", "non-latin-1")


@pytest.mark.parametrize(
    "judge",
    [f"{{model: {MODEL}}}", f"{{provider: haiku, model: {MODEL}}}"],
    ids=["auto", "haiku pinned"],
)
@pytest.mark.parametrize("bad", list(BAD_KEYS.values()), ids=list(BAD_KEYS))
def test_a_malformed_key_is_a_key_free_config_error(
    capsys, tmp_path, api, monkeypatch, bad, judge
):
    """Guards the key check at the env read: exit 1, nothing sent, no piece of the key shown."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", bad)
    root = judge_root(tmp_path, judge)
    code, out, err = dedupe(capsys, root)
    assert (code, out) == (1, None)
    assert "ANTHROPIC_API_KEY is not a valid API key" in err
    assert api.requests == []
    assert state_files(root) == {}
    assert_no_secret(root, err, key=bad)


@pytest.mark.parametrize("bad", [BAD_KEYS[k] for k in HEADER_ERRORS], ids=HEADER_ERRORS)
def test_the_transport_turns_a_header_error_into_a_key_free_haiku_error(bad):
    """Guards the second defence: http.client's header ValueError never escapes with the key.

    The real ``HTTPSConnection`` validates headers in ``request`` before it
    connects, so this reaches no network.
    """
    with pytest.raises(haiku.HaikuError) as raised:
        haiku.sample("prompt", "model", bad, ["a"])
    text = (
        str(raised.value)
        + repr(raised.value.__cause__)
        + repr(raised.value.__context__)
    )
    assert raised.value.__cause__ is None
    assert [piece for piece in fragments(bad) if piece in text] == []
