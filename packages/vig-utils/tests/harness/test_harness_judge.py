"""The fast-judge adapter: judgment types, ``prepare``, ``record``, ``verdict`` (ADR-harness §4).

Every test drives the ``harness judge`` command against a synthetic consumer,
so the CLI wiring is covered with the decision core. The oracles are the ADR's
§4 tables, written out here.
"""

from __future__ import annotations

import contextlib
import copy
import itertools
import json
import os
import re
import threading
from typing import TYPE_CHECKING

import pytest
from harness_fixtures import consumer
from vig_utils.harness import events, judge
from vig_utils.harness.cli import main
from vig_utils.harness.contract import validate_harness
from vig_utils.harness.errors import ConfigError

if TYPE_CHECKING:
    from pathlib import Path

UUID4 = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
)
# ADR §4 "The six v1 types", minus triage (derived from config, tested below):
# type -> (kind, labels lowest first, high_stakes, owner_only, min_confidence).
STATIC_TYPES = {
    "findings.dedupe": ("yes_no", ["duplicate", "distinct"], "never", "never", None),
    "owner_question.derivable": (
        "yes_no",
        ["derivable", "not_derivable"],
        "never",
        ["not_derivable"],
        None,
    ),
    "message.asks_owner": ("yes_no", ["asks", "no_ask"], "never", "never", 0.95),
    "gate_log.failed": (
        "choice",
        ["failed", "passed", "inconclusive"],
        ["passed"],
        "never",
        None,
    ),
    "pr.on_demo_path": ("yes_no", ["on_path", "off_path"], "never", "never", None),
}


def run(capsys, *argv: str) -> tuple[int, object, str]:
    """Run ``harness judge``; return the exit code, parsed stdout (or None) and stderr."""
    try:
        code = main(["judge", *argv])
    except SystemExit as exit_:  # argparse usage errors
        code = exit_.code
    out, err = capsys.readouterr()
    return code, json.loads(out) if out.strip() else None, err


