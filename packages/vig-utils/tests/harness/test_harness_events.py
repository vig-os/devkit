"""Event schema 1: OTLP/JSON Lines log records, closed and typed (ADR-harness §3, §4)."""

from __future__ import annotations

import copy
import re

import pytest
from vig_utils.harness import events
from vig_utils.harness.contract import schema
from vig_utils.harness.errors import EventError

SHA = "0123456789abcdef0123456789abcdef01234567"
SHA256 = "89abcdef" * 8
CALL_ID = "123e4567-e89b-42d3-a456-426614174000"


def s(value):
    return {"stringValue": value}


def i(value):
    return {"intValue": str(value)}


def d(value):
    return {"doubleValue": value}


def b(value):
    return {"boolValue": value}


def kvs(mapping):
    return [{"key": key, "value": value} for key, value in mapping.items()]


def kvl(mapping):
    return {"kvlistValue": {"values": kvs(mapping)}}


def arr(*values):
    return {"arrayValue": {"values": list(values)}}


RESOURCE = {
    "service.name": s("vigos-harness"),
    "repo": s("owner/name"),
    "harness.version": s("1.4.0"),
    "harness.files_hash": s(f"sha256:{SHA256}"),
    "harness.contract": s("1"),
    "devkit.version": s("2.0.0"),
    "role": s("lead"),
    "lane": s("lane-a"),
}

# One valid record per event type; every optional attribute is present at least once.
FIXTURES = {
    "harness.prcheck": {
        "pr": i(42),
        "head_sha": s(SHA),
        "outcome": s("fail"),
        "failures": kvl({"scope": i(1), "size_cap": i(2)}),
        "changed_files": i(7),
        "counted_lines": i(312),
        "implements": i(2),
        "cross_scope": i(1),
        "new_edge_items": i(0),
        "duration_ms": i(1500),
    },
    "harness.refcheck": {
        "outcome": s("fail"),
        "failures": kvl({"R1": i(1), "R10": i(2)}),
        "rules_enabled": arr(s("R1"), s("R2"), s("R10")),
        "files_checked": i(40),
        "duration_ms": i(800),
    },
    "harness.ci_local": {
        "pr": i(42),
        "head_sha": s(SHA256),
        "outcome": s("pass"),
        "steps": kvl(
            {
                "lint": kvl({"outcome": s("pass"), "duration_ms": i(1200)}),
                "harness-check": kvl({"outcome": s("pass"), "duration_ms": i(90)}),
            }
        ),
        "duration_ms": i(5000),
    },
    "harness.land": {
        "pr": i(42),
        "head_sha": s(SHA),
        "merge_sha": s(SHA[::-1]),
        "outcome": s("merged"),
        "base": s("dev"),
        "gate_wait_ms": i(81234),
    },
    "harness.deliver": {
        "sha": s(SHA),
        "outcome": s("green"),
        "exit_code": i(0),
        "duration_ms": i(30000),
        "report": kvl({"artifacts": i(3), "drift_ratio": d(0.25), "delta": i(-4)}),
    },
    "harness.triage": {
        "round": i(2),
        "findings_in": i(9),
        "deduped": i(3),
        "filed": i(4),
        "notes": i(2),
        "cells": kvl({"security_privacy/next": i(1), "correctness/backlog": i(3)}),
        "floor_held": b(True),
    },
    "harness.judge": {
        "type": s("gate_log.failed"),
        "use_case": s("gate-log-failed"),
        "provider": s("haiku"),
        "model": s("haiku"),
        "call_id": s(CALL_ID),
        "provider_call_id": s("req_01ABC-x"),
        "latency_ms": i(900),
        "confidence": d(1.0),
        "samples": i(3),
        "label": s("failed"),
        "escalated": b(True),
        "escalation_reason": s("high_stakes"),
    },
    "harness.judge.verdict": {"call_id": s(CALL_ID), "verdict": s("right")},
    "context.prefix_changed": {
        "merge_sha": s(SHA),
        "pr": i(42),
        "files": kvl(
            {
                "AGENTS.md": kvl({"bytes_before": i(4096), "bytes_after": i(4200)}),
                "docs/skills/list.md": kvl({"bytes_before": i(0), "bytes_after": i(9)}),
            }
        ),
        "root_changed": b(True),
        "approved": b(False),
    },
}


