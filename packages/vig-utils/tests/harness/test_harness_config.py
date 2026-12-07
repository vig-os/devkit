"""Loader and schema tests for the harness config contract (ADR-harness §2)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from harness_fixtures import git, write_repo
from vig_utils.harness import config as config_module
from vig_utils.harness.config import ConfigError, Contract, load_config
from vig_utils.harness.source import GitRef, WorkTree

if TYPE_CHECKING:
    from pathlib import Path


def errors_of(root: Path, source=None) -> str:
    with pytest.raises(ConfigError) as caught:
        load_config(source or WorkTree(root))
    return "\n".join(caught.value.errors)


def test_minimal_config_loads_typed_with_documented_defaults(repo: Path):
    config = load_config(WorkTree(repo))
    assert config.contract == Contract(1, 0)
    assert config.version == "1.0.0"
    assert config.harness["batch"]["pr_max_changed_lines"] == 400
    assert config.harness["tracking"]["dir"] == "docs/tracking"
    assert config.harness["refcheck"]["rules"] == [
        *("R1", "R2", "R3", "R4", "R6", "R9", "R10")
    ]
    assert config.harness["deliver"] == {"command": None, "settings": {}}
    assert config.ownership.areas == ("core", "docs")
    assert config.ownership.area_paths == {"docs": ("docs/guide/**",)}
    assert [m.id for m in config.milestones] == ["m1", "later"]
    assert config.milestones[1].backlog is True
    assert config.now["updated"] == "2026-12-07"
    (adr,) = config.adrs
    assert (adr.path, adr.number, adr.status) == (
        "docs/adr/0001-core-layout.md",
        "0001",
        "accepted",
    )
    assert adr.scope == ("src/core/**", "tests/core/**")
    assert adr.areas == ("core",)
    assert adr.live is True
    assert config.warnings == ()


def test_contract_minor_and_opaque_namespaces_are_accepted(tmp_path: Path):
    write_repo(
        tmp_path,
        harness='contract: "1.0"\nversion: 2.3.4-rc.1\n',
        harness_extra="""\
        x-team: {anything: [1, 2]}
        deliver: {command: ./deliver.sh, settings: {free: {form: true}}}
        """,
    )
    config = load_config(WorkTree(tmp_path))
    assert config.contract == Contract(1, 0)
    assert config.harness["x-team"] == {"anything": [1, 2]}


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ("bogus: 1\n", "$: Additional properties are not allowed ('bogus'"),
        ("batch: {pr_max_lines: 3}\n", "$.batch: Additional properties"),
        ("batch: {pr_max_changed_lines: '400'}\n", "'400' is not of type 'integer'"),
        ("batch: {pr_max_changed_lines: 0}\n", "0 is less than the minimum of 1"),
        ("budget: {progress: 1.5}\n", "$.budget.progress: 1.5 is greater than"),
        ("x-team: 3\n", "$.x-team: 3 is not of type 'object'"),
        ("refcheck: {rules: [R11]}\n", "'R11' is not one of"),
        ("tracking: {dir: ../elsewhere}\n", "$.tracking.dir: '../elsewhere' does not"),
        ("adr: {name_pattern: '^\\d{4}\\.md$'}\n", "adr.name_pattern: needs a group"),
        ("refcheck: {rules: [R5]}\n", "refcheck.rules lists R5 but probe_index"),
        ("refcheck: {rules: [R8]}\n", "refcheck.rules lists R8 but settings"),
    ],
)
def test_harness_yaml_rejections(tmp_path: Path, extra: str, expected: str):
    write_repo(tmp_path, harness_extra=extra)
    assert expected in errors_of(tmp_path)


def test_listed_rule_with_its_inputs_configured_passes(tmp_path: Path):
    write_repo(
        tmp_path,
        harness_extra="refcheck: {rules: [R5], probe_index: {file: p.md, glob: 'p/**'}}\n",
    )
    assert load_config(WorkTree(tmp_path)).harness["refcheck"]["rules"] == ["R5"]


@pytest.mark.parametrize(
    ("harness", "expected"),
    [
        ("version: 1.0.0\n", "'contract' is a required property"),
        ("contract: 1\n", "'version' is a required property"),
        ("contract: 1\nversion: '1.0'\n", "'1.0' does not match"),
        ("contract: 2\nversion: 1.0.0\n", "contract 2 is newer than this devkit"),
        ("contract: 0\nversion: 1.0.0\n", "contract 0 is not read by this devkit"),
        ('contract: "1.1"\nversion: 1.0.0\n', "contract 1.1 is newer than this devkit"),
        ("contract: 1.0\nversion: 1.0.0\n", "quote it"),
        ("contract: one\nversion: 1.0.0\n", "contract: 'one' is not"),
    ],
)
def test_wrong_contract_or_version_is_rejected(tmp_path: Path, harness, expected):
    write_repo(tmp_path, harness=harness)
    assert expected in errors_of(tmp_path)


def test_previous_contract_major_reads_with_a_deprecation_warning(
    repo: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(config_module, "NEWEST_MINOR", {1: 0, 2: 0})
    config = load_config(WorkTree(repo))
    assert config.contract == Contract(1, 0)
    assert config.warnings == (
        "docs/process/harness.yaml: contract 1 is deprecated; this devkit reads "
        "contract 2 and drops 1 in its next major",
    )


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"harness": None}, "docs/process/harness.yaml: not found"),
        ({"ownership": None}, "docs/process/ownership.yaml: not found"),
        ({"milestones": None}, "docs/tracking/milestones.yaml: not found"),
        ({"now": None}, "docs/tracking/now.yaml: not found"),
        ({"harness": "contract: 1\ncontract: 1\n"}, "duplicate YAML key 'contract'"),
        ({"harness": "contract: [1\n"}, "docs/process/harness.yaml: invalid YAML"),
        ({"ownership": "areas: []\n"}, "$.areas: [] should be non-empty"),
        ({"ownership": "areas: [a]\nowner: x\n"}, "('owner' was unexpected)"),
        ({"ownership": "areas: [a]\npaired_tests: [t.py]\n"}, "'t.py' does not match"),
        ({"ownership": "areas: [a]\narea_paths: {b: [x]}\n"}, "area 'b' is not in"),
        ({"milestones": "- {id: m, title: A}\n- {id: m, title: B}\n"}, "duplicate"),
        ({"milestones": "- {id: m}\n"}, "'title' is a required property"),
        ({"now": "updated: 2026-13-45\nfocus: []\nwaiting: []\nnotes: []\n"}, "date"),
        (
            {"now": "updated: 2026-12-07\nfocus: [Bad Key]\nwaiting: []\nnotes: []\n"},
            "'Bad Key' does not match",
        ),
        (
            {
                "now": "updated: 2026-12-07\nmilestone: m9\nfocus: []\nwaiting: []\n"
                "notes: []\n"
            },
            "milestone 'm9' is not in docs/tracking/milestones.yaml",
        ),
    ],
)
def test_other_config_files_are_validated(tmp_path: Path, files, expected):
    write_repo(tmp_path, **files)
    assert expected in errors_of(tmp_path)


def test_errors_are_collected_across_files(tmp_path: Path):
    write_repo(tmp_path, harness_extra="bogus: 1\n", ownership="areas: []\n")
    errors = errors_of(tmp_path)
    assert "docs/process/harness.yaml: $: Additional" in errors
    assert "docs/process/ownership.yaml: $.areas" in errors


def test_reads_config_at_a_git_ref_independently_of_the_working_tree(repo: Path):
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    (repo / "docs/process/harness.yaml").write_text("contract: 1\nbogus: 1\n")
    (repo / "docs/adr/0001-core-layout.md").unlink()

    at_head = load_config(GitRef(repo, "HEAD"))
    assert at_head.version == "1.0.0"
    assert [adr.number for adr in at_head.adrs] == ["0001"]
    assert "Additional properties" in errors_of(repo)


def test_a_bad_git_ref_fails_closed(repo: Path):
    git(repo, "init", "-q", "-b", "main")
    with pytest.raises(ConfigError, match="cannot resolve git ref 'no-such-ref'"):
        GitRef(repo, "no-such-ref")


def test_adr_headers_tolerate_a_blank_line_after_the_title_and_dash_values(
    tmp_path: Path,
):
    write_repo(
        tmp_path,
        adr="# Title\n\n- Status: superseded by 0002\n- Scope: —\n- Areas: —\n\nx\n",
        **{
            "docs/adr/0002-next.md": "# Next\n- Status: proposed\n- Areas: core, docs\n"
        },
    )
    first, second = load_config(WorkTree(tmp_path)).adrs
    assert (first.status, first.scope, first.areas, first.live) == (
        "superseded by 0002",
        (),
        (),
        False,
    )
    assert (second.scope, second.areas, second.live) == ((), ("core", "docs"), True)