def emitted(root: Path) -> list[tuple[str, dict]]:
    """Every event in the sink, decoded and validated: (eventName, attributes)."""
    path = root / ".harness/events.jsonl"
    lines = path.read_text().splitlines() if path.exists() else []
    found = []
    for line in lines:
        doc = events.validate(json.loads(line))
        rec = doc["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
        found.append((rec["eventName"], rec["attributes"]))
    return found


def prepare(capsys, root: Path, kind: str = "findings.dedupe", **inputs: str) -> str:
    """Prepare one call with valid inputs; return its call_id."""
    inputs = inputs or {"finding": "f", "candidate": "c"}
    args = [f"--input={k}={v}" for k, v in inputs.items()]
    code, request, _ = run(capsys, "prepare", kind, *args, "--root", str(root))
    assert code == 0
    return request["call_id"]


def record(capsys, root: Path, call_id: str, *args: str) -> tuple[int, object, str]:
    return run(capsys, "record", "--call-id", call_id, *args, "--root", str(root))


def judged(root: Path) -> dict:
    """The attributes of the only ``harness.judge`` event, as plain values."""
    (attrs,) = [a for name, a in emitted(root) if name == "harness.judge"]
    return {key: next(iter(value.values())) for key, value in attrs.items()}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return consumer(tmp_path)


def defaults() -> dict:
    return validate_harness({"contract": 1, "version": "1.0.0"}).settings


# --- judgment types and the meta-schema ------------------------------------


def test_every_builtin_type_validates_against_the_meta_schema():
    """Guards the shipped type files: each passes the meta-schema and its own rules."""
    documents = judge.builtin_documents()
    assert documents
    for name, doc in documents.items():
        assert judge.type_errors(doc) == [], name
        assert doc["type"] == name


def test_the_types_are_exactly_the_event_schema_enum():
    """Guards a type file without an event enum entry (its events would be dropped)."""
    schema = events._validator().schema["$defs"]["harness.judge"]
    enum = schema["properties"]["type"]["properties"]["stringValue"]["enum"]
    assert sorted(judge.builtin_documents()) == sorted(enum)


@pytest.mark.parametrize(("name", "row"), STATIC_TYPES.items())
def test_the_static_types_match_the_adr_table(name, row):
    """Guards the labels, kind and stakes of ADR §4's table, label order included."""
    kind, labels, high_stakes, owner_only, min_confidence = row
    jtype = judge.load_types(defaults())[name]
    assert (jtype.kind, list(jtype.labels)) == (kind, labels)
    assert jtype.high_stakes == (tuple(high_stakes) if high_stakes != "never" else ())
    assert jtype.owner_only == (tuple(owner_only) if owner_only != "never" else ())
    assert jtype.min_confidence == min_confidence


def test_triage_labels_and_stakes_derive_from_config():
    """Guards triage.concern_urgency: concern × urgency labels, floor concerns high-stakes."""
    settings = validate_harness(
        {
            "contract": 1,
            "version": "1.0.0",
            "triage": {
                "concerns": ["correctness", "security"],
                "urgency": ["blocking", "attached", "next", "backlog"],
                "floor": {"security": "next"},
            },
        }
    ).settings
    jtype = judge.load_types(settings)["triage.concern_urgency"]
    urgency = ["blocking", "attached", "next", "backlog"]
    assert list(jtype.labels) == [
        f"{c}/{u}" for c in ("correctness", "security") for u in urgency
    ]
    assert jtype.high_stakes == tuple(f"security/{u}" for u in urgency)
    assert jtype.kind == "choice"
    assert jtype.owner_only == ()


def _broken(mutate) -> dict:
    doc = copy.deepcopy(judge.builtin_documents()["findings.dedupe"])
    mutate(doc)
    return doc


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.pop("kind"), "'kind' is a required property"),
        (lambda d: d.update(extra=1), "Additional properties"),
        (lambda d: d["labels"].update(maybe="m"), "yes_no needs exactly two labels"),
        (lambda d: d["labels"].update({"Bad Label": "x"}), "does not match"),
        (lambda d: d.update(high_stakes=["unknown"]), "high_stakes: 'unknown'"),
        (lambda d: d.update(owner_only=["unknown"]), "owner_only: 'unknown'"),
        (lambda d: d["inputs"].update(finding=0), "less than the minimum"),
        (lambda d: d["inputs"].update(extra=10), "input 'extra' is not in the prompt"),
        (lambda d: d.update(prompt="${nope} ${finding} ${candidate}"), "'nope'"),
        (lambda d: d.update(prompt="${finding} ${candidate}"), "needs ${labels}"),
        (lambda d: d.update(min_confidence=1.5), "greater than the maximum"),
        (lambda d: d.update(derive="triage"), "derive replaces labels"),
        (
            lambda d: d.update(kind="choice", labels={"duplicate": "x"}),
            "does not have enough properties",
        ),
        (lambda d: d["inputs"].update(labels=10), "input name 'labels' is reserved"),
    ],
)
def test_the_meta_schema_rejects_a_broken_type(mutate, message):
    """Guards each meta-schema rule: one broken copy of a valid type per rule."""
    errors = judge.type_errors(_broken(mutate))
    assert any(message in error for error in errors), errors


def test_a_type_file_must_carry_its_own_name(monkeypatch):
    """Guards load_types against a type file whose ``type`` is not its file name."""
    documents = judge.builtin_documents()
    documents["findings.renamed"] = documents.pop("findings.dedupe")
    monkeypatch.setattr(judge, "builtin_documents", lambda: documents)
    with pytest.raises(ConfigError, match="differs from the file name"):
        judge.load_types(defaults())


# --- prepare ---------------------------------------------------------------