def line(event: str, attrs: dict | None = None, resource: dict | None = None) -> dict:
    """One OTLP/JSON LogsData line as the emitter writes it (§3)."""
    record = {
        "timeUnixNano": "1796551200000000000",
        "observedTimeUnixNano": "1796551200000000000",
        "severityNumber": 9,
        "severityText": "INFO",
        "eventName": event,
        "attributes": kvs(FIXTURES[event] if attrs is None else attrs),
    }
    return {
        "resourceLogs": [
            {
                "resource": {"attributes": kvs(resource or RESOURCE)},
                "scopeLogs": [
                    {
                        "scope": {"name": "vig_utils.harness", "version": "1"},
                        "logRecords": [record],
                    }
                ],
            }
        ]
    }


def changed(event: str, **attrs) -> dict:
    """The fixture of ``event`` with attributes replaced; None removes one."""
    merged = {**FIXTURES[event], **attrs}
    return line(
        event, {key: value for key, value in merged.items() if value is not None}
    )


def record_of(doc: dict) -> dict:
    return doc["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]


def rejected(doc) -> str:
    with pytest.raises(EventError) as caught:
        events.validate(doc)
    return "\n".join(caught.value.errors)


ATTRS = "$.resourceLogs[0].scopeLogs[0].logRecords[0].attributes"


def forbidden(errors: str) -> list[str]:
    """Attributes rejected because the record's other attributes rule them out."""
    pattern = rf"^{re.escape(ATTRS)}\.(\w+): .* should not be valid under \{{\}}$"
    return re.findall(pattern, errors, re.MULTILINE)


def test_every_event_name_has_a_fixture():
    assert set(FIXTURES) == set(events.EVENT_NAMES)
    assert (
        tuple(schema("events", 1)["$defs"]["record"]["properties"]["eventName"]["enum"])
        == events.EVENT_NAMES
    )


@pytest.mark.parametrize("event", FIXTURES)
def test_one_valid_record_per_event_type_passes(event: str):
    decoded = events.validate(line(event))
    attributes = record_of(decoded)["attributes"]
    assert set(attributes) == set(FIXTURES[event])


def test_decoding_turns_kvlists_into_objects_and_int_strings_into_ints():
    record = record_of(events.validate(line("harness.ci_local")))
    assert record["attributes"]["pr"] == {"intValue": 42}
    assert record["attributes"]["steps"]["kvlistValue"]["lint"] == {
        "kvlistValue": {
            "outcome": {"stringValue": "pass"},
            "duration_ms": {"intValue": 1200},
        }
    }
    refcheck = record_of(events.validate(line("harness.refcheck")))["attributes"]
    assert refcheck["rules_enabled"]["arrayValue"][2] == {"stringValue": "R10"}


@pytest.mark.parametrize("event", FIXTURES)
def test_every_event_rejects_an_unknown_attribute(event: str):
    errors = rejected(changed(event, title=s("fix the thing")))
    assert (
        f"{ATTRS}: Additional properties are not allowed ('title' was unexpected)"
        in errors
    )


def test_the_envelope_is_closed_at_every_level():
    doc = line("harness.land")
    record_of(doc)["body"] = {"stringValue": "free text"}
    assert "logRecords[0]: Unevaluated properties are not allowed ('body'" in rejected(
        doc
    )

    doc = line("harness.land")
    doc["resourceLogs"][0]["scopeLogs"][0]["scope"]["attributes"] = []
    assert "scope: Additional properties are not allowed ('attributes'" in rejected(doc)

    doc = line("harness.land")
    doc["resourceLogs"].append(copy.deepcopy(doc["resourceLogs"][0]))
    assert "$.resourceLogs: [" in rejected(doc)

    doc = line("harness.land")
    record_of(doc)["eventName"] = "harness.other"
    assert "'harness.other' is not one of" in rejected(doc)

    doc = line("harness.land", resource={**RESOURCE, "host.name": s("box")})
    assert (
        "resource.attributes: Additional properties are not allowed ('host.name'"
        in rejected(doc)
    )


@pytest.mark.parametrize(
    ("doc", "where"),
    [
        (lambda: changed("harness.land", head_sha=s(SHA.upper())), "head_sha"),
        (lambda: changed("harness.land", head_sha=s(SHA[:39])), "head_sha"),
        (lambda: changed("harness.land", base=s("feature/2119-x")), "base"),
        (
            lambda: changed(
                "harness.ci_local",
                steps=kvl({"Lint": kvl({"outcome": s("pass"), "duration_ms": i(1)})}),
            ),
            "steps",
        ),
        (
            lambda: changed(
                "harness.ci_local",
                steps=kvl(
                    {
                        "lint": kvl(
                            {"outcome": s("pass"), "duration_ms": i(1), "log": s("x")}
                        )
                    }
                ),
            ),
            "steps",
        ),
        (lambda: changed("harness.prcheck", failures=kvl({"R1": i(1)})), "failures"),
        (
            lambda: changed("harness.refcheck", failures=kvl({"scope": i(1)})),
            "failures",
        ),
        (
            lambda: changed("harness.refcheck", rules_enabled=arr(s("R11"))),
            "rules_enabled",
        ),
        (
            lambda: changed("harness.refcheck", rules_enabled=arr(s("R1"), s("R1"))),
            "rules_enabled",
        ),
        (lambda: changed("harness.triage", cells=kvl({"correctness": i(1)})), "cells"),
        (
            lambda: changed("harness.triage", notes=s("remember the flaky test")),
            "notes",
        ),
        (lambda: changed("harness.judge", model=s("Claude-Haiku")), "model"),
        (
            lambda: changed("harness.judge", provider_call_id=s("x" * 65)),
            "provider_call_id",
        ),
        (lambda: changed("harness.judge", type=s("my.own_type")), "type"),
        (
            lambda: changed("harness.judge", label=s("Failed because the log said so")),
            "label",
        ),
        (lambda: changed("harness.judge", samples=arr(s("failed"))), "samples"),
        (lambda: changed("harness.judge", confidence=d(1.5)), "confidence"),
        (
            lambda: changed(
                "context.prefix_changed",
                files=kvl(
                    {"/etc/passwd": kvl({"bytes_before": i(1), "bytes_after": i(2)})}
                ),
            ),
            "files",
        ),
        (
            lambda: changed(
                "context.prefix_changed",
                files=kvl(
                    {
                        "/".join(["d"] * 17): kvl(
                            {"bytes_before": i(1), "bytes_after": i(2)}
                        )
                    }
                ),
            ),
            "files",
        ),
        (
            lambda: changed(
                "context.prefix_changed",
                files=kvl(
                    {"a" * 256: kvl({"bytes_before": i(1), "bytes_after": i(2)})}
                ),
            ),
            "files",
        ),
        (lambda: changed("context.prefix_changed", files=kvl({})), "files"),
        (lambda: changed("harness.deliver", exit_code=s("0")), "exit_code"),
        (
            lambda: line(
                "harness.land", resource={**RESOURCE, "repo": s("owner/name/extra")}
            ),
            "repo",
        ),
        (
            lambda: line("harness.land", resource={**RESOURCE, "lane": s("Lane A")}),
            "lane",
        ),
        (
            lambda: line("harness.land", resource={**RESOURCE, "role": s("intern")}),
            "role",
        ),
        (
            lambda: line(
                "harness.land",
                resource={**RESOURCE, "harness.files_hash": s("sha1:abc")},
            ),
            "harness.files_hash",
        ),
    ],
)
def test_pattern_enum_and_type_rejections(doc, where: str):
    assert f".{where}" in rejected(doc())


def test_a_lane_or_role_outside_the_closed_set_is_recorded_as_unknown():
    resource = {**RESOURCE, "role": s("unknown"), "lane": s("unknown")}
    events.validate(line("harness.land", resource=resource))


def test_the_judge_self_event_carries_no_confidence():
    self_attrs = {
        **FIXTURES["harness.judge"],
        "provider": s("self"),
        "escalated": b(False),
    }
    for key in (
        "confidence",
        "samples",
        "model",
        "escalation_reason",
        "provider_call_id",
    ):
        del self_attrs[key]
    events.validate(line("harness.judge", self_attrs))
    errors = rejected(line("harness.judge", {**self_attrs, "confidence": d(0.9)}))
    assert forbidden(errors) == ["confidence"]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (None, "None is not of type 'object'"),
        ({"doubleValue": None}, "None is not of type 'number'"),
    ],
)
def test_a_null_confidence_is_rejected(value, message: str):
    # Not changed(): its None means "remove the attribute".
    errors = rejected(
        line("harness.judge", {**FIXTURES["harness.judge"], "confidence": value})
    )
    assert f"{ATTRS}.confidence" in errors
    assert message in errors


