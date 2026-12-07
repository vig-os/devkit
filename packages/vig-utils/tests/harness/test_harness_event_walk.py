"""The no-free-string walk over the event schema (ADR-harness §3).

§3 forbids free text in events and asserts, by a walk over every event schema:

- every string has an ``enum``, a ``const`` or a ``pattern``;
- every ``pattern`` is anchored (``^…$``) and bounds its length;
- every map is a kvlist whose keys have an ``enum`` or a bounded pattern and
  whose values are typed;
- no attribute allows ``null``.

The walk also requires every value position to be typed (an untyped ``{}``
accepts any string) and every array to carry ``maxItems`` and typed ``items``.
``if`` and ``not`` subschemas only select or forbid, so they are not walked;
but on an object closed by ``unevaluatedProperties: false`` an ``if`` may name
only declared keys, because a key a passing ``if`` names counts as evaluated.

The walk understands a fixed set of keywords (``KEYWORDS``) and flags any other
one, so a schema cannot route a value around it (``patternProperties``,
``prefixItems``, ``anyOf``, ``dependentSchemas`` and the like).

A pattern is anchored when its parsed top level starts with ``^`` and ends with
``$``: ``^a|b$`` is an alternation of ``^a`` and ``b$`` and is not anchored.

A pattern bounds its length when its maximum width is finite, or when the same
schema sets ``maxLength`` (§3 states the context-file id that way: a pattern
plus "at most 255 bytes"). The width comes from the stdlib regex parser, the
one that compiles the pattern.
"""

from __future__ import annotations

import copy
import re._parser as regex_parser
from re._constants import AT, AT_BEGINNING, AT_END, MAXREPEAT

import pytest
from harness_fixtures import TYPED
from vig_utils.harness.contract import schema

SKIPPED = ("if", "not")
# A property no value can satisfy: absent by rule. jsonschema 4 drops the key from
# the error path of a ``false`` subschema, so the schema spells it ``{"not": {}}``.
FORBIDDEN = {"not": {}}
SCHEMA_MAPS = ("properties", "$defs")
SCHEMA_LISTS = ("allOf",)
SCHEMA_VALUES = ("additionalProperties", "items", "propertyNames", "then", "else")
ANNOTATIONS = ("$schema", "$id", "$comment", "title", "description")
BOUNDS = ("required", "minProperties", "maxProperties", "minItems", "maxItems")
BOUNDS += ("uniqueItems", "minLength", "maxLength", "minimum", "maximum")
KEYWORDS = {*ANNOTATIONS, *BOUNDS, *TYPED, *SKIPPED, *SCHEMA_MAPS, *SCHEMA_LISTS}
KEYWORDS |= {*SCHEMA_VALUES, "pattern", "unevaluatedProperties"}
# Positions that hold a value or a key and so must say what they accept.
VALUE_POSITIONS = ("properties", "additionalProperties", "items", "propertyNames")


def _types(node: dict) -> list:
    types = node.get("type", [])
    return types if isinstance(types, list) else [types]


def _pattern_findings(node: dict, path: str) -> list[str]:
    pattern = node["pattern"]
    found = []
    top = list(regex_parser.parse(pattern))
    if len(top) < 2 or top[0] != (AT, AT_BEGINNING) or top[-1] != (AT, AT_END):
        found.append(f"{path}: pattern {pattern!r} is not anchored")
    if (
        regex_parser.parse(pattern).getwidth()[1] >= MAXREPEAT
        and "maxLength" not in node
    ):
        found.append(f"{path}: pattern {pattern!r} does not bound its length")
    return found


def _closed(node: dict) -> bool:
    return (
        node.get("additionalProperties", True) is False
        or node.get("unevaluatedProperties", True) is False
    )


def _map_findings(node: dict, path: str) -> list[str]:
    """An open object is a map: its keys and its values must be constrained."""
    found = []
    keys = node.get("propertyNames", {})
    if not any(key in keys for key in ("enum", "const", "pattern")):
        found.append(f"{path}: map keys have no enum or bounded pattern")
    if not isinstance(node.get("additionalProperties"), dict):
        found.append(f"{path}: map values are not typed")
    return found


def _selector_findings(node: dict, path: str) -> list[str]:
    """Keys an ``if`` names on a closed-by-unevaluated object must be declared."""
    if node.get("unevaluatedProperties", True) is not False:
        return []
    declared = node.get("properties", {})
    selectors = [node, *node.get("allOf", [])]
    return [
        f"{path}: if names {key!r}, which the closed object does not declare"
        for selector in selectors
        for key in selector.get("if", {}).get("properties", {})
        if key not in declared
    ]


