"""The Collector round trip: the conformance oracle of ADR-harness §3.

The emitter writes every event type under two resources into a temporary
``.harness/events.jsonl``, with empty lines, a garbage line and a torn tail
between records. The ``otelcol-contrib`` pinned by devkit's dev shell reads the
file with its ``otlpjsonfile`` receiver and writes what it parsed with its
``file`` exporter. The records that come out must equal the records that went
in, as a multiset, allowing only protobuf default omission and integer
re-spelling (vigil's ``scripts/conformance.py`` rules).

The Collector runs offline: its own telemetry is off, so it opens no socket.

Marked ``collector``. Without ``otelcol-contrib`` on PATH the test skips, unless
``HARNESS_COLLECTOR_REQUIRED=1``, which CI sets so the round trip can never be
skipped there.
"""

from __future__ import annotations

import collections
import json
import os
import shutil
import subprocess
import time
from typing import TYPE_CHECKING

import pytest
from test_harness_emit import NOW, native
from test_harness_events import FIXTURES
from vig_utils.harness import emit, events

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.collector

COLLECTOR = "otelcol-contrib"
REQUIRED = "HARNESS_COLLECTOR_REQUIRED"
DEADLINE_S = 60
LANES = ("lane-a", "lane-b")
RESOURCES = (
    (
        emit.Stamp("owner/name", "1.4.0", "sha256:" + "ab" * 32, "1.0", "2.0.0"),
        {"OTEL_RESOURCE_ATTRIBUTES": "role=lead,lane=lane-a"},
    ),
    (
        emit.Stamp("owner/other", "2.0.0-rc.1", "sha256:" + "cd" * 32, "1.2", "2.1.0"),
        {"OTEL_RESOURCE_ATTRIBUTES": "role=reviewer,lane=lane-b"},
    ),
)
GARBAGE = "garbage, not JSON"
TORN = '{"resourceLogs":[{"resource":{"attri'
_INTEGERS = ("intValue", "timeUnixNano", "observedTimeUnixNano")


@pytest.fixture(scope="module")
def collector() -> str:
    path = shutil.which(COLLECTOR)
    if path:
        return path
    if os.environ.get(REQUIRED) == "1":
        pytest.fail(f"{COLLECTOR} is not on PATH and {REQUIRED}=1")
    pytest.skip(f"{COLLECTOR} is not on PATH; it ships in devkit's dev shell")