def test_calibrated_providers_require_a_confidence():
    assert "'confidence' is a required property" in rejected(
        changed("harness.judge", confidence=None)
    )
    s1 = changed("harness.judge", provider=s("s1"), samples=None, model=s("clef"))
    events.validate(s1)
    assert forbidden(
        rejected(changed("harness.judge", provider=s("s1"), model=s("clef")))
    ) == ["samples"]


@pytest.mark.parametrize(
    "call_id",
    [
        "123e4567-e89b-12d3-a456-426614174000",  # version 1
        "123e4567-e89b-42d3-c456-426614174000",  # variant outside 8-b
        "123E4567-E89B-42D3-A456-426614174000",  # upper case
        "123e4567e89b42d3a456426614174000",  # no hyphens
        "123e4567-e89b-42d3-a456-4266141740000",  # too long
    ],
)
def test_call_id_must_be_a_uuid_v4(call_id: str):
    assert f"{ATTRS}.call_id" in rejected(changed("harness.judge", call_id=s(call_id)))
    assert f"{ATTRS}.call_id" in rejected(
        line("harness.judge.verdict", {"call_id": s(call_id), "verdict": s("right")})
    )


def test_escalation_reason_is_present_exactly_when_escalated():
    assert "'escalation_reason' is a required property" in rejected(
        changed("harness.judge", escalation_reason=None)
    )
    assert forbidden(rejected(changed("harness.judge", escalated=b(False)))) == [
        "escalation_reason"
    ]