def _node_findings(node: dict, path: str) -> list[str]:
    found = [
        f"{path}: unsupported keyword {key!r}" for key in node if key not in KEYWORDS
    ]
    found += _selector_findings(node, path)
    types = _types(node)
    if "null" in types or node.get("const", 0) is None or None in node.get("enum", []):
        found.append(f"{path}: allows null")
    if "string" in types and not any(
        key in node for key in ("enum", "const", "pattern")
    ):
        found.append(f"{path}: string without enum, const or pattern")
    if "pattern" in node:
        found += _pattern_findings(node, path)
    if "object" in types and not _closed(node):
        found += _map_findings(node, path)
    if "array" in types and ("maxItems" not in node or "items" not in node):
        found.append(f"{path}: array without maxItems and items")
    return found


def _typed(child, position: str) -> bool:
    if child is False or child == FORBIDDEN:
        return True
    if not isinstance(child, dict):
        return False
    if position == "propertyNames":
        return any(key in child for key in ("enum", "const", "pattern"))
    return any(key in child for key in TYPED)


def free_strings(node, path: str = "$") -> list[str]:
    """Every place in a schema that would let free text, null or open maps through."""
    if not isinstance(node, dict):
        return []
    found = _node_findings(node, path)
    for key, value in node.items():
        if key in SKIPPED:
            continue
        children = []
        if key in SCHEMA_MAPS and isinstance(value, dict):
            children = [(f"{path}/{key}/{name}", sub) for name, sub in value.items()]
        elif key in SCHEMA_LISTS and isinstance(value, list):
            children = [(f"{path}/{key}/{n}", sub) for n, sub in enumerate(value)]
        elif key in SCHEMA_VALUES:
            children = [(f"{path}/{key}", value)]
        for child_path, child in children:
            if key in VALUE_POSITIONS and not _typed(child, key):
                found.append(f"{child_path}: untyped")
            found += free_strings(child, child_path)
    return found


def _locations(node, keyword: str, path: tuple = ()) -> list[tuple]:
    """Paths (as key tuples) of every ``keyword`` outside ``if``/``not``."""
    found = []
    if isinstance(node, dict):
        if keyword in node:
            found.append((*path, keyword))
        for key, child in node.items():
            if key not in SKIPPED:
                found += _locations(child, keyword, (*path, key))
    elif isinstance(node, list):
        for index, child in enumerate(node):
            found += _locations(child, keyword, (*path, index))
    return found


def _without(path: tuple) -> dict:
    mutated = copy.deepcopy(schema("events", 1))
    node = mutated
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    return mutated


def _node(path: tuple) -> dict:
    node = EVENTS
    for key in path:
        node = node[key]
    return node


def _guards_a_string(path: tuple) -> bool:
    """A constraint on a node typed as non-string (an integer const) guards no text."""
    types = _types(_node(path[:-1]))
    return not types or "string" in types


EVENTS = schema("events", 1)
CONSTRAINTS = [
    location
    for keyword in ("pattern", "enum", "const")
    for location in _locations(EVENTS, keyword)
    if _guards_a_string(location)
]


def test_the_event_schema_has_no_free_string():
    assert free_strings(EVENTS) == []


def test_the_mutations_reach_every_kind_of_constraint():
    stringvalue = ("properties", "stringValue")
    for location in [
        ("$defs", "call_id", *stringvalue, "pattern"),
        ("$defs", "report", "properties", "kvlistValue", "propertyNames", "pattern"),
        ("$defs", "role", *stringvalue, "enum"),
        ("$defs", "service_name", *stringvalue, "const"),
        ("$defs", "record", "properties", "eventName", "enum"),
        ("$defs", "harness.land", "properties", "base", *stringvalue, "enum"),
    ]:
        assert location in CONSTRAINTS


@pytest.mark.parametrize("location", CONSTRAINTS, ids="/".join)
def test_removing_any_pattern_enum_or_const_fails_the_walk(location: tuple):
    assert free_strings(_without(location)) != []


def _defs(mutated: dict) -> dict:
    return mutated["$defs"]


def _file_ids(mutated: dict) -> dict:
    files = _defs(mutated)["context.prefix_changed"]["properties"]["files"]
    return files["properties"]["kvlistValue"]["propertyNames"]