def normalize(value):
    """Keep every AnyValue tag; drop only protobuf defaults; sort attribute lists."""
    if isinstance(value, list):
        return [normalize(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in _INTEGERS:
            item = str(int(item))
        elif key == "doubleValue":
            item = float(item)
        elif not key.endswith("Value") and (item in ("", [], {}, None) or item == 0):
            continue
        item = normalize(item)
        if key in ("attributes", "values") and all(
            isinstance(kv, dict) and "key" in kv for kv in item
        ):
            item = sorted(item, key=lambda kv: kv["key"])
        result[key] = item
    return result


def records(documents) -> collections.Counter:
    """Every (resource, scope, record) triple, normalised, as a multiset."""
    found = collections.Counter()
    for document in documents:
        for resource in document["resourceLogs"]:
            for scope in resource["scopeLogs"]:
                for record in scope["logRecords"]:
                    triple = [
                        {k: v for k, v in resource.items() if k != "scopeLogs"},
                        {k: v for k, v in scope.items() if k != "logRecords"},
                        record,
                    ]
                    found[json.dumps(normalize(triple), sort_keys=True)] += 1
    return found


def raw_records(documents) -> list[dict]:
    return [
        record
        for document in documents
        for resource in document["resourceLogs"]
        for scope in resource["scopeLogs"]
        for record in scope["logRecords"]
    ]


def write_fixture(root: Path) -> list[str]:
    """Emit every event type under both resources, with empty, garbage and torn lines."""
    sink = root / emit.SINK_DIR / emit.SINK_FILE

    def append_raw(text: str) -> None:
        with sink.open("a") as stream:
            stream.write(text)

    for n, event in enumerate(FIXTURES):
        attributes = {key: native(value) for key, value in FIXTURES[event].items()}
        for stamp, environ in RESOURCES:
            assert emit.emit(
                root,
                event,
                attributes,
                stamp,
                LANES,
                environ=environ,
                time_ns=lambda n=n: NOW + n,
            )
        if n == 0:
            append_raw(f"\n{GARBAGE}\n\n")
        if n == 1:
            append_raw(TORN)
    return sink.read_text().split("\n")


def collector_config(source: Path, output: Path) -> str:
    return f"""receivers:
  otlpjsonfile:
    include: [{json.dumps(str(source))}]
    start_at: beginning
    include_file_name: false
exporters:
  file:
    path: {json.dumps(str(output))}
service:
  telemetry:
    metrics:
      level: none
  pipelines:
    logs:
      receivers: [otlpjsonfile]
      exporters: [file]
"""


def exported(output: Path, complete: bool) -> list[dict]:
    """Parse the exporter's lines; while running, a last line may still be partial."""
    if not output.exists():
        return []
    lines = [line for line in output.read_text().split("\n") if line]
    documents = []
    for n, line in enumerate(lines):
        try:
            documents.append(json.loads(line))
        except json.JSONDecodeError:
            if complete or n != len(lines) - 1:
                raise
    return documents


def run_collector(binary: str, directory: Path, source: Path, want: int) -> list[dict]:
    """Run the Collector until it has exported ``want`` records, then stop it."""
    output, config = directory / "output.jsonl", directory / "collector.yaml"
    config.write_text(collector_config(source, output))
    log_path = directory / "collector.log"
    with log_path.open("w") as log:
        child = subprocess.Popen(
            [binary, "--config", str(config)], stdout=log, stderr=log
        )
        try:
            deadline = time.monotonic() + DEADLINE_S
            while len(raw_records(exported(output, complete=False))) < want:
                assert child.poll() is None, log_path.read_text()
                assert time.monotonic() < deadline, log_path.read_text()
                time.sleep(0.1)
        finally:
            child.terminate()
            code = child.wait(timeout=30)
    assert code == 0, log_path.read_text()
    return exported(output, complete=True)


@pytest.fixture(scope="module")
def round_trip(tmp_path_factory, collector: str):
    """Run the fixture through the Collector once: (input lines, valid, exported)."""
    repo = tmp_path_factory.mktemp("repo")
    lines = write_fixture(repo)
    valid = [
        json.loads(line)
        for line in lines
        if line.startswith('{"resourceLogs"') and line != TORN
    ]
    for document in valid:
        events.validate(document)
    source = repo / emit.SINK_DIR / emit.SINK_FILE
    work = tmp_path_factory.mktemp("collector")
    return lines, valid, run_collector(collector, work, source, len(valid))


def test_the_fixture_covers_every_event_twice_around_bad_lines(round_trip):
    lines, valid, _ = round_trip
    assert len(valid) == len(RESOURCES) * len(FIXTURES)
    assert len(records(valid)) == len(valid)
    assert GARBAGE in lines and TORN in lines and "" in lines[:-1]


def test_every_record_survives_the_collector_round_trip(round_trip):
    _, valid, documents = round_trip
    expected, actual = records(valid), records(documents)
    assert actual == expected, (
        f"lost or changed: {expected - actual}\nunexpected: {actual - expected}"
    )


def test_severity_number_comes_out_an_integer(round_trip):
    for record in raw_records(round_trip[2]):
        assert type(record["severityNumber"]) is int
        assert record["severityNumber"] == 9


def test_garbage_and_a_torn_tail_never_take_their_neighbours(round_trip):
    """Conformance item 5: the lines around a bad line come out whole."""
    lines, _, documents = round_trip
    actual = records(documents)
    for bad in (GARBAGE, TORN):
        at = lines.index(bad)
        before = next(line for line in reversed(lines[:at]) if line)
        after = next(line for line in lines[at + 1 :] if line)
        for neighbour in (before, after):
            ((key, count),) = records([json.loads(neighbour)]).items()
            assert actual[key] == count, f"neighbour of {bad!r} lost"
