"""Append harness events to ``.harness/events.jsonl`` (ADR-harness §3).

Each call writes one OTLP/JSON ``LogsData`` document as one line: one resource,
one scope and one log record. The line is checked by
:func:`vig_utils.harness.events.validate` before it is written, so the file only
ever holds lines that event schema 1 accepts. There is no network export: a
Collector's ``otlpjsonfile`` receiver reads the file, and
``OTEL_EXPORTER_OTLP_ENDPOINT`` is ignored.

**Sink.** ``<root>/.harness/events.jsonl``, where ``root`` is the repository
root (the worktree root, for a linked worktree). ``.harness/`` is created when
missing. The file never rotates; a consumer may delete it once its Collector
has shipped it, and the next event recreates it.

**Directory lock.** POSIX promises no atomicity for concurrent writes to a
regular file, so every append, as in vigil's ADR-0002:

1. opens ``.harness/`` and takes an exclusive ``flock`` on it;
2. opens ``events.jsonl`` with ``O_APPEND`` and writes the whole line, looping
   on short writes;
3. closes the file, then releases the lock.

The line is serialised before the lock is taken, so the critical section is
the write alone. Should a write stop part way for any reason, an ``OSError`` or
an interrupt such as ``KeyboardInterrupt``, the file is truncated back to its
length before the write, still under the lock, and the exception propagates.
A process killed outright (``SIGKILL``, power loss) can still leave a torn
tail. So before writing, the emitter checks under the lock whether the file
ends in a newline. If it does not, it writes one first, so the fragment stays
a garbage line of its own that the Collector skips, and the new record stays
whole. Local filesystems only: on NFS ``flock`` gives no ordering guarantee.

**No symlinks.** A symlinked ``.harness/`` or ``events.jsonl`` is refused
(``lstat`` and ``O_NOFOLLOW``), as the config sources refuse symlinks. The
refusal is a failed write: a warning, never a raised error.

**Telemetry never gates.** :func:`emit` never raises for an event it cannot
record (an invalid event, an unwritable sink): it prints a warning and returns
``False``, and the caller's verdict stays as it was.

**Resource.** The values the harness computes itself (:class:`Stamp`, built by
:meth:`Stamp.from_config`) are always used as given. From ``OTEL_RESOURCE_ATTRIBUTES`` only ``role`` and
``lane`` are read: ``role`` must be one of :data:`ROLES` and ``lane`` a member
of config ``events.lanes``. An unset value, or one outside its set, is
recorded as ``unknown`` with a warning that names the key, never the value.

``OTEL_RESOURCE_ATTRIBUTES`` is parsed as the OTel SDK environment-variable
spec defines it: a W3C Baggage list of ``key=value`` members without
properties, separated by commas with optional spaces or tabs, keys are tokens,
values are percent-encoded UTF-8. A malformed value is discarded whole, as the
spec says, with a warning that names the variable only; ``role`` and ``lane``
then read as unset. A key that appears twice is malformed: the emitter does not
pick one.

Known limit: the emitter checks ``context.prefix_changed`` file ids against the
schema's pattern only. Dropping ids outside the measured set of §7 belongs to
the context work (#2124), which owns that set.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
import re
import stat
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jsonschema import Draft202012Validator

from vig_utils.harness import events, stamp
from vig_utils.harness.config import read_yaml
from vig_utils.harness.contract import HARNESS_PATH, schema, validate_harness
from vig_utils.harness.errors import ConfigError, EventError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from vig_utils.harness.config import Source

SERVICE_NAME = "vigos-harness"
SCOPE_NAME = "vig_utils.harness"
SINK_DIR = ".harness"
SINK_FILE = "events.jsonl"
ENV_VAR = "OTEL_RESOURCE_ATTRIBUTES"
UNKNOWN = "unknown"
ROLES = ("architect", "lead", "implementer", "reviewer", "owner", "ci")
_SEVERITY_INFO = 9
_KEY = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")  # RFC 7230 token
# W3C Baggage baggage-octet, with '%' only as the start of a percent escape.
_VALUE = re.compile(
    r"(?:[\x21\x23\x24\x26-\x2B\x2D-\x3A\x3C-\x5B\x5D-\x7E]|%[0-9A-Fa-f]{2})*"
)
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
_OWS = " \t"


@dataclass(frozen=True)
class Stamp:
    """The resource values the harness computes itself; the environment never overrides them.

    ``contract`` is the config contract as stamped (``"1"`` or ``"1.2"``),
    ``files_hash`` is ``sha256:<64 hex>``. Each is checked against event schema
    1 when an event is emitted.
    """

    repo: str
    harness_version: str
    files_hash: str
    contract: str
    devkit_version: str

    @classmethod
    def from_config(cls, source: Source) -> Stamp:
        """Compute the stamp from one source; raise ConfigError on any gap (fail closed).

        - ``repo``: ``DEVKIT_REPO`` from ``.vig-os``, the ``owner/name`` slug;
        - ``devkit_version``: ``DEVKIT_VERSION`` from ``.vig-os``, the consumer's
          pinned devkit, not the installed package's version;
        - ``harness_version`` and ``contract``: ``version`` and ``contract`` from
          ``harness.yaml``; the contract is stamped as ``major.minor``;
        - ``files_hash``: :func:`vig_utils.harness.stamp.files_hash` over the
          ``harness_files`` globs, read from the same source.

        Each value is checked against event schema 1's resource definitions, so a
        malformed manifest value is refused here, not at emit time. A caller
        that only records telemetry turns the error into a warning, because
        telemetry never gates.
        """
        harness = validate_harness(read_yaml(source, HARNESS_PATH))
        repo = _manifest_resource(source, "DEVKIT_REPO", "repo")
        devkit_version = _manifest_resource(source, "DEVKIT_VERSION", "version")
        files_hash = stamp.files_hash(source, harness.settings["harness_files"])
        return cls(
            repo, harness.version, files_hash, str(harness.contract), devkit_version
        )


def _manifest_resource(source: Source, key: str, definition: str) -> str:
    """A ``.vig-os`` value that must match an event schema resource definition."""
    value = stamp.manifest_value(source, key)
    rule = schema("events", events.EVENT_SCHEMA)["$defs"][definition]
    if not Draft202012Validator(rule).is_valid({"stringValue": value}):
        raise ConfigError([f"{stamp.MANIFEST_PATH}: {key} is malformed"])
    return value


def print_warning(message: str) -> None:
    """Print one ``harness: warning:`` line to stderr."""
    print(f"harness: warning: {message}", file=sys.stderr)


def _percent_decode(value: str, member: int) -> str:
    raw = _ESCAPE.sub(lambda m: chr(int(m[1], 16)), value).encode("latin-1")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(
            f"{ENV_VAR}: member {member} is not percent-encoded UTF-8"
        ) from None


def parse_resource_attributes(text: str) -> dict[str, str]:
    """Parse ``OTEL_RESOURCE_ATTRIBUTES``; raise ValueError when it is malformed.

    An empty or blank value has no attributes. Messages name the member by
    position, never by its key or value.
    """
    if not text.strip(_OWS):
        return {}
    attributes: dict[str, str] = {}
    for member, item in enumerate(text.split(","), start=1):
        key, sep, value = item.partition("=")
        key, value = key.strip(_OWS), value.strip(_OWS)
        if not sep or not _KEY.fullmatch(key):
            raise ValueError(f"{ENV_VAR}: member {member} is not key=value")
        if not _VALUE.fullmatch(value):
            raise ValueError(f"{ENV_VAR}: member {member} has an invalid value")
        if key in attributes:
            raise ValueError(f"{ENV_VAR}: member {member} repeats a key")
        attributes[key] = _percent_decode(value, member)
    return attributes


def _closed(key: str, value: str | None, allowed: Iterable[str], warn) -> str:
    if value is None:
        warn(f"resource attribute {key!r} is unset; recorded as {UNKNOWN}")
        return UNKNOWN
    if value not in allowed:
        warn(
            f"resource attribute {key!r} is outside its closed set; recorded as {UNKNOWN}"
        )
        return UNKNOWN
    return value


def resource_attributes(
    stamp: Stamp,
    lanes: Iterable[str],
    environ: Mapping[str, str],
    warn: Callable[[str], None],
) -> dict[str, str]:
    """The resource of every record: the stamp, plus role and lane from the environment."""
    try:
        from_env = parse_resource_attributes(environ.get(ENV_VAR, ""))
    except ValueError as error:
        warn(f"{ENV_VAR} is malformed ({error}); ignoring it")
        from_env = {}
    return {
        "service.name": SERVICE_NAME,
        "repo": stamp.repo,
        "harness.version": stamp.harness_version,
        "harness.files_hash": stamp.files_hash,
        "harness.contract": stamp.contract,
        "devkit.version": stamp.devkit_version,
        "role": _closed("role", from_env.get("role"), ROLES, warn),
        "lane": _closed("lane", from_env.get("lane"), tuple(lanes), warn),
    }


def _any_value(value: Any, where: str) -> dict[str, Any]:
    """Encode one Python value as an OTLP/JSON AnyValue."""
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, dict):
        return {"kvlistValue": {"values": key_values(value, where)}}
    if isinstance(value, list | tuple):
        values = [_any_value(item, f"{where}[{n}]") for n, item in enumerate(value)]
        return {"arrayValue": {"values": values}}
    raise EventError([f"{where}: cannot encode {type(value).__name__}"])


def key_values(attributes: Mapping[str, Any], where: str = "attributes") -> list:
    """Encode a mapping as an OTLP KeyValue list; a None value is left out (absent)."""
    return [
        {"key": key, "value": _any_value(value, f"{where}.{key}")}
        for key, value in attributes.items()
        if value is not None
    ]


def serialize(
    event_name: str,
    attributes: Mapping[str, Any],
    resource: Mapping[str, str],
    time_ns: int,
) -> bytes:
    """One validated event line, newline included; raise EventError when invalid."""
    record = {
        "timeUnixNano": str(time_ns),
        "observedTimeUnixNano": str(time_ns),
        "severityNumber": _SEVERITY_INFO,
        "severityText": "INFO",
        "eventName": event_name,
        "attributes": key_values(attributes),
    }
    scope = {"name": SCOPE_NAME, "version": str(events.EVENT_SCHEMA)}
    doc = {
        "resourceLogs": [
            {
                "resource": {"attributes": key_values(resource, "resource")},
                "scopeLogs": [{"scope": scope, "logRecords": [record]}],
            }
        ]
    }
    events.validate(doc)
    text = json.dumps(doc, separators=(",", ":"), allow_nan=False)
    return f"{text}\n".encode()


def write_all(fd: int, data: bytes) -> None:
    """Write all of ``data`` to ``fd``, looping on short writes."""
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written == 0:
            raise OSError(f"write to {SINK_FILE} made no progress")
        view = view[written:]


def open_directory(directory: Path) -> int:
    """Open ``.harness/`` without following a symlink; create it when missing."""
    directory.mkdir(exist_ok=True)
    if stat.S_ISLNK(os.lstat(directory).st_mode):
        raise OSError(f"{SINK_DIR} is a symlink; harness writes a real directory only")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    return os.open(directory, flags)


def _open_sink(dir_fd: int) -> int:
    """Open ``events.jsonl`` for appending, relative to the locked directory's fd.

    Resolving the name against the fd, not the path, closes the race between
    the directory's symlink check and this open.
    """
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        return os.open(SINK_FILE, flags, 0o644, dir_fd=dir_fd)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise OSError(
                f"{SINK_DIR}/{SINK_FILE} is a symlink; harness writes a regular file only"
            ) from error
        raise


def _write_record(fd: int, line: bytes) -> None:
    """Write one line after any torn tail; on any exception, roll the file back."""
    start = os.fstat(fd).st_size
    if start and os.pread(fd, 1, start - 1) != b"\n":
        line = b"\n" + line
    try:
        write_all(fd, line)
    except BaseException:
        # A failed rollback must not replace the original exception: the
        # fragment it leaves is isolated by the next write's newline check.
        with contextlib.suppress(OSError):
            os.ftruncate(fd, start)
        raise


def append(root: Path | str, line: bytes) -> None:
    """Append one line to the sink under the directory lock; raise OSError on failure."""
    directory = Path(root) / SINK_DIR
    dir_fd = open_directory(directory)
    try:
        fcntl.flock(dir_fd, fcntl.LOCK_EX)
        fd = _open_sink(dir_fd)
        try:
            _write_record(fd, line)
        finally:
            os.close(fd)
        fcntl.flock(dir_fd, fcntl.LOCK_UN)
    finally:
        os.close(dir_fd)


def emit(  # noqa: PLR0913 - the record's inputs plus three injectable effects
    root: Path | str,
    event_name: str,
    attributes: Mapping[str, Any],
    stamp: Stamp,
    lanes: Iterable[str],
    *,
    environ: Mapping[str, str] | None = None,
    time_ns: Callable[[], int] = time.time_ns,
    warn: Callable[[str], None] = print_warning,
) -> bool:
    """Record one event; return whether it was written. Never raises for a failed record.

    ``lanes`` is config ``events.lanes``. ``environ`` defaults to ``os.environ``.
    """
    resource = resource_attributes(
        stamp, lanes, os.environ if environ is None else environ, warn
    )
    try:
        append(root, serialize(event_name, attributes, resource, time_ns()))
    except EventError as error:
        for message in error.errors:
            warn(f"{event_name} not recorded: {message}")
        return False
    except OSError as error:
        warn(f"{event_name} not recorded: {error}")
        return False
    return True


def record(
    root: Path | str,
    event_name: str,
    source: Source,
    attributes: Mapping[str, Any],
    *,
    warn: Callable[[str], None] = print_warning,
) -> bool:
    """Emit one guard event stamped from ``source``, with that source's lanes.

    The stamp and ``events.lanes`` both come from the source the guard read
    its config from (the base, for a PR), so a change never stamps its own
    telemetry and an error run keeps the configured lanes. A source whose
    config cannot be read records nothing and warns; telemetry never gates.
    """
    try:
        stamp = Stamp.from_config(source)
        harness = validate_harness(read_yaml(source, HARNESS_PATH)).settings
    except ConfigError as error:
        warn(f"{event_name} not recorded: {'; '.join(error.errors)}")
        return False
    lanes = harness["events"]["lanes"]
    return emit(root, event_name, attributes, stamp, lanes, warn=warn)
