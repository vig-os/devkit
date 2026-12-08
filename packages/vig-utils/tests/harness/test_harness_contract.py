"""Config contract 1: schemas, defaults and the contract reading rules (ADR-harness §2)."""

from __future__ import annotations

import json
import sys
import textwrap

import pytest
import yaml
from jsonschema import Draft202012Validator
from vig_utils.harness import contract as contract_module
from vig_utils.harness.contract import (
    ConfigError,
    Contract,
    schema,
    validate_document,
    validate_harness,
)

MINIMAL = "contract: 1\nversion: 1.0.0\n"
NOW = {"updated": "2026-12-07", "focus": [], "waiting": [], "notes": []}


def harness_doc(extra: str = "", head: str = MINIMAL):
    return yaml.safe_load(head + textwrap.dedent(extra))


def errors_of(call, *args) -> str:
    with pytest.raises(ConfigError) as caught:
        call(*args)
    return "\n".join(caught.value.errors)


def test_minimal_harness_is_valid_with_documented_defaults():
    harness = validate_harness(harness_doc())
    assert (harness.contract, harness.version, harness.warnings) == (
        Contract(1, 0),
        "1.0.0",
        (),
    )
    settings = harness.settings
    assert settings["batch"]["pr_max_changed_lines"] == 400
    assert settings["tracking"]["views"]["now"] == "docs/NOW.md"
    assert settings["refcheck"]["rules"] == [
        *("R1", "R2", "R3", "R4", "R6", "R9", "R10")
    ]
    assert settings["deliver"] == {"command": None, "settings": {}}
    assert settings["judge"]["model"] is None


def test_filled_defaults_satisfy_the_schema_itself():
    settings = validate_harness(harness_doc()).settings
    assert list(Draft202012Validator(schema("harness", 1)).iter_errors(settings)) == []


def test_contract_minor_and_opaque_namespaces_are_accepted():
    doc = harness_doc(
        """\
        x-team: {anything: [1, 2]}
        deliver: {command: ./deliver.sh, settings: {free: {form: true}}}
        """,
        head='contract: "1.0"\nversion: 2.3.4-rc.1\n',
    )
    harness = validate_harness(doc)
    assert harness.contract == Contract(1, 0)
    assert harness.settings["x-team"] == {"anything": [1, 2]}


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ("bogus: 1\n", "$: Additional properties are not allowed ('bogus' was"),
        ("batch: {pr_max_lines: 3}\n", "$.batch: Additional properties"),
        ("batch: {pr_max_changed_lines: '400'}\n", "'400' is not of type 'integer'"),
        ("batch: {pr_max_changed_lines: 0}\n", "0 is less than the minimum of 1"),
        ("budget: {progress: 1.5}\n", "$.budget.progress: 1.5 is greater than"),
        ("x-team: 3\n", "$.x-team: 3 is not of type 'object'"),
        ("refcheck: {rules: [R11]}\n", "'R11' is not one of"),
        ("tracking: {dir: ../elsewhere}\n", "$.tracking.dir: '../elsewhere' does not"),
        # ADR §7: prefix files are compared with git's paths, so only the
        # normalised spelling is accepted (#2124).
        *(
            (f"context: {{prefix_files: ['{p}']}}\n", f"'{p}' does not match")
            for p in ("./docs/x.md", "docs/./x.md", "docs//x.md", "docs/", ".")
        ),
        # ADR §5: `land` refuses release heads; `release` is not accepted.
        (
            "land: {head_types: [release]}\n",
            "$.land.head_types[0]: 'release' should not",
        ),
        ("judge: {provider: gpt}\n", "'gpt' is not one of"),
        # ADR §5: prcheck.owners holds GitHub logins.
        ("prcheck: {owners: [-bad]}\n", "'-bad' does not match"),
        (
            "triage: {urgency: [blocking, attached, next, backlog, derived]}\n",
            "triage.urgency: 'derived' is reserved",
        ),
        # ADR §5 R10: the amendment heading is one unindented ATX heading line,
        # the exact text an amendment's first line starts with (#2177).
        *(
            (
                f"adr: {{amendment_heading: {heading}}}\n",
                f"$.adr.amendment_heading: {text!r} does not match",
            )
            for heading, text in (
                ("Amendment", "Amendment"),
                ("'#Amendment'", "#Amendment"),
                ("'####### Amendment'", "####### Amendment"),
                ("' ## Amendment'", " ## Amendment"),
                ('"## Amendment\\n"', "## Amendment\n"),
                ("'## '", "## "),
            )
        ),
        ("adr: {name_pattern: '^\\d{4}\\.md$'}\n", "adr.name_pattern: needs a group"),
        ("adr: {name_pattern: '('}\n", "adr.name_pattern: invalid regex"),
        ("refcheck: {rules: [R5]}\n", "refcheck.rules lists R5 but probe_index"),
        ("refcheck: {rules: [R8]}\n", "refcheck.rules lists R8 but settings"),
    ],
)
def test_harness_yaml_rejections(extra: str, expected: str):
    message = errors_of(validate_harness, harness_doc(extra))
    assert message.startswith("docs/process/harness.yaml: ")
    assert expected in message


# Every character str.splitlines() ends a line at (\n, \r, \v, \f, \x1c-\x1e,
# \x85, \u2028, \u2029): R10 reads ADR lines with it, so an amendment heading
# holding one could never equal a line.
LINE_BREAKS = [
    c for c in map(chr, range(sys.maxunicode + 1)) if len(f"a{c}b".splitlines()) == 2
]


