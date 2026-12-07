"""Tracking vocabulary tests: defaults, `add`, roles and severity urgency (§2, §5)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from harness_fixtures import write_repo
from vig_utils.harness.config import ConfigError, load_config
from vig_utils.harness.source import WorkTree

if TYPE_CHECKING:
    from pathlib import Path


def vocabulary(root: Path, extra: str = ""):
    write_repo(root, harness_extra=extra)
    return load_config(WorkTree(root)).vocabulary


def rejection(root: Path, extra: str) -> str:
    write_repo(root, harness_extra=extra)
    with pytest.raises(ConfigError) as caught:
        load_config(WorkTree(root))
    return "\n".join(caught.value.errors)


def test_contract_1_default_vocabulary(tmp_path: Path):
    vocab = vocabulary(tmp_path)
    assert vocab.names("kinds") == (
        *("need", "requirement", "decision", "spike", "story"),
        *("feature", "gap", "bug", "guardrail"),
    )
    assert vocab.names("statuses") == (
        *("idea", "evidence", "decided", "in-progress", "done", "rejected"),
    )
    assert vocab.names("severities") == ("deferred", "attached", "blocking")
    assert vocab.names("methods") == ("test", "analysis", "inspection", "demonstration")
    assert vocab.edge_kinds == frozenset({"gap", "bug"})
    assert vocab.closed_statuses == frozenset({"done", "rejected"})
    assert vocab.default_severity == "deferred"


def test_added_names_and_roles_extend_the_defaults(tmp_path: Path):
    vocab = vocabulary(
        tmp_path,
        """\
        tracking:
          vocabulary:
            kinds: {add: [chore, {name: incident, role: edge}]}
            statuses: {add: [{name: wontfix, role: closed}, blocked]}
            methods: {add: [review]}
        """,
    )
    assert vocab.names("kinds")[-2:] == ("chore", "incident")
    assert vocab.edge_kinds == frozenset({"gap", "bug", "incident"})
    assert vocab.closed_statuses == frozenset({"done", "rejected", "wontfix"})
    assert vocab.names("methods")[-1] == "review"


def test_severity_urgency_follows_section_5(tmp_path: Path):
    vocab = vocabulary(
        tmp_path,
        """\
        tracking:
          vocabulary:
            severities: {add: [{name: critical, urgency: blocking},
                               {name: minor, urgency: derived}]}
        """,
    )
    assert vocab.urgency("deferred", backlog_milestone=False) == "next"
    assert vocab.urgency("deferred", backlog_milestone=True) == "backlog"
    assert vocab.urgency("minor", backlog_milestone=True) == "backlog"
    assert vocab.urgency("attached", backlog_milestone=True) == "attached"
    assert vocab.urgency("blocking", backlog_milestone=False) == "blocking"
    assert vocab.urgency("critical", backlog_milestone=True) == "blocking"
    with pytest.raises(KeyError):
        vocab.urgency("unknown", backlog_milestone=False)


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        (
            "tracking: {vocabulary: {kinds: {remove: [bug]}}}\n",
            "contract 1 cannot remove or rename a default name",
        ),
        (
            "tracking: {vocabulary: {statuses: {rename: {done: shipped}}}}\n",
            "contract 1 cannot remove or rename a default name",
        ),
        (
            "tracking: {vocabulary: {kinds: {add: [{name: bug}]}}}\n",
            "tracking.vocabulary.kinds.add: 'bug' is already in the vocabulary",
        ),
        (
            "tracking: {vocabulary: {methods: {add: [review, review]}}}\n",
            "tracking.vocabulary.methods.add: 'review' is already in the vocabulary",
        ),
        (
            "tracking: {vocabulary: {severities: {add: [{name: deferred, "
            "urgency: blocking}]}}}\n",
            "'deferred' is already in the vocabulary",
        ),
        ("tracking: {vocabulary: {kinds: {add: [{name: x, role: closed}]}}}\n", "edge"),
        ("tracking: {vocabulary: {methods: {add: [{name: x, role: edge}]}}}\n", "role"),
        ("tracking: {vocabulary: {severities: {add: [critical]}}}\n", "not of type"),
        (
            "tracking: {vocabulary: {severities: {add: [{name: critical}]}}}\n",
            "'urgency' is a required property",
        ),
        (
            "tracking: {vocabulary: {severities: {add: [{name: c, urgency: soon}]}}}\n",
            "severity 'c' urgency 'soon' is not in triage.urgency or 'derived'",
        ),
        ("tracking: {vocabulary: {kinds: {add: [Bad Name]}}}\n", "does not match"),
        (
            "triage: {urgency: [blocking, attached, next]}\n",
            "triage.urgency must contain 'backlog'",
        ),
        (
            "triage: {concerns: [correctness]}\n",
            "triage.floor: concern 'security_privacy' is not in triage.concerns",
        ),
        (
            "triage: {floor: {correctness: soon}}\n",
            "triage.floor: urgency 'soon' is not in triage.urgency",
        ),
    ],
)
def test_vocabulary_rejections(tmp_path: Path, extra: str, expected: str):
    assert expected in rejection(tmp_path, extra)
