"""The OTLP/JSON Lines emitter, its directory lock and the resource merge (ADR-harness §3).

Slice 1's strict decoder (:func:`vig_utils.harness.events.validate`) is the
oracle: every line the emitter writes must pass it.
"""

from __future__ import annotations

import errno
import fcntl
import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from test_harness_events import FIXTURES, line, record_of
from vig_utils.harness import emit, events

NOW = 1796551200000000000
STAMP = emit.Stamp(
    repo="owner/name",
    harness_version="1.4.0",
    files_hash="sha256:" + "ab" * 32,
    contract="1",
    devkit_version="2.0.0",
)
LANES = ("lane-a", "lane-b")
ENV = {"OTEL_RESOURCE_ATTRIBUTES": "role=lead,lane=lane-a"}
LAND = {"pr": 42, "head_sha": "0" * 40, "outcome": "gate_red", "base": "dev"}
SINK = (".harness", "events.jsonl")


class Warnings(list):
    """A warn callback that keeps every message."""

    def __call__(self, message: str) -> None:
        self.append(message)


def run(root: Path, event="harness.land", attributes=None, env=None, **kwargs):
    """Emit one event with fixed inputs; return (written, warnings)."""
    warnings = Warnings()
    written = emit.emit(
        root,
        event,
        LAND if attributes is None else attributes,
        STAMP,
        kwargs.pop("lanes", LANES),
        environ=ENV if env is None else env,
        time_ns=lambda: NOW,
        warn=warnings,
        **kwargs,
    )
    return written, warnings


def sink(root: Path) -> Path:
    return root.joinpath(*SINK)


def lines(root: Path) -> list[str]:
    text = sink(root).read_text()
    assert text.endswith("\n")
    return text.splitlines()


def native(value: dict):
    """The Python value of one OTLP AnyValue, as a caller passes it to the emitter."""
    ((kind, inner),) = value.items()
    if kind == "intValue":
        return int(inner)
    if kind == "kvlistValue":
        return {kv["key"]: native(kv["value"]) for kv in inner["values"]}
    if kind == "arrayValue":
        return [native(item) for item in inner["values"]]
    return inner


def test_one_event_is_one_valid_otlp_json_line(tmp_path: Path):
    written, warnings = run(tmp_path)
    assert (written, warnings) == (True, [])
    (text,) = lines(tmp_path)
    decoded = events.validate(json.loads(text))
    (resource_logs,) = decoded["resourceLogs"]
    assert resource_logs["resource"]["attributes"] == {
        key: {"stringValue": value}
        for key, value in {
            "service.name": "vigos-harness",
            "repo": "owner/name",
            "harness.version": "1.4.0",
            "harness.files_hash": STAMP.files_hash,
            "harness.contract": "1",
            "devkit.version": "2.0.0",
            "role": "lead",
            "lane": "lane-a",
        }.items()
    }
    (scope_logs,) = resource_logs["scopeLogs"]
    assert scope_logs["scope"] == {"name": "vig_utils.harness", "version": "1"}
    (record,) = scope_logs["logRecords"]
    assert record["timeUnixNano"] == record["observedTimeUnixNano"] == str(NOW)
    assert record["eventName"] == "harness.land"
    assert record["attributes"]["pr"] == {"intValue": 42}
    assert "body" not in record
    assert "\n" not in text


@pytest.mark.parametrize("event", FIXTURES)
def test_every_event_type_round_trips_through_the_strict_decoder(
    tmp_path: Path, event: str
):
    attributes = {key: native(value) for key, value in FIXTURES[event].items()}
    assert run(tmp_path, event, attributes) == (True, [])
    (text,) = lines(tmp_path)
    wire = record_of(json.loads(text))
    assert isinstance(wire["attributes"], list)
    expected = record_of(events.validate(line(event)))["attributes"]
    assert record_of(events.validate(json.loads(text)))["attributes"] == expected


def test_an_attribute_without_a_value_is_absent(tmp_path: Path):
    attributes = {**LAND, "merge_sha": None, "refusal": None, "gate_wait_ms": None}
    assert run(tmp_path, attributes=attributes) == (True, [])
    keys = [kv["key"] for kv in record_of(json.loads(lines(tmp_path)[0]))["attributes"]]
    assert keys == ["pr", "head_sha", "outcome", "base"]
    assert "null" not in lines(tmp_path)[0]


