"""The fast-judge adapter: judgment types and ``prepare`` (ADR-harness §4).

Every test drives the ``harness judge`` command against a synthetic consumer,
so the CLI wiring is covered with the decision core. The oracles are the ADR's
§4 tables, written out here.
"""

from __future__ import annotations

import copy
import json
import os
import re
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


def test_an_input_file_is_sized_before_it_is_read(capsys, root, monkeypatch):
    """Guards the stat check: a file over 4 bytes per allowed character is never read."""
    big = root / "big.txt"
    big.write_text("x" * (4 * 4000 + 1))
    read = []
    original = judge.Path.read_text
    monkeypatch.setattr(
        judge.Path,
        "read_text",
        lambda self, *args, **kw: read.append(self) or original(self, *args, **kw),
    )
    code, out, err = run(
        capsys, *prepare_args(root, f"--input=finding=@{big}", "--input=candidate=y")
    )
    assert (code, out) == (2, None)
    assert "16001 bytes" in err
    assert big not in read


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
    """Guards durability: the state file is fsynced before prepare reports its call_id."""
    synced = []
    original = judge.os.fsync
    monkeypatch.setattr(
        judge.os, "fsync", lambda fd: synced.append(os.fstat(fd).st_ino) or original(fd)
    )
    code, request, _ = run(
        capsys, *prepare_args(root, "--input=finding=a", "--input=candidate=b")
    )
    assert code == 0
    state = root / ".harness/judge" / f"{request['call_id']}.prepared.json"
    assert synced == [state.stat().st_ino]
