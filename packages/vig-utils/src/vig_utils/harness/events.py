"""Validate harness event lines against event schema 1 (ADR-harness §3, §4).

Each line of ``.harness/events.jsonl`` is one OTLP/JSON ``LogsData`` document:
``resourceLogs`` → ``scopeLogs`` → ``logRecords``, with exactly one of each,
attributes as OTLP ``KeyValue`` lists and 64-bit integers as decimal strings.

The schema (``schemas/events.v1.schema.json``) is written over the **decoded**
form that :func:`decode` returns, because JSON Schema cannot close a ``KeyValue``
list or bound a decimal string:

- every ``attributes`` list and every ``kvlistValue`` becomes an object keyed by
  attribute name, so each event type closes its attributes with
  ``additionalProperties: false``; a repeated key is an error;
- every ``arrayValue`` becomes a list of values;
- every ``intValue`` becomes an integer. It must be a canonical decimal string
  in the signed 64-bit range; a JSON number is an error, as OTLP/JSON spells
  64-bit integers as strings.

Anything else is left as written, for the schema to reject. The module does no
I/O; the emitter and the Collector round-trip build on it.
"""

from __future__ import annotations

import copy
import re
from functools import cache
from typing import TYPE_CHECKING, Any

from jsonschema import Draft202012Validator

from vig_utils.harness.contract import _json_path, schema
from vig_utils.harness.errors import EventError

if TYPE_CHECKING:
    from jsonschema.exceptions import ValidationError

EVENT_SCHEMA = 1
_INT = re.compile(r"0|-?[1-9][0-9]*")
_INT64 = range(-(2**63), 2**63)


@cache
def _validator() -> Draft202012Validator:
    return Draft202012Validator(schema("events", EVENT_SCHEMA))


EVENT_NAMES: tuple[str, ...] = tuple(
    _validator().schema["$defs"]["record"]["properties"]["eventName"]["enum"]
)


def _children(node: Any, key: str) -> list[tuple[int, Any]]:
    value = node.get(key) if isinstance(node, dict) else None
    return list(enumerate(value)) if isinstance(value, list) else []


def _int(text: Any, where: str, errors: list[str]) -> Any:
    if not isinstance(text, str) or not _INT.fullmatch(text):
        errors.append(f"{where}: intValue must be a decimal string, got {text!r}")
        return text
    if int(text) not in _INT64:
        errors.append(f"{where}: outside the 64-bit range: {text}")
    return int(text)


def _wrapped_list(value: Any) -> list | None:
    """The ``values`` of a kvlistValue or arrayValue; an omitted one is empty."""
    if isinstance(value, dict) and set(value) <= {"values"}:
        values = value.get("values", [])
        return values if isinstance(values, list) else None
    return None


def _value(value: Any, where: str, errors: list[str]) -> Any:
    """Decode one AnyValue."""
    if not isinstance(value, dict):
        return value
    decoded = dict(value)
    if "intValue" in value:
        decoded["intValue"] = _int(value["intValue"], where, errors)
    if (items := _wrapped_list(value.get("kvlistValue"))) is not None:
        decoded["kvlistValue"] = _kvlist(items, f"{where}.kvlistValue", errors)
    if (items := _wrapped_list(value.get("arrayValue"))) is not None:
        decoded["arrayValue"] = [
            _value(item, f"{where}.arrayValue[{n}]", errors)
            for n, item in enumerate(items)
        ]
    return decoded


def _kvlist(items: Any, where: str, errors: list[str]) -> Any:
    """Decode a KeyValue list into an object; reject repeated or malformed keys."""
    if not isinstance(items, list):
        return items
    decoded: dict[str, Any] = {}
    for index, item in enumerate(items):
        if not (
            isinstance(item, dict)
            and set(item) == {"key", "value"}
            and isinstance(item["key"], str)
        ):
            errors.append(f"{where}[{index}]: not an OTLP KeyValue")
        elif item["key"] in decoded:
            errors.append(f"{where}: duplicate key {item['key']!r}")
        else:
            decoded[item["key"]] = _value(
                item["value"], f"{where}.{item['key']}", errors
            )
    return decoded


def decode(line: Any) -> Any:
    """Return the decoded form of one parsed event line (see the module doc).

    Raises :class:`EventError` listing every repeated key, malformed KeyValue
    and bad ``intValue``. ``line`` itself is not changed.
    """
    doc, errors = copy.deepcopy(line), []
    for r, resource_logs in _children(doc, "resourceLogs"):
        resource = (
            resource_logs.get("resource") if isinstance(resource_logs, dict) else None
        )
        if isinstance(resource, dict) and "attributes" in resource:
            where = f"$.resourceLogs[{r}].resource.attributes"
            resource["attributes"] = _kvlist(resource["attributes"], where, errors)
        for s, scope_logs in _children(resource_logs, "scopeLogs"):
            for n, record in _children(scope_logs, "logRecords"):
                if isinstance(record, dict) and "attributes" in record:
                    where = (
                        f"$.resourceLogs[{r}].scopeLogs[{s}].logRecords[{n}].attributes"
                    )
                    record["attributes"] = _kvlist(record["attributes"], where, errors)
    if errors:
        raise EventError(errors)
    return doc


def _relevant(errors: list[ValidationError]) -> list[ValidationError]:
    """Drop an ``unevaluatedProperties`` finding that only repeats deeper ones.

    A record's ``attributes`` count as evaluated only when the branch its
    ``eventName`` selects passes, so every attribute error would also report
    ``attributes`` as unexpected. That finding is dropped when each key it
    covers already has an error of its own; a stray key such as ``body`` stays.
    """
    paths = [tuple(error.absolute_path) for error in errors]

    def repeats(error: ValidationError) -> bool:
        if error.validator != "unevaluatedProperties":
            return False
        here = tuple(error.absolute_path)
        stray = set(error.instance) - set(error.schema.get("properties", {}))
        return all(
            any(path[: len(here) + 1] == (*here, key) for path in paths)
            for key in stray
        )

    return [error for error in errors if not repeats(error)]


def validate(line: Any) -> Any:
    """Decode one parsed event line and validate it against event schema 1.

    Returns the decoded line. Raises :class:`EventError` with every finding,
    each prefixed by its JSON path in the decoded form.
    """
    doc = decode(line)
    errors = _relevant(list(_validator().iter_errors(doc)))
    errors = sorted(f"{_json_path(error)}: {error.message}" for error in errors)
    if errors:
        raise EventError(errors)
    return doc