@pytest.mark.parametrize(
    ("attributes", "message"),
    [
        ({**LAND, "title": "fix the thing"}, "'title' was unexpected"),
        ({**LAND, "pr": 0}, ".pr"),
        ({**LAND, "head_sha": object()}, "head_sha: cannot encode object"),
    ],
)
def test_an_invalid_event_is_never_written_and_only_warns(
    tmp_path: Path, attributes: dict, message: str
):
    written, warnings = run(tmp_path, attributes=attributes)
    assert written is False
    assert not sink(tmp_path).exists()
    assert any(message in warning for warning in warnings), warnings
    assert all(warning.startswith("harness.land not recorded") for warning in warnings)


def test_the_sink_is_appended_to_and_never_rotated(tmp_path: Path):
    for _ in range(3):
        assert run(tmp_path)[0]
    assert len(lines(tmp_path)) == 3
    sink(tmp_path).unlink()
    assert run(tmp_path)[0]
    assert len(lines(tmp_path)) == 1
    assert sorted(p.name for p in sink(tmp_path).parent.iterdir()) == ["events.jsonl"]


def test_a_failed_write_warns_and_never_raises(tmp_path: Path):
    (tmp_path / ".harness").write_text("not a directory")
    written, warnings = run(tmp_path)
    assert written is False
    assert len(warnings) == 1
    assert warnings[0].startswith("harness.land not recorded: ")


def test_short_writes_are_retried_until_the_line_is_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    real_write = os.write
    monkeypatch.setattr(emit.os, "write", lambda fd, data: real_write(fd, data[:7]))
    assert run(tmp_path) == (True, [])
    events.validate(json.loads(lines(tmp_path)[0]))


def test_a_write_that_fails_midway_leaves_no_torn_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    assert run(tmp_path)[0]
    before = sink(tmp_path).read_bytes()
    real_write = os.write
    calls = []

    def failing(fd, data):
        calls.append(fd)
        if len(calls) == 1:
            return real_write(fd, data[:10])
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(emit.os, "write", failing)
    written, warnings = run(tmp_path)
    assert written is False
    assert "No space left on device" in warnings[0]
    assert sink(tmp_path).read_bytes() == before
    monkeypatch.undo()
    assert run(tmp_path)[0]
    for text in lines(tmp_path):
        events.validate(json.loads(text))


def test_a_torn_tail_stays_its_own_line(tmp_path: Path):
    """A crash fragment without a newline must not swallow the next record."""
    sink(tmp_path).parent.mkdir()
    fragment = '{"resourceLogs":[{"resource"'
    sink(tmp_path).write_text(fragment)
    assert run(tmp_path) == (True, [])
    assert run(tmp_path) == (True, [])
    first, *records = lines(tmp_path)
    assert first == fragment
    assert len(records) == 2
    for text in records:
        events.validate(json.loads(text))


def test_an_interrupt_mid_write_leaves_no_partial_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    assert run(tmp_path)[0]
    before = sink(tmp_path).read_bytes()
    real_write = os.write
    calls = []

    def interrupted(fd, data):
        calls.append(fd)
        if len(calls) == 1:
            return real_write(fd, data[:10])
        raise KeyboardInterrupt

    monkeypatch.setattr(emit.os, "write", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path)
    assert sink(tmp_path).read_bytes() == before


def test_a_failed_rollback_still_raises_the_original_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Kills: an OSError from the rollback's ftruncate replacing the interrupt."""
    assert run(tmp_path)[0]
    real_write = os.write
    calls = []

    def interrupted(fd, data):
        calls.append(fd)
        if len(calls) == 1:
            return real_write(fd, data[:10])
        raise KeyboardInterrupt

    def failing_truncate(fd, length):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(emit.os, "write", interrupted)
    monkeypatch.setattr(emit.os, "ftruncate", failing_truncate)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path)


def test_a_symlinked_harness_directory_is_refused(tmp_path: Path):
    root, elsewhere = tmp_path / "repo", tmp_path / "elsewhere"
    root.mkdir()
    elsewhere.mkdir()
    (root / ".harness").symlink_to(elsewhere, target_is_directory=True)
    written, warnings = run(root)
    assert written is False
    assert len(warnings) == 1
    assert list(elsewhere.iterdir()) == []
    assert (root / ".harness").is_symlink()


def test_a_symlinked_events_file_is_refused(tmp_path: Path):
    root, target = tmp_path / "repo", tmp_path / "target.jsonl"
    (root / ".harness").mkdir(parents=True)
    target.write_text("")
    sink(root).symlink_to(target)
    written, warnings = run(root)
    assert written is False
    assert len(warnings) == 1
    assert ".harness/events.jsonl is a symlink;" in warnings[0]
    assert target.read_text() == ""