def test_prepare_prints_the_request_and_keeps_the_inputs_in_process(capsys, root):
    """Guards prepare's output (UUIDv4, rendered prompt, labels) and that inputs never persist."""
    secret = "the finding text SECRET-123"
    (root / "candidate.txt").write_text("an older finding")
    code, request, _ = run(
        capsys,
        "prepare",
        "findings.dedupe",
        f"--input=finding={secret}",
        f"--input=candidate=@{root / 'candidate.txt'}",  # relative to the cwd
        "--root",
        str(root),
    )
    assert code == 0
    assert UUID4.fullmatch(request["call_id"])
    assert secret in request["prompt"]
    assert "an older finding" in request["prompt"]
    assert "- duplicate:" in request["prompt"]
    assert request["labels"] == ["duplicate", "distinct"]
    assert (request["kind"], request["use_case"]) == ("yes_no", "findings-dedupe")
    assert request["haiku_samples"] == 3
    state = b"".join(p.read_bytes() for p in (root / ".harness").rglob("*.json"))
    assert state
    assert b"SECRET-123" not in state
    assert b"older finding" not in state
    assert emitted(root) == []


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["findings.dedupe", "--input=finding=x"], "missing input 'candidate'"),
        (
            [
                "findings.dedupe",
                "--input=finding=x",
                "--input=candidate=y",
                "--input=z=1",
            ],
            "unknown input 'z'",
        ),
        (
            ["findings.dedupe", "--input=finding=x", "--input=finding=y"],
            "input 'finding' given twice",
        ),
        (
            ["findings.dedupe", "--input=finding=" + "x" * 4001, "--input=candidate=y"],
            "input 'finding' is 4001 characters; the limit is 4000",
        ),
        (
            ["findings.dedupe", "--input=finding=@missing.txt", "--input=candidate=y"],
            "missing.txt",
        ),
        (["findings.dedupe", "--input=finding"], "expected name=value"),
        (
            ["findings.dedupe", "--input=finding=@/dev/null", "--input=candidate=y"],
            "/dev/null is not a regular file",
        ),
        (["no.such_type", "--input=a=b"], "unknown judgment type 'no.such_type'"),
    ],
)
def test_prepare_fails_closed_on_bad_inputs(capsys, root, args, message):
    """Guards prepare against missing, unknown, repeated, oversize and unreadable inputs."""
    code, out, err = run(capsys, "prepare", *args, "--root", str(root))
    assert (code, out) == (2, None)
    assert message in err
    assert not (root / ".harness/judge").exists() or not any(
        (root / ".harness/judge").iterdir()
    )


def test_an_input_of_exactly_max_chars_is_accepted(capsys, root):
    """Guards the limit's boundary: max_chars itself passes, one more is refused."""
    args = ["prepare", "findings.dedupe", "--input=candidate=y", "--root", str(root)]
    code, request, _ = run(capsys, *args, "--input=finding=" + "x" * 4000)
    assert code == 0
    assert "x" * 4000 in request["prompt"]


def test_an_override_for_an_unknown_type_fails_closed(capsys, tmp_path):
    """Guards a judge.types key that names no type (a typo would silently do nothing)."""
    root = consumer(
        tmp_path, "judge: {types: {message.ask_owner: {min_confidence: 0.8}}}\n"
    )
    code, out, err = run(
        capsys,
        "prepare",
        "message.asks_owner",
        "--input=message=m",
        "--root",
        str(root),
    )
    assert (code, out) == (1, None)
    assert "message.ask_owner" in err


def prepare_args(root: Path, *inputs: str) -> list[str]:
    return ["prepare", "findings.dedupe", *inputs, "--root", str(root)]


def test_an_input_file_is_read_through_one_bounded_handle(capsys, root, monkeypatch):
    """Guards the bound: at most 4 * max_chars + 1 bytes are read, even from a huge file.

    The bound binds on the bytes read from the open handle, not on an earlier
    ``stat``, so a file that grows after it was sized still cannot be read whole.
    """
    big = root / "big.txt"
    big.write_text("x" * 100_000)
    read = []
    original = judge.os.read
    monkeypatch.setattr(
        judge.os,
        "read",
        lambda fd, n: read.append(len(data := original(fd, n))) or data,
    )
    code, out, err = run(
        capsys, *prepare_args(root, f"--input=finding=@{big}", "--input=candidate=y")
    )
    assert (code, out) == (2, None)
    assert "more than 16000 bytes" in err
    assert sum(read) == 4 * 4000 + 1


def test_a_multibyte_file_within_max_chars_is_accepted(capsys, root):
    """Guards that the byte bound only pre-filters: characters, not bytes, are the limit."""
    text = root / "wide.txt"
    text.write_text("\u00e9" * 4000, encoding="utf-8")  # 8000 bytes, 4000 characters
    code, request, _ = run(
        capsys, *prepare_args(root, f"--input=finding=@{text}", "--input=candidate=y")
    )
    assert code == 0
    assert "\u00e9" * 4000 in request["prompt"]


def test_a_double_at_passes_a_literal_at_sign(capsys, root):
    """Guards the escape: ``@@text`` is the literal ``@text``, never a file name."""
    code, request, _ = run(
        capsys, *prepare_args(root, "--input=finding=@@handle", "--input=candidate=y")
    )
    assert code == 0
    assert "\n@handle\n" in request["prompt"]


