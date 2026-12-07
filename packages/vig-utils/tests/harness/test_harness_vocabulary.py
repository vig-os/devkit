"""Tracking vocabulary tests: defaults, `add`, roles and severity urgency (§2, §5)."""

from __future__ import annotations

import textwrap

import pytest
import yaml
from vig_utils.harness.contract import ConfigError, validate_harness

MINIMAL = "contract: 1\nversion: 1.0.0\n"


def doc(extra: str):
    return yaml.safe_load(MINIMAL + textwrap.dedent(extra))


def vocabulary(extra: str = ""):
    return validate_harness(doc(extra)).vocabulary


def rejection(extra: str) -> str:
    with pytest.raises(ConfigError) as caught:
        validate_harness(doc(extra))
    return "\n".join(caught.value.errors)


def test_contract_1_default_vocabulary():
    vocab = vocabulary()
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


def test_added_names_and_roles_extend_the_defaults():
    vocab = vocabulary(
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


def test_severity_urgency_follows_section_5():
    vocab = vocabulary(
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
def test_vocabulary_rejections(extra: str, expected: str):
    assert expected in rejection(extra)


def test_severities_order_by_urgency_with_derived_between_backlog_and_next():
    """Kills: an added severity sorting by declaration instead of by its urgency.

    The #2121 ruling: backlog < derived < next < attached < blocking, and an added
    severity sorts after the defaults of the same urgency.
    """
    vocab = vocabulary(
        """\
        triage: {urgency: [critical, blocking, attached, next, backlog]}
        tracking:
          vocabulary:
            severities: {add: [{name: urgent, urgency: critical},
                               {name: severe, urgency: blocking},
                               {name: soon, urgency: next},
                               {name: minor, urgency: derived},
                               {name: someday, urgency: backlog}]}
        """,
    )
    assert vocab.ordered_severities() == (
        *("someday", "deferred", "minor", "soon", "attached"),
        *("blocking", "severe", "urgent"),
    )
    assert vocab.meets("next", "next")
    assert vocab.meets("attached", "next")
    assert not vocab.meets("backlog", "next")


def test_reserved_urgencies_keep_their_relative_order():
    """Kills: a triage.urgency that reorders the reserved four, breaking the floor."""
    assert (
        "triage.urgency must list blocking, attached, next, backlog in that order"
        in rejection("triage: {urgency: [blocking, next, attached, backlog]}\n")
    )


def test_derived_sits_directly_below_next_when_urgencies_are_added_around_it():
    """Kills: ``derived`` placed above ``backlog`` instead of directly below ``next``.

    An urgency a consumer adds between ``next`` and ``backlog`` stays below
    ``derived``.
    """
    vocab = vocabulary(
        """\
        triage: {urgency: [blocking, attached, next, soon, backlog]}
        tracking:
          vocabulary:
            severities: {add: [{name: later, urgency: soon}]}
        """,
    )
    assert vocab.ordered_severities() == ("later", "deferred", "attached", "blocking")
    assert vocab.meets("next", "soon")
    assert not vocab.meets("soon", "next")
