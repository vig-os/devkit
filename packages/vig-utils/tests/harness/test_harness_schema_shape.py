"""Schema shape: closed objects and the ADR §2 defaults, pinned whole."""

from __future__ import annotations

import copy

import pytest
import yaml
from vig_utils.harness.contract import schema, validate_harness

FILES = ("harness", "ownership", "milestones", "now")

# The only open objects ADR-harness §2 allows ("Unknown keys fail validation...
# The only exceptions are the two opaque namespaces deliver.settings and x-*").
OPEN_OBJECTS = {
    "harness": {
        "properties/deliver/properties/settings",
        "patternProperties/^x-",
    },
}

# ADR-harness §2, the docs/process/harness.yaml sketch, verbatim ("every path
# below is the default"). Only `changelog` differs: its default is empty.
ADR_SKETCH = """\
contract: 1
version: 1.0.0
changelog: ["1.0.0 (YYYY-MM-DD): first versioned harness"]
harness_files: [docs/process/*, AGENTS.md]   # hashed into harness.files_hash on every event
batch:      {pr_max_changed_lines: 400, pr_max_review_rounds: 3, open_prs_max: 2,
             edge_items_max_per_pr: 2, branch_max_age_hours: 24, gate_target_minutes: 10,
             uncounted: ["*.lock", "**/*.lock", "tests/**", "**/test_*.py"]}
passes:     {triage_max_new_items_per_round: 5, consolidation_every_rounds: 3, rule_of_three: 3}
triage:     {concerns: [correctness, security_privacy, data_integrity, usability, performance],
             urgency: [blocking, attached, next, backlog],          # most urgent first
             floor: {security_privacy: next, data_integrity: next}}
budget:     {progress: 0.75, quality: 0.20, exploration: 0.05}
error_budget: {change_failure_rate_max: 0.15, rework_rate_max: 0.20}
tuning:     {window_prs: 20, min_samples: 5}
tracking:   {dir: docs/tracking, now_source: docs/tracking/now.yaml, sync_issues: false,
             views: {roadmap: docs/ROADMAP.md, matrix: docs/tracking/MATRIX.md,
                     briefs: docs/tracking/briefs, now: docs/NOW.md},
             vocabulary: {kinds: {add: []}, statuses: {add: []}, severities: {add: []}, methods: {add: []}}}
adr:        {dir: docs/adr, name_pattern: '^(\d{4})-[a-z0-9-]+\.md$', ref_prefix: "ADR-",
             index: docs/adr/README.md, amendment_heading: "## Amendment"}
refcheck:   {rules: [R1, R2, R3, R4, R6, R9, R10],   # the seed omits R7; §7 says when to list it
             markdown: {include: ["**/*.md"], exclude: ["CHANGELOG.md"]},
             source_roots: [src, tests, docs],
             probe_index: null,   # {file: docs/probes.md, glob: "probes/**"}; required when R5 is listed
             settings: null}      # {file: config/settings.toml, ref_prefix: "setting:"}; required when R8 is listed
prcheck:    {rules: [scope, edge_items, size_cap, open_pr_cap, context_marker],
             repro_globs: ["tests/**/test_*.py"], repro_markers: [xfail], owners: []}
land:       {head_types: [feature, bugfix, chore]}
context:    {extra_dirs: [], root_max_lines: 90, nested_max_lines: 120, path_max_bytes: null,
             volatile: [docs/NOW.md, docs/tracking/briefs/**], prefix_files: [],
             approval_marker: "Owner-approved-context:"}
events:     {lanes: []}
gate:       {contexts: ["CI Summary"], local_context: harness/ci-local,
             steps: [lint, test, harness-check, precommit], merge_method: squash}
deliver:    {command: null, settings: {}}        # settings: opaque, handed to the hook
judge:      {provider: auto, model: null, min_confidence: 0.85, haiku_samples: 3, types: {}}
"""


def open_objects(node, path: str = "") -> list[str]:
    """Paths of object schemas that accept unknown keys without typing them."""
    found = []
    if isinstance(node, dict):
        types = node.get("type")
        is_object = types == "object" or (isinstance(types, list) and "object" in types)
        extra = node.get("additionalProperties", True)
        if is_object and extra is not False and not isinstance(extra, dict):
            found.append(path)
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
    expected = yaml.safe_load(ADR_SKETCH)
    expected["changelog"] = []
    minimal = {"contract": 1, "version": "1.0.0"}
    assert validate_harness(minimal).settings == expected