def test_a_repeated_call_id_never_overwrites_its_state(capsys, root, monkeypatch):
    """Guards O_EXCL: a second prepare with the same call_id fails and leaves the first."""
    fixed = judge.uuid.UUID("12345678-1234-4123-8123-123456789abc")
    monkeypatch.setattr(judge.uuid, "uuid4", lambda: fixed)
    args = prepare_args(root, "--input=finding=a", "--input=candidate=b")
    assert run(capsys, *args)[0] == 0
    state = root / ".harness/judge" / f"{fixed}.prepared.json"
    before = state.read_bytes()
    code, out, _ = run(capsys, *args)
    assert (code, out) == (1, None)
    assert state.read_bytes() == before


def test_a_symlinked_state_directory_is_refused(capsys, root, tmp_path_factory):
    """Guards O_NOFOLLOW on .harness/judge: a link never redirects the call state."""
    target = tmp_path_factory.mktemp("elsewhere")
    (root / ".harness").mkdir()
    (root / ".harness/judge").symlink_to(target)
    code, out, err = run(
        capsys, *prepare_args(root, "--input=finding=a", "--input=candidate=b")
    )
    assert (code, out) == (1, None)
    assert "harness: judge:" in err
    assert list(target.iterdir()) == []


def test_the_call_state_is_fsynced(capsys, root, monkeypatch):
    """Guards durability: the state is written whole, then fsynced, before prepare returns."""
    synced = []
    original = judge.os.fsync
    calls = []
    write_all = judge.emit.write_all
    monkeypatch.setattr(
        judge.emit,
        "write_all",
        lambda fd, data: calls.append("write_all") or write_all(fd, data),
    )
    monkeypatch.setattr(
        judge.os,
        "fsync",
        lambda fd: (
            calls.append("fsync") or synced.append(os.fstat(fd).st_ino) or original(fd)
        ),
    )
    code, request, _ = run(
        capsys, *prepare_args(root, "--input=finding=a", "--input=candidate=b")
    )
    assert code == 0
    state = root / ".harness/judge" / f"{request['call_id']}.prepared.json"
    assert synced == [state.stat().st_ino]
    assert calls == ["write_all", "fsync"]


@pytest.mark.parametrize(
    "args",
    [
        [
            "--provider",
            "haiku",
            "--samples",
            "duplicate,duplicate,duplicate",
            "--p",
            "1",
        ],
        [
            "--provider",
            "haiku",
            "--samples",
            "duplicate,duplicate,duplicate",
            "--label",
            "duplicate",
        ],
        ["--provider", "self", "--label", "duplicate", "--p", "0.99"],
        ["--provider", "s1", "--label", "duplicate", "--confidence", "0.99"],
        ["--provider", "haiku", "--label", "duplicate", "--confidence", "0.99"],
    ],
)
def test_record_rejects_a_passed_in_confidence(capsys, root, args):
    """Guards that a caller can never hand record a confidence: it is always computed."""
    call_id = prepare(capsys, root)
    code, out, _ = record(capsys, root, call_id, *args)
    assert (code, out) == (2, None)
    assert emitted(root) == []


def test_with_three_samples_only_unanimity_reaches_the_default_threshold(capsys, root):
    """Guards the haiku share: 3 samples give 1/3, 2/3 or 1, and only 1 is >= 0.85."""
    labels = ["failed", "passed", "inconclusive"]
    for combo in itertools.product(labels, repeat=3):
        label, share, tied = judge.majority(list(combo))
        counts = {lab: combo.count(lab) for lab in combo}
        assert share == max(counts.values()) / 3
        assert (share >= 0.85) == (len(counts) == 1)
        assert tied == (len(counts) == 3)
        assert label == max(combo, key=lambda lab: (counts[lab], -combo.index(lab)))


@pytest.mark.parametrize(
    ("samples", "label", "confidence", "escalate"),
    [
        ("distinct,distinct,distinct", "distinct", 1.0, None),
        ("distinct,duplicate,distinct", "distinct", 2 / 3, "low_confidence"),
        ("duplicate,distinct,distinct", "distinct", 2 / 3, "low_confidence"),
    ],
)
def test_haiku_records_the_majority_and_its_share(
    capsys, root, samples, label, confidence, escalate
):
    """Guards the haiku path end to end: majority label, share, samples, escalation."""
    call_id = prepare(capsys, root)
    code, out, _ = record(
        capsys,
        root,
        call_id,
        "--provider",
        "haiku",
        "--samples",
        samples,
        "--model",
        "haiku",
    )
    assert code == 0
    assert out == {
        "label": label,
        "confidence": confidence,
        "escalate": escalate is not None,
        "to": "agent" if escalate else None,
    }
    event = judged(root)
    assert (event["label"], event["samples"]) == (label, 3)
    assert event["confidence"] == confidence
    assert event.get("escalation_reason") == escalate