def test_report_keys_follow_the_pattern_and_are_capped_at_32():
    full = {f"k{n}": i(n) for n in range(32)}
    events.validate(changed("harness.deliver", report=kvl(full)))
    over = rejected(changed("harness.deliver", report=kvl({**full, "k32": i(1)})))
    assert f"{ATTRS}.report.kvlistValue" in over
    assert "has too many properties" in over
    for key in ("Upper", "9lead", "a" * 33, "with space"):
        errors = rejected(changed("harness.deliver", report=kvl({key: i(1)})))
        assert f"{ATTRS}.report.kvlistValue" in errors


@pytest.mark.parametrize(
    "value",
    [
        s("1.5"),
        b(True),
        kvl({"nested": i(1)}),
        arr(i(1)),
        {"intValue": "1", "doubleValue": 1.0},
    ],
)
def test_report_values_are_numeric_only(value):
    errors = rejected(changed("harness.deliver", report=kvl({"size": value})))
    assert f"{ATTRS}.report.kvlistValue.size" in errors


def test_land_outcome_decides_refusal_and_merge_sha():
    assert "'refusal' is a required property" in rejected(
        changed("harness.land", outcome=s("refused"), merge_sha=None)
    )
    events.validate(
        changed(
            "harness.land", outcome=s("refused"), refusal=s("head_type"), merge_sha=None
        )
    )
    assert forbidden(rejected(changed("harness.land", refusal=s("base")))) == [
        "refusal"
    ]
    assert "'merge_sha' is a required property" in rejected(
        changed("harness.land", merge_sha=None)
    )
    assert forbidden(rejected(changed("harness.land", outcome=s("head_moved")))) == [
        "merge_sha"
    ]


@pytest.mark.parametrize("outcome", ["error", "gate_red", "head_moved"])
def test_land_has_an_error_outcome_without_a_merge_sha(outcome):
    events.validate(changed("harness.land", outcome=s(outcome), merge_sha=None))


def test_land_refuses_a_fork():
    events.validate(
        changed("harness.land", outcome=s("refused"), refusal=s("fork"), merge_sha=None)
    )


def test_guard_failures_are_present_exactly_on_fail():
    assert "'failures' is a required property" in rejected(
        changed("harness.prcheck", failures=None)
    )
    assert forbidden(rejected(changed("harness.refcheck", outcome=s("pass")))) == [
        "failures"
    ]
    events.validate(changed("harness.refcheck", outcome=s("pass"), failures=None))


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({"intValue": 42}, "intValue must be a decimal string"),
        ({"intValue": "042"}, "intValue must be a decimal string"),
        ({"intValue": "9223372036854775808"}, "outside the 64-bit range"),
    ],
)
def test_int_values_are_canonical_decimal_strings(value, message: str):
    assert f"{ATTRS}.pr: {message}" in rejected(changed("harness.land", pr=value))