@pytest.mark.parametrize("brk", LINE_BREAKS, ids=lambda c: f"U+{ord(c):04X}")
def test_an_amendment_heading_with_a_line_break_is_rejected(brk: str):
    """Kills: an amendment heading holding a character splitlines() breaks at
    loading, so no ADR line can ever match it (#2177)."""
    for heading in (f"## Amendment{brk}x", f"## Amendment{brk}"):
        doc = harness_doc(f"adr: {{amendment_heading: {json.dumps(heading)}}}\n")
        message = errors_of(validate_harness, doc)
        assert f"$.adr.amendment_heading: {heading!r} does not match" in message


def test_listed_rule_with_its_inputs_configured_passes():
    doc = harness_doc(
        "refcheck: {rules: [R5], probe_index: {file: p.md, glob: 'p/**'}}\n"
    )
    assert validate_harness(doc).settings["refcheck"]["rules"] == ["R5"]


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        ("version: 1.0.0\n", "'contract' is a required property"),
        ("contract: 1\n", "'version' is a required property"),
        ("contract: 1\nversion: '1.0'\n", "'1.0' does not match"),
        ("contract: 2\nversion: 1.0.0\n", "contract 2 is newer than this devkit"),
        ("contract: 0\nversion: 1.0.0\n", "contract 0 is not read by this devkit"),
        ('contract: "1.1"\nversion: 1.0.0\n', "contract 1.1 is newer than this devkit"),
        ("contract: 1.0\nversion: 1.0.0\n", 'quote it as "1.0"'),
        ("contract: one\nversion: 1.0.0\n", "contract: 'one' is not"),
        ("contract: true\nversion: 1.0.0\n", "contract: True is not"),
        (
            'contract: "0.1"\nversion: 1.0.0\n',
            "contract 0.1 is not read by this devkit",
        ),
    ],
)
def test_wrong_contract_or_version_is_rejected(head: str, expected: str):
    assert expected in errors_of(validate_harness, harness_doc(head=head))


def test_previous_contract_major_validates_with_a_deprecation_warning(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(contract_module, "NEWEST_MINOR", {1: 0, 2: 0})
    harness = validate_harness(harness_doc())
    assert harness.contract == Contract(1, 0)
    assert harness.warnings == (
        "docs/process/harness.yaml: contract 1 is deprecated; this devkit reads "
        "contract 2 and drops 1 in its next major",
    )


def test_valid_documents_get_their_defaults():
    ownership = validate_document("ownership", {"areas": ["core"]}, "o.yaml", 1)
    assert ownership == {
        "areas": ["core"],
        "area_paths": {},
        "always_allowed": [],
        "shared": [],
        "paired_tests": [],
        "surface": [],
    }
    milestones = validate_document(
        "milestones", [{"id": "m", "title": "M"}], "m.yaml", 1
    )
    assert milestones == [{"id": "m", "title": "M", "backlog": False}]
    assert (
        validate_document("now", dict(NOW, milestone="m"), "n.yaml", 1)["focus"] == []
    )


@pytest.mark.parametrize(
    ("name", "doc", "expected"),
    [
        ("ownership", {"areas": []}, "o.yaml: $.areas: [] should be non-empty"),
        ("ownership", {"areas": ["a"], "owner": "x"}, "('owner' was unexpected)"),
        ("ownership", {"areas": ["a"], "paired_tests": ["t.py"]}, "'t.py' does not"),
        ("ownership", {"areas": ["a"], "shared": ["/abs/**"]}, "'/abs/**' does not"),
        ("ownership", {"areas": ["a"], "area_paths": {"b": ["x"]}}, "area 'b' is not"),
        (
            "milestones",
            [{"id": "m", "title": "A"}, {"id": "m", "title": "B"}],
            "o.yaml: duplicate milestone id 'm'",
        ),
        ("milestones", [{"id": "m"}], "'title' is a required property"),
        ("milestones", [{"id": "../x", "title": "T"}], "'../x' does not match"),
        ("now", dict(NOW, **{"x-team": {}}), "('x-team' was unexpected)"),
        ("ownership", {"areas": ["a"], "x-team": {}}, "('x-team' was unexpected)"),
        ("milestones", {"id": "m"}, "is not of type 'array'"),
        ("now", dict(NOW, updated="2026-13-45"), "'2026-13-45' is not a 'date'"),
        ("now", dict(NOW, focus=["Bad Key"]), "'Bad Key' does not match"),
        ("now", dict(NOW, waiting=[{"key": "k"}]), "'on' is a required property"),
        ("now", {"updated": "2026-12-07"}, "'focus' is a required property"),
    ],
)
def test_document_rejections(name: str, doc, expected: str):
    assert expected in errors_of(validate_document, name, doc, "o.yaml", 1)


def test_errors_are_collected_not_first_only():
    doc = harness_doc("bogus: 1\nbatch: {open_prs_max: 0}\n")
    errors = errors_of(validate_harness, doc).splitlines()
    assert len(errors) == 2


def test_validation_does_not_change_the_callers_documents():
    doc = harness_doc()
    validate_harness(doc)
    assert doc == {"contract": 1, "version": "1.0.0"}
    ownership = {"areas": ["core"]}
    validate_document("ownership", ownership, "o.yaml", 1)
    assert ownership == {"areas": ["core"]}


def test_judge_model_is_not_normalised_here():
    """#2120 decides model-id normalisation; the contract only types it."""
    doc = harness_doc("judge: {model: Claude-Model_X}\n")
    assert validate_harness(doc).settings["judge"]["model"] == "Claude-Model_X"