def test_a_haiku_tie_escalates_whatever_the_threshold(capsys, tmp_path):
    """Guards ties: no majority is never a decision, even with min_confidence 0."""
    root = consumer(tmp_path, "judge: {min_confidence: 0, haiku_samples: 3}\n")
    call_id = prepare(capsys, root, "gate_log.failed", log="x")
    code, out, _ = record(
        capsys,
        root,
        call_id,
        "--provider",
        "haiku",
        "--samples",
        "inconclusive,failed,passed",
    )
    assert code == 0
    assert out["label"] == "inconclusive"
    assert (out["escalate"], out["to"]) == (True, "agent")
    assert judged(root)["escalation_reason"] == "low_confidence"


@pytest.mark.parametrize(
    "samples",
    [
        "distinct,distinct",
        "distinct,distinct,distinct,distinct",
        "distinct,maybe,distinct",
        "distinct,,distinct",
    ],
)
def test_haiku_needs_exactly_haiku_samples_valid_labels(capsys, root, samples):
    """Guards the sample count (judge.haiku_samples) and that every sample is a label."""
    call_id = prepare(capsys, root)
    code, out, _ = record(
        capsys, root, call_id, "--provider", "haiku", "--samples", samples
    )
    assert (code, out) == (2, None)


@pytest.mark.parametrize(
    ("label", "p", "confidence"),
    [("duplicate", "0.9", 0.9), ("distinct", "0.2", 0.8), ("distinct", "0.9", 0.1)],
)
def test_s1_yes_no_confidence_is_p_yes_or_its_complement(
    capsys, root, label, p, confidence
):
    """Guards the s1 yes_no rule: p_yes for the first (yes) label, 1 - p_yes for the other."""
    call_id = prepare(capsys, root)
    code, out, _ = record(
        capsys,
        root,
        call_id,
        "--provider",
        "s1",
        "--label",
        label,
        "--p",
        p,
        "--model",
        "Clef",
    )
    assert code == 0
    assert out["confidence"] == pytest.approx(confidence)
    assert judged(root)["confidence"] == pytest.approx(confidence)


def test_self_carries_no_confidence(capsys, root):
    """Guards self: no confidence, model or samples in the output or the event."""
    call_id = prepare(capsys, root)
    code, out, _ = record(
        capsys, root, call_id, "--provider", "self", "--label", "duplicate"
    )
    assert code == 0
    assert out == {
        "label": "duplicate",
        "confidence": None,
        "escalate": False,
        "to": None,
    }
    event = judged(root)
    assert event["provider"] == "self"
    assert not {"confidence", "model", "samples"} & set(event)


@pytest.mark.parametrize(
    "args",
    [
        ["--provider", "self", "--label", "duplicate", "--model", "clef"],
        ["--provider", "self", "--label", "duplicate", "--provider-call-id", "a1"],
        ["--provider", "s1", "--label", "duplicate"],
        ["--provider", "s1", "--label", "duplicate", "--p", "1.5"],
        ["--provider", "s1", "--label", "duplicate", "--p", "nan"],
        ["--provider", "s1", "--samples", "duplicate"],
        ["--provider", "s1", "--label", "maybe", "--p", "0.9"],
        [
            "--provider",
            "s1",
            "--label",
            "duplicate",
            "--p",
            "0.9",
            "--model",
            "Clef v2",
        ],
        [
            "--provider",
            "s1",
            "--label",
            "duplicate",
            "--p",
            "0.9",
            "--provider-call-id",
            "a/b",
        ],
        ["--provider", "gpt", "--label", "duplicate"],
    ],
)
def test_record_fails_closed_on_bad_input(capsys, root, args):
    """Guards record's argument rules per provider, label membership and id patterns."""
    call_id = prepare(capsys, root)
    code, out, _ = record(capsys, root, call_id, *args)
    assert (code, out) == (2, None)
    assert emitted(root) == []


