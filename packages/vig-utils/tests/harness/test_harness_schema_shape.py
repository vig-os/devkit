"""Schema shape: closed objects and the ADR §2 defaults, pinned whole."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
import yaml
from harness_fixtures import TYPED
from vig_utils.harness.contract import schema, validate_harness

FILES = ("harness", "ownership", "milestones", "now", "events", "items", "judgment")

# The only open keys ADR-harness §2 allows ("Unknown keys fail validation...
# The only exceptions are the two opaque namespaces deliver.settings and x-*").
OPEN_OBJECTS = {
    "harness": {
        "properties/deliver/properties/settings",
        "patternProperties/^x-",
    },
}

ADR = Path(__file__).resolve().parents[4] / "docs/rfcs/ADR-harness.md"


def adr_sketch(text: str) -> str:
    """The first fenced YAML block of ADR-harness §2: the harness.yaml sketch.

    The ADR is the single source of the documented defaults ("every path below
    is the default"), so a drift between ADR and schema fails the test.
    """
    section = text.split("### 2. Consumer config contract", 1)
    match = re.search(r"^```yaml\n(.*?)^```$", section[-1], re.DOTALL | re.MULTILINE)
    if len(section) != 2 or match is None:
        raise AssertionError(f"no §2 harness.yaml sketch found in {ADR}")
    return match[1]


def open_objects(node, path: str = "") -> list[str]:
    """Paths that accept keys the schema does not name and type.

    That is an object whose ``additionalProperties`` is absent, ``true``, ``{}``
    or otherwise untyped, and every ``patternProperties`` entry. An object that
    sets ``unevaluatedProperties: false`` is closed: the event record names its
    ``attributes`` only in the branch its ``eventName`` selects (ADR §3).
    """
    found = []
    if isinstance(node, dict):
        types = node.get("type")
        is_object = types == "object" or (isinstance(types, list) and "object" in types)
        extra = node.get(
            "additionalProperties", node.get("unevaluatedProperties", True)
        )
        typed = isinstance(extra, dict) and any(key in extra for key in TYPED)
        if is_object and extra is not False and not typed:
            found.append(path)
        found += [
            f"{path}/patternProperties/{pattern}".lstrip("/")
            for pattern in node.get("patternProperties", {})
        ]
        for key, child in node.items():
            found += open_objects(child, f"{path}/{key}".lstrip("/"))
    elif isinstance(node, list):
        for index, child in enumerate(node):
            found += open_objects(child, f"{path}/{index}")
    return found


@pytest.mark.parametrize("name", FILES)
def test_every_object_is_closed_except_the_adr_namespaces(name: str):
    assert set(open_objects(schema(name, 1))) == OPEN_OBJECTS.get(name, set())


def test_the_closed_object_walk_catches_an_opened_section():
    mutated = copy.deepcopy(schema("harness", 1))
    mutated["properties"]["context"]["additionalProperties"] = True
    assert "properties/context" in open_objects(mutated)
    del mutated["properties"]["judge"]["properties"]["types"]["additionalProperties"][
        "additionalProperties"
    ]
    assert "properties/judge/properties/types/additionalProperties" in open_objects(
        mutated
    )


@pytest.mark.parametrize(
    ("mutate", "flagged"),
    [
        (
            lambda s: s["properties"]["judge"]["properties"]["types"][
                "additionalProperties"
            ].update(additionalProperties={}),
            "properties/judge/properties/types/additionalProperties",
        ),
        (
            lambda s: s["properties"]["context"].update(additionalProperties=True),
            "properties/context",
        ),
        (
            lambda s: s["properties"]["gate"].update(patternProperties={".*": {}}),
            "properties/gate/patternProperties/.*",
        ),
        (
            lambda s: s["properties"]["batch"].update(
                patternProperties={"^x-": {"type": "object"}}
            ),
            "properties/batch/patternProperties/^x-",
        ),
    ],
)
def test_the_walk_flags_untyped_extras_and_unlisted_patterns(mutate, flagged: str):
    mutated = copy.deepcopy(schema("harness", 1))
    mutate(mutated)
    assert flagged in open_objects(mutated)


def test_defaults_equal_the_adr_sketch():
    expected = yaml.safe_load(adr_sketch(ADR.read_text(encoding="utf-8")))
    expected["changelog"] = []
    minimal = {"contract": 1, "version": "1.0.0"}
    assert validate_harness(minimal).settings == expected


def test_a_missing_sketch_fails_loudly():
    with pytest.raises(AssertionError, match="no §2 harness.yaml sketch"):
        adr_sketch("### 2. Consumer config contract\nno block here\n")


def test_the_walk_catches_an_opened_event_record():
    mutated = copy.deepcopy(schema("events", 1))
    del mutated["$defs"]["record"]["unevaluatedProperties"]
    assert "$defs/record" in open_objects(mutated)