def test_duplicate_and_malformed_keys_are_rejected():
    doc = line("harness.land")
    record_of(doc)["attributes"].append({"key": "pr", "value": i(43)})
    assert f"{ATTRS}: duplicate key 'pr'" in rejected(doc)
    doc = line("harness.land")
    record_of(doc)["attributes"].append({"key": "x", "value": s("y"), "extra": 1})
    assert f"{ATTRS}[6]: not an OTLP KeyValue" in rejected(doc)


def test_a_non_object_line_is_rejected():
    assert "$: [] is not of type 'object'" in rejected([])


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda r: r.update(attributes={"pr": i(1)}),
            "attributes: not an OTLP KeyValue list",
        ),
        (
            lambda r: r["attributes"].append(
                {"key": "steps", "value": {"kvlistValue": {"values": {"a": i(1)}}}}
            ),
            "steps: kvlistValue is not {values: [...]}",
        ),
        (
            lambda r: r["attributes"].append(
                {"key": "steps", "value": {"kvlistValue": {"lint": {}}}}
            ),
            "steps: kvlistValue is not {values: [...]}",
        ),
        (
            lambda r: r["attributes"].append(
                {"key": "rules", "value": {"arrayValue": [s("R1")]}}
            ),
            "rules: arrayValue is not {values: [...]}",
        ),
    ],
)
def test_an_already_decoded_or_malformed_list_is_rejected(mutate, message: str):
    doc = line(
        "harness.ci_local",
        {k: v for k, v in FIXTURES["harness.ci_local"].items() if k != "steps"},
    )
    mutate(record_of(doc))
    assert message in rejected(doc)


def test_validating_a_decoded_line_again_fails():
    decoded = events.validate(line("harness.deliver"))
    assert "not an OTLP KeyValue list" in rejected(decoded)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_doubles_are_rejected(value: float):
    assert f"{ATTRS}.confidence: doubleValue must be finite" in rejected(
        changed("harness.judge", confidence=d(value))
    )


def test_time_stamps_fit_in_an_unsigned_64_bit_integer():
    doc = line("harness.land")
    record_of(doc)["timeUnixNano"] = str(2**64)
    assert "logRecords[0].timeUnixNano: outside the unsigned 64-bit range" in rejected(
        doc
    )
    record_of(doc)["timeUnixNano"] = str(2**64 - 1)
    events.validate(doc)


@pytest.mark.parametrize(
    "doc",
    [
        lambda: changed("harness.land", head_sha=s(SHA + "\n")),
        lambda: changed("harness.deliver", report=kvl({"abc\n": i(1)})),
        lambda: line("harness.land", resource={**RESOURCE, "lane": s("lane-a\n")}),
    ],
)
def test_a_trailing_newline_does_not_satisfy_a_pattern(doc):
    rejected(doc())


def test_severity_number_is_an_integer_not_a_float():
    doc = line("harness.land")
    record_of(doc)["severityNumber"] = 9.0
    assert "logRecords[0].severityNumber: 9.0 is not of type 'integer'" in rejected(doc)


def test_round_and_samples_use_the_positive_def():
    defs = schema("events", 1)["$defs"]
    assert defs["positive"] == {**defs["pr"]}
    assert defs["harness.triage"]["properties"]["round"] == {"$ref": "#/$defs/positive"}
    samples = defs["harness.judge"]["properties"]["samples"]
    assert samples == {"$ref": "#/$defs/positive"}
    events.validate(changed("harness.triage", round=i(1)))
    assert ".round" in rejected(changed("harness.triage", round=i(0)))


@pytest.mark.parametrize(
    "version",
    [
        "1.0.0-" + "a" * 21,
        "1.0.0+" + "b" * 21,
        "1.0.0-a.b.c.d.e.f",
        "1.0.0+a.b.c.d.e.f",
        "1234567890.0.0",
    ],
)
def test_version_prerelease_and_build_segments_are_bounded(version: str):
    resource = {**RESOURCE, "harness.version": s(version)}
    assert ".harness.version" in rejected(line("harness.land", resource=resource))


@pytest.mark.parametrize(
    "version", ["1.4.0", "2.0.0-rc.1+build.5", "1.0.0-" + "a" * 20, "1.0.0-a.b.c.d.e"]
)
def test_version_accepts_semver_within_the_bounds(version: str):
    resource = {**RESOURCE, "devkit.version": s(version)}
    events.validate(line("harness.land", resource=resource))