@pytest.mark.parametrize(
    ("kind", "inputs", "args", "to", "reason"),
    [
        # 1. owner_only wins over a low confidence.
        (
            "owner_question.derivable",
            {"question": "q", "principles": "p"},
            ["--provider", "s1", "--label", "not_derivable", "--p", "0.6"],
            "owner",
            "owner_only",
        ),
        # 2. high_stakes wins over a high confidence.
        (
            "gate_log.failed",
            {"log": "l"},
            ["--provider", "s1", "--label", "passed", "--p", "0.99"],
            "agent",
            "high_stakes",
        ),
        # 2. high_stakes still applies to self.
        (
            "gate_log.failed",
            {"log": "l"},
            ["--provider", "self", "--label", "passed"],
            "agent",
            "high_stakes",
        ),
        # 3. the type's own min_confidence (0.95) beats judge.min_confidence.
        (
            "message.asks_owner",
            {"message": "m"},
            ["--provider", "s1", "--label", "asks", "--p", "0.9"],
            "agent",
            "low_confidence",
        ),
        (
            "message.asks_owner",
            {"message": "m"},
            ["--provider", "s1", "--label", "asks", "--p", "0.95"],
            None,
            None,
        ),
        (
            "gate_log.failed",
            {"log": "l"},
            ["--provider", "s1", "--label", "failed", "--p", "0.84"],
            "agent",
            "low_confidence",
        ),
        (
            "gate_log.failed",
            {"log": "l"},
            ["--provider", "s1", "--label", "failed", "--p", "0.85"],
            None,
            None,
        ),
    ],
)
def test_escalation_applies_owner_only_then_stakes_then_confidence(  # noqa: PLR0913
    capsys, root, kind, inputs, args, to, reason
):
    """Guards ADR §4's escalation order and the threshold boundary (< escalates, = passes)."""
    call_id = prepare(capsys, root, kind, **inputs)
    code, out, _ = record(capsys, root, call_id, *args)
    assert code == 0
    assert (out["escalate"], out["to"]) == (to is not None, to)
    event = judged(root)
    assert event["escalated"] is (to is not None)
    assert event.get("escalation_reason") == reason


def test_owner_only_outranks_high_stakes_for_a_label_in_both():
    """Guards step order 1 before 2: no shipped type has such a label, so build one."""
    jtype = judge.JudgmentType(
        type="x.y", use_case="x", kind="yes_no", inputs={"a": 1},
        labels={"yes": "y", "no": "n"}, prompt="${a} ${labels}",
        high_stakes=("yes",), owner_only=("yes",), min_confidence=None,
    )  # fmt: skip
    assert judge.escalation_reason(jtype, "yes", 0.1, 0.85) == "owner_only"
    assert judge.escalation_reason(jtype, "no", 0.1, 0.85) == "low_confidence"


def test_triage_floor_labels_escalate_as_high_stakes(capsys, root):
    """Guards the derived high_stakes of triage: a floor concern never files on a cheap call."""
    call_id = prepare(capsys, root, "triage.concern_urgency", finding="f")
    code, out, _ = record(
        capsys,
        root,
        call_id,
        "--provider",
        "s1",
        "--label",
        "security_privacy/next",
        "--p",
        "0.99",
    )
    assert (code, out["to"]) == (0, "agent")
    assert judged(root)["escalation_reason"] == "high_stakes"


def test_a_consumer_overrides_min_confidence_per_type(capsys, tmp_path):
    """Guards judge.types.<type>.min_confidence over the type's own 0.95."""
    root = consumer(
        tmp_path, "judge: {types: {message.asks_owner: {min_confidence: 0.8}}}\n"
    )
    call_id = prepare(capsys, root, "message.asks_owner", message="m")
    code, out, _ = record(
        capsys, root, call_id, "--provider", "s1", "--label", "asks", "--p", "0.9"
    )
    assert (code, out["escalate"]) == (0, False)


def test_record_refuses_a_provider_other_than_the_pinned_one(capsys, tmp_path):
    """Guards that a pinned judge.provider is a statement, not a preference."""
    root = consumer(tmp_path, "judge: {provider: s1}\n")
    call_id = prepare(capsys, root)
    code, out, err = record(
        capsys, root, call_id, "--provider", "self", "--label", "duplicate"
    )
    assert (code, out) == (2, None)
    assert "judge.provider pins s1" in err