def test_the_line_is_written_under_an_exclusive_lock_on_the_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """§3: lock the directory, open with O_APPEND, write, close, release.

    This test is the guard for the lock. On a local filesystem, small appends
    rarely interleave even without it, so the concurrency test below is only a
    smoke check and would usually pass with the lock removed.
    """
    trace = []
    real_open, real_write, real_close = os.open, os.write, os.close
    real_flock = fcntl.flock

    def spy_open(path, flags, *args, dir_fd=None):
        fd = real_open(path, flags, *args, dir_fd=dir_fd)
        trace.append(("open", Path(path).name, flags, fd, path, dir_fd))
        return fd

    def spy_flock(fd, operation):
        trace.append(("flock", stat.S_ISDIR(os.fstat(fd).st_mode), operation, fd))
        return real_flock(fd, operation)

    def spy_write(fd, data):
        trace.append(("write", fd))
        return real_write(fd, data)

    def spy_close(fd):
        trace.append(("close", fd))
        return real_close(fd)

    monkeypatch.setattr(emit.os, "open", spy_open)
    monkeypatch.setattr(emit.os, "write", spy_write)
    monkeypatch.setattr(emit.os, "close", spy_close)
    monkeypatch.setattr(emit.fcntl, "flock", spy_flock)
    assert run(tmp_path) == (True, [])

    steps = [step[0] for step in trace]
    assert steps == ["open", "flock", "open", "write", "close", "flock", "close"]
    _, dir_name, _, dir_fd, _, _ = trace[0]
    _, file_name, file_flags, file_fd, file_path, file_dir_fd = trace[2]
    assert dir_name == ".harness"
    # Opened relative to the locked directory's fd: no path re-resolution race.
    assert (file_path, file_dir_fd) == ("events.jsonl", dir_fd)
    assert trace[1] == ("flock", True, fcntl.LOCK_EX, dir_fd)
    assert file_name == "events.jsonl"
    assert file_flags & os.O_APPEND
    assert trace[3] == ("write", file_fd)
    assert trace[4] == ("close", file_fd)
    assert trace[5] == ("flock", True, fcntl.LOCK_UN, dir_fd)
    assert trace[6] == ("close", dir_fd)


WRITER = textwrap.dedent(
    """
    import sys
    from vig_utils.harness import emit

    root, writer, count = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    stamp = emit.Stamp("owner/name", "1.4.0", "sha256:" + "ab" * 32, "1", "2.0.0")
    report = {f"metric_{n:02d}": n * 1000003 for n in range(32)}
    for n in range(count):
        attributes = {"sha": "f" * 64, "outcome": "green", "exit_code": writer,
                      "duration_ms": n, "report": report}
        if not emit.emit(root, "harness.deliver", attributes, stamp, ["lane-a"],
                         environ={"OTEL_RESOURCE_ATTRIBUTES": "role=ci,lane=lane-a"},
                         warn=sys.exit):
            sys.exit(f"writer {writer}: line {n} not recorded")
    """
)


def test_concurrent_writers_never_tear_or_interleave_lines(tmp_path: Path):
    """Smoke check: four processes append at once (the lock-order test is the guard)."""
    writers, count = 4, 200
    procs = [
        subprocess.Popen(  # noqa: S603 - fixed argv, test-owned script
            [sys.executable, "-c", WRITER, str(tmp_path), str(w), str(count)],
            stderr=subprocess.PIPE,
            text=True,
        )
        for w in range(writers)
    ]
    for proc in procs:
        _, stderr = proc.communicate(timeout=120)
        assert proc.returncode == 0, stderr
    seen: dict[int, list[int]] = {w: [] for w in range(writers)}
    all_lines = lines(tmp_path)
    assert len(all_lines) == writers * count
    for text in all_lines:
        attributes = record_of(events.validate(json.loads(text)))["attributes"]
        seen[attributes["exit_code"]["intValue"]].append(
            attributes["duration_ms"]["intValue"]
        )
    assert seen == {w: list(range(count)) for w in range(writers)}