@pytest.mark.parametrize(
    ("mutate", "finding"),
    [
        (
            lambda m: _defs(m)["sha"]["properties"]["stringValue"].update(
                pattern="[0-9a-f]{40}"
            ),
            "is not anchored",
        ),
        (
            lambda m: _defs(m)["sha"]["properties"]["stringValue"].update(
                pattern="^[0-9a-f]+$"
            ),
            "does not bound its length",
        ),
        (
            lambda m: _defs(m)["sha"]["properties"]["stringValue"].update(
                pattern="^[0-9a-f]{40}\\$"
            ),
            "is not anchored",
        ),
        (lambda m: _file_ids(m).pop("maxLength"), "does not bound its length"),
        (lambda m: _defs(m)["sha"]["properties"].update(stringValue={}), "untyped"),
        (lambda m: _defs(m)["sha"]["properties"].update(stringValue=True), "untyped"),
        (
            lambda m: _defs(m)["sha"]["properties"]["stringValue"].update(
                type=["string", "null"]
            ),
            "allows null",
        ),
        (
            lambda m: _defs(m)["share"]["properties"]["doubleValue"].update(
                type=["number", "null"]
            ),
            "allows null",
        ),
        (
            lambda m: _defs(m)["outcome_guard"]["properties"]["stringValue"][
                "enum"
            ].append(None),
            "allows null",
        ),
        (
            lambda m: _defs(m)["report"]["properties"]["kvlistValue"].pop(
                "propertyNames"
            ),
            "map keys have no enum",
        ),
        (
            lambda m: _defs(m)["report"]["properties"]["kvlistValue"].update(
                additionalProperties=True
            ),
            "map values are not typed",
        ),
        (
            lambda m: _defs(m)["rules"]["properties"]["arrayValue"].pop("maxItems"),
            "array without maxItems",
        ),
        (
            lambda m: _defs(m)["rules"]["properties"]["arrayValue"].update(items={}),
            "untyped",
        ),
        (
            lambda m: _defs(m)["report"]["properties"]["kvlistValue"].update(
                propertyNames={"type": "string"}
            ),
            "untyped",
        ),
    ],
)
def test_the_walk_flags_each_kind_of_free_value(mutate, finding: str):
    mutated = copy.deepcopy(EVENTS)
    mutate(mutated)
    assert any(finding in message for message in free_strings(mutated))


def test_the_walk_ignores_selectors_but_not_branches():
    node = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"a": {"const": "x"}},
        "if": {"properties": {"a": {}}},
        "then": {"properties": {"b": {"type": "string"}}},
        "not": {"properties": {"c": {}}},
    }
    assert free_strings(node) == [
        "$/then/properties/b: string without enum, const or pattern"
    ]


@pytest.mark.parametrize(
    ("node", "finding"),
    [
        ({"type": "string", "pattern": "^[a-z]|x$"}, "is not anchored"),
        ({"type": "string", "pattern": "^(a)|(b)$"}, "is not anchored"),
        (
            {
                "type": "object",
                "additionalProperties": False,
                "patternProperties": {"^x$": {}},
            },
            "unsupported keyword 'patternProperties'",
        ),
        (
            {"type": "array", "maxItems": 1, "items": False, "prefixItems": [{}]},
            "unsupported keyword 'prefixItems'",
        ),
        (
            {
                "type": "object",
                "additionalProperties": False,
                "dependentSchemas": {"a": {}},
            },
            "unsupported keyword",
        ),
        ({"anyOf": [{"type": "string"}]}, "unsupported keyword 'anyOf'"),
        (
            {
                "type": "object",
                "unevaluatedProperties": False,
                "properties": {"a": {"const": 1}},
                "allOf": [{"if": {"properties": {"body": {}}}, "then": {}}],
            },
            "if names 'body', which the closed object does not declare",
        ),
    ],
)
def test_the_walk_flags_holes_outside_the_plain_keywords(node: dict, finding: str):
    assert any(finding in message for message in free_strings(node))


def test_an_anchored_alternation_inside_a_group_is_fine():
    assert free_strings({"type": "string", "pattern": "^(a|b)$"}) == []


def test_the_version_pattern_bounds_itself_without_max_length():
    """Prerelease and build segments are bounded, not just the whole string."""
    pattern = EVENTS["$defs"]["version"]["properties"]["stringValue"]["pattern"]
    assert regex_parser.parse(pattern).getwidth()[1] < MAXREPEAT