def test_record_emits_an_event_that_decodes(capsys, root):
    """Guards the harness.judge event: every §4 attribute, validated by events.decode."""
    call_id = prepare(capsys, root)
    code, _, _ = record(
        capsys,
        root,
        call_id,
        "--provider",
        "s1",
        "--label",
        "duplicate",
        "--p",
        "0.9",
        "--model",
        "Clef",
        "--provider-call-id",
        "s1-call_42",
    )
    assert code == 0
    line = (root / ".harness/events.jsonl").read_text().splitlines()[0]
    doc = events.decode(json.loads(line))
    rec = doc["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
    assert rec["eventName"] == "harness.judge"
    event = judged(root)
    latency = event.pop("latency_ms")
    assert latency >= 0
    assert event == {
        "type": "findings.dedupe",
        "use_case": "findings-dedupe",
        "provider": "s1",
        "model": "clef",
        "call_id": call_id,
        "provider_call_id": "s1-call_42",
        "confidence": 0.9,
        "label": "duplicate",
        "escalated": False,
    }


@pytest.mark.parametrize(
    ("given", "stored"),
    [("Clef", "clef"), ("KEV", "kev"), ("claude-haiku-4.5", "claude-haiku-4.5")],
)
def test_record_lowercases_the_model_name(capsys, root, given, stored):
    """Guards the model-casing decision: System One names are capitalised, events are not."""
    call_id = prepare(capsys, root)
    record(
        capsys,
        root,
        call_id,
        "--provider",
        "s1",
        "--label",
        "duplicate",
        "--p",
        "0.9",
        "--model",
        given,
    )
    assert judged(root)["model"] == stored


def test_a_call_is_recorded_once_and_only_after_prepare(capsys, root):
    """Guards double recording and call_ids prepare never issued."""
    call_id = prepare(capsys, root)
    args = ("--provider", "self", "--label", "duplicate")
    assert record(capsys, root, call_id, *args)[0] == 0
    code, _, err = record(capsys, root, call_id, *args)
    assert code == 2
    assert "already recorded" in err
    code, _, err = record(capsys, root, "0" * 8 + "-0000-4000-8000-" + "0" * 12, *args)
    assert code == 2
    assert "was not prepared" in err
    code, _, _ = record(capsys, root, "../../etc", *args)
    assert code == 2
    assert len(emitted(root)) == 1


def test_telemetry_never_gates_record(capsys, root):
    """Guards that a stamp failure (no manifest) still returns the decision, with a warning."""
    call_id = prepare(capsys, root)
    (root / ".vig-os").unlink()
    code, out, err = record(
        capsys, root, call_id, "--provider", "self", "--label", "distinct"
    )
    assert (code, out["label"]) == (0, "distinct")
    assert "harness: warning:" in err
    assert emitted(root) == []


@pytest.mark.parametrize("verdict", ["right", "wrong", "unsure"])
def test_verdict_reads_the_recorded_outcome(capsys, root, verdict):
    """Guards verdict: it reports the recorded call and emits harness.judge.verdict."""
    call_id = prepare(capsys, root, "gate_log.failed", log="l")
    record(capsys, root, call_id, "--provider", "self", "--label", "inconclusive")
    code, out, _ = run(capsys, "verdict", call_id, verdict, "--root", str(root))
    assert code == 0
    assert out == {
        "call_id": call_id,
        "type": "gate_log.failed",
        "label": "inconclusive",
        "verdict": verdict,
    }
    (name, attrs) = emitted(root)[-1]
    assert name == "harness.judge.verdict"
    assert attrs == {
        "call_id": {"stringValue": call_id},
        "verdict": {"stringValue": verdict},
    }


def test_verdict_needs_a_recorded_call(capsys, root):
    """Guards verdicts on prepared-but-unrecorded and unknown calls, and bad values."""
    call_id = prepare(capsys, root)
    code, out, err = run(capsys, "verdict", call_id, "right", "--root", str(root))
    assert (code, out) == (2, None)
    assert "was not recorded" in err
    code, out, _ = run(capsys, "verdict", call_id, "maybe", "--root", str(root))
    assert (code, out) == (2, None)
    assert emitted(root) == []


def test_a_torn_call_state_is_a_hard_error(capsys, root):
    """Guards record against a torn state file: an I/O error (exit 1), never "not prepared"."""
    call_id = prepare(capsys, root)
    (root / ".harness/judge" / f"{call_id}.prepared.json").write_text('{"type": "fin')
    code, out, err = record(
        capsys, root, call_id, "--provider", "self", "--label", "duplicate"
    )
    assert (code, out) == (1, None)
    assert "not valid JSON" in err
    assert emitted(root) == []


def test_a_repeated_input_name_is_an_error_naming_it():
    """Guards --input: a repeated name is refused by name, never silently overwritten."""
    with pytest.raises(judge.JudgeError) as error:
        judge.parse_inputs(["finding=a", "candidate=b", "finding=c"])
    assert error.value.errors == ["input 'finding' given twice"]


def test_verdict_reads_its_own_call(capsys, root):
    """Guards verdict against reading another call's state: each call keeps its own."""
    first = prepare(capsys, root)
    record(capsys, root, first, "--provider", "self", "--label", "distinct")
    second = prepare(capsys, root, "gate_log.failed", log="l")
    record(capsys, root, second, "--provider", "self", "--label", "inconclusive")
    for call_id, kind, label in (
        (second, "gate_log.failed", "inconclusive"),
        (first, "findings.dedupe", "distinct"),
    ):
        code, out, _ = run(capsys, "verdict", call_id, "wrong", "--root", str(root))
        assert code == 0
        assert (out["call_id"], out["type"], out["label"]) == (call_id, kind, label)
        name, attrs = emitted(root)[-1]
        assert name == "harness.judge.verdict"
        assert attrs["call_id"] == {"stringValue": call_id}


def _state(root: Path, call_id: str, stage: str) -> Path:
    return root / ".harness/judge" / f"{call_id}.{stage}.json"


WRONG_SHAPES = {
    "prepared": [
        "{}",
        "[]",
        '"text"',
        '{"type": "no.such_type", "prepared_ns": 1}',
        '{"type": "findings.dedupe"}',
        '{"type": "findings.dedupe", "prepared_ns": "1"}',
        '{"type": "findings.dedupe", "prepared_ns": true}',
        '{"type": "findings.dedupe", "prepared_ns": 1, "extra": 1}',
    ],
    "recorded": [
        "{}",
        "[]",
        '{"type": "no.such_type", "label": "duplicate"}',
        '{"type": "findings.dedupe"}',
        '{"type": "findings.dedupe", "label": 3}',
    ],
}


@pytest.mark.parametrize("content", WRONG_SHAPES["prepared"])
def test_record_fails_closed_on_a_wrong_shaped_prepared_state(capsys, root, content):
    """Guards record: valid JSON of the wrong shape is an error (exit 1), never a crash."""
    call_id = prepare(capsys, root)
    _state(root, call_id, "prepared").write_text(content)
    code, out, err = record(
        capsys, root, call_id, "--provider", "self", "--label", "duplicate"
    )
    assert (code, out) == (1, None)
    assert f"{call_id}.prepared.json" in err
    assert emitted(root) == []


@pytest.mark.parametrize("content", WRONG_SHAPES["recorded"])
def test_verdict_fails_closed_on_a_wrong_shaped_recorded_state(capsys, root, content):
    """Guards verdict: valid JSON of the wrong shape is an error (exit 1), never a crash."""
    call_id = prepare(capsys, root)
    record(capsys, root, call_id, "--provider", "self", "--label", "duplicate")
    _state(root, call_id, "recorded").write_text(content)
    code, out, err = run(capsys, "verdict", call_id, "right", "--root", str(root))
    assert (code, out) == (1, None)
    assert f"{call_id}.recorded.json" in err
    assert [name for name, _ in emitted(root)] == ["harness.judge"]


def test_a_fifo_call_state_is_refused_without_blocking(capsys, root):
    """Guards _read_state's O_NONBLOCK and regular-file check: a FIFO never hangs record.

    A helper thread opens the FIFO for writing while the test runs. That open
    only succeeds while a reader holds the FIFO open, which a non-blocking
    reader does for microseconds; a reader blocked in open() is released by it,
    so a regression fails the assertion instead of hanging the suite.
    """
    call_id = prepare(capsys, root)
    state = _state(root, call_id, "prepared")
    state.unlink()
    os.mkfifo(state)
    done, released = threading.Event(), []

    def release_a_blocked_reader() -> None:
        while not done.wait(0.2):
            with contextlib.suppress(OSError):  # no reader yet: ENXIO
                os.close(os.open(state, os.O_WRONLY | os.O_NONBLOCK))
                released.append(True)

    helper = threading.Thread(target=release_a_blocked_reader, daemon=True)
    helper.start()
    try:
        code, out, err = record(
            capsys, root, call_id, "--provider", "self", "--label", "duplicate"
        )
    finally:
        done.set()
        helper.join()
    assert (code, out) == (1, None)
    assert "not a regular file" in err
    assert released == [], "record blocked in open() on the FIFO"