# --- OTEL_RESOURCE_ATTRIBUTES (OTel SDK environment variable spec) -----------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", {}),
        ("  ", {}),
        ("role=lead", {"role": "lead"}),
        (" role = lead ,\tlane=lane-a ", {"role": "lead", "lane": "lane-a"}),
        ("repo=owner%2Fname,x=%C3%A9%20%2C", {"repo": "owner/name", "x": "é ,"}),
        ("empty=", {"empty": ""}),
        ("k=a%25b", {"k": "a%b"}),
    ],
)
def test_resource_attributes_are_a_percent_encoded_key_value_list(
    text: str, expected: dict
):
    assert emit.parse_resource_attributes(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "role",
        "=lead",
        "role=lead,",
        ",role=lead",
        "role=lead,,lane=a",
        "role=lead;prop=1",
        "role=le ad",
        'role="lead"',
        "ro le=lead",
        "role=a\\b",
        "role=%ZZ",
        "role=%2",
        "role=%C3",
        "role=lead,role=ci",
        "rôle=lead",
        "role=léad",
    ],
)
def test_a_malformed_resource_attributes_value_is_rejected(text: str):
    with pytest.raises(ValueError, match="OTEL_RESOURCE_ATTRIBUTES"):
        emit.parse_resource_attributes(text)


def resource_of(environ: dict, lanes=LANES):
    warnings = Warnings()
    return emit.resource_attributes(STAMP, lanes, environ, warnings), warnings


def test_role_and_lane_come_from_the_environment():
    resource, warnings = resource_of(
        {"OTEL_RESOURCE_ATTRIBUTES": "role=reviewer,lane=lane-b"}
    )
    assert (resource["role"], resource["lane"], warnings) == ("reviewer", "lane-b", [])


def test_computed_values_override_the_environment_and_other_keys_are_dropped():
    spoofed = (
        "repo=evil/repo,harness.version=9.9.9,harness.files_hash=sha256:"
        + "0" * 64
        + ",harness.contract=9,devkit.version=0.0.1,service.name=other,"
        "host.name=box.example,user.name=someone,role=lead,lane=lane-a"
    )
    resource, warnings = resource_of({"OTEL_RESOURCE_ATTRIBUTES": spoofed})
    assert warnings == []
    assert resource == {
        "service.name": "vigos-harness",
        "repo": "owner/name",
        "harness.version": "1.4.0",
        "harness.files_hash": STAMP.files_hash,
        "harness.contract": "1",
        "devkit.version": "2.0.0",
        "role": "lead",
        "lane": "lane-a",
    }


@pytest.mark.parametrize(
    ("environ", "lanes", "unknown"),
    [
        ({}, LANES, ["role", "lane"]),
        ({"OTEL_RESOURCE_ATTRIBUTES": "role=lead"}, LANES, ["lane"]),
        ({"OTEL_RESOURCE_ATTRIBUTES": "role=Intern-X1,lane=lane-a"}, LANES, ["role"]),
        ({"OTEL_RESOURCE_ATTRIBUTES": "role=lead,lane=Lane-Z9"}, LANES, ["lane"]),
        ({"OTEL_RESOURCE_ATTRIBUTES": "role=unknown,lane=lane-a"}, LANES, ["role"]),
        ({"OTEL_RESOURCE_ATTRIBUTES": "role=lead,lane=lane-a"}, (), ["lane"]),
    ],
)
def test_an_unset_or_unlisted_role_or_lane_is_unknown_and_warns_by_key(
    environ: dict, lanes, unknown: list
):
    resource, warnings = resource_of(environ, lanes)
    for key in ("role", "lane"):
        assert (resource[key] == "unknown") is (key in unknown)
    assert len(warnings) == len(unknown)
    for key, warning in zip(unknown, warnings, strict=True):
        assert warning.startswith(f"resource attribute {key!r} ")
        assert warning.endswith("; recorded as unknown")
    for secret in ("Intern-X1", "Lane-Z9"):
        assert not any(secret in warning for warning in warnings)


def test_a_malformed_variable_is_discarded_with_a_warning_that_hides_the_value():
    resource, warnings = resource_of(
        {"OTEL_RESOURCE_ATTRIBUTES": "role=lead,lane=lane-a,secret=a b"}
    )
    assert (resource["role"], resource["lane"]) == ("unknown", "unknown")
    assert warnings[0].startswith("OTEL_RESOURCE_ATTRIBUTES is malformed")
    assert warnings[0].endswith("; ignoring it")
    assert not any("a b" in warning or "secret" in warning for warning in warnings)
    assert [w.split()[2] for w in warnings[1:]] == ["'role'", "'lane'"]


def test_the_emitter_reads_os_environ_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "role=owner,lane=lane-b")
    warnings = Warnings()
    assert emit.emit(tmp_path, "harness.land", LAND, STAMP, LANES, warn=warnings)
    resource = json.loads(lines(tmp_path)[0])["resourceLogs"][0]["resource"]
    roles = [kv["value"] for kv in resource["attributes"] if kv["key"] == "role"]
    assert (roles, warnings) == ([{"stringValue": "owner"}], [])
