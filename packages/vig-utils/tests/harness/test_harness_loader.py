"""The harness config loader: files, YAML, cross-file rules, ADRs, git refs (§2, §5)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from harness_fixtures import git, write_repo
from vig_utils.harness.config import ConfigError, Contract, load_config
from vig_utils.harness.source import GitRef, WorkTree

if TYPE_CHECKING:
    from pathlib import Path


def errors_of(root: Path) -> str:
    with pytest.raises(ConfigError) as caught:
        load_config(WorkTree(root))
    return "\n".join(caught.value.errors)


def test_minimal_config_loads_typed(repo: Path):
    config = load_config(WorkTree(repo))
    assert (config.contract, config.version, config.warnings) == (
        Contract(1, 0),
        "1.0.0",
        (),
    )
    assert config.harness["batch"]["pr_max_changed_lines"] == 400
    assert config.vocabulary.edge_kinds == frozenset({"gap", "bug"})
    assert config.ownership.areas == ("core", "docs")
    assert config.ownership.area_paths == {"docs": ("docs/guide/**",)}
    assert config.ownership.surface == ()
    assert [(m.id, m.backlog) for m in config.milestones] == [
        ("m1", False),
        ("later", True),
    ]
    assert config.now["updated"] == "2026-12-07"
    (adr,) = config.adrs
    assert (adr.path, adr.number, adr.status, adr.live) == (
        "docs/adr/0001-core-layout.md",
        "0001",
        "accepted",
        True,
    )
    assert (adr.scope, adr.areas) == (("src/core/**", "tests/core/**"), ("core",))


def test_paths_follow_the_harness_config(tmp_path: Path):
    write_repo(
        tmp_path,
        harness_extra="tracking: {dir: plan, now_source: plan/state.yaml}\n"
        "adr: {dir: decisions}\n",
        milestones=None,
        now=None,
        adr=None,
        **{
            "plan/milestones.yaml": "- {id: m1, title: First}\n",
            "plan/state.yaml": "updated: 2026-12-07\nfocus: []\nwaiting: []\nnotes: []\n",
            "decisions/0042-x.md": "# X\n- Status: proposed\n",
        },
    )
    config = load_config(WorkTree(tmp_path))
    assert [adr.path for adr in config.adrs] == ["decisions/0042-x.md"]


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"harness": None}, "docs/process/harness.yaml: not found"),
        ({"ownership": None}, "docs/process/ownership.yaml: not found"),
        ({"milestones": None}, "docs/tracking/milestones.yaml: not found"),
        ({"now": None}, "docs/tracking/now.yaml: not found"),
        ({"harness": "contract: 1\ncontract: 1\n"}, "duplicate YAML key 'contract'"),
        ({"harness": "contract: [1\n"}, "docs/process/harness.yaml: invalid YAML"),
        ({"harness": "contract: 1.0\nversion: 1.0.0\n"}, 'quote it as "1.0"'),
        ({"ownership": "areas: [a]\nowner: x\n"}, "('owner' was unexpected)"),
        (
            {"milestones": "- {id: m, title: A}\n- {id: m, title: B}\n"},
            "docs/tracking/milestones.yaml: duplicate milestone id 'm'",
        ),
        (
            {"now": "updated: 2026-13-45\nfocus: []\nwaiting: []\nnotes: []\n"},
            "'2026-13-45' is not a 'date'",
        ),
        (
            {
                "now": "updated: 2026-12-07\nmilestone: m9\nfocus: []\nwaiting: []\n"
                "notes: []\n"
            },
            "docs/tracking/now.yaml: milestone 'm9' is not in "
            "docs/tracking/milestones.yaml",
        ),
        ({"docs/process/harness.yaml": b"\xff"}, "not UTF-8"),
    ],
)
def test_file_level_failures_fail_closed(tmp_path: Path, files, expected):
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


def test_a_file_missing_at_the_ref_is_not_read_from_the_working_tree(repo: Path):
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "docs/process")
    git(repo, "commit", "-q", "-m", "partial")
    with pytest.raises(ConfigError, match="milestones.yaml: not found"):
        load_config(GitRef(repo, "HEAD"))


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
            "docs/adr/0002-next.md": "# Next\n- Status: proposed\n- Areas: core, docs\n",
            "docs/adr/notes.md": "# Not an ADR\n- Areas: ghost\n",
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


def test_adr_header_stops_at_the_first_blank_line_after_the_bullets(tmp_path: Path):
    write_repo(
        tmp_path,
        adr="# T\n- Status: accepted\n\n- Areas: core\n- Scope: `src/**`\n",
    )
    (adr,) = load_config(WorkTree(tmp_path)).adrs
    assert (adr.areas, adr.scope) == ((), ())


@pytest.mark.parametrize("empty", ["- Scope:", "- Scope:   "])
def test_an_empty_header_value_does_not_end_the_header(tmp_path: Path, empty: str):
    """Kills: ``- Scope:`` ending the header, so R9 blames Areas instead of Scope."""
    write_repo(tmp_path, adr=f"# T\n- Status: accepted\n{empty}\n- Areas: core\n\nx\n")
    (adr,) = load_config(WorkTree(tmp_path)).adrs
    assert (adr.status, adr.scope, adr.areas) == ("accepted", (), ("core",))


def test_yaml_reads_booleans_the_yaml_1_2_way(tmp_path: Path):
    """Kills: ``on: owner`` read as the YAML 1.1 boolean key True, and ``yes`` as true."""
    write_repo(
        tmp_path,
        now="updated: 2026-12-07\nfocus: []\nwaiting: [{key: a, on: owner}]\nnotes: []\n",
    )
    assert load_config(WorkTree(tmp_path)).now["waiting"] == [
        {"key": "a", "on": "owner"}
    ]
    write_repo(tmp_path, harness_extra="tracking: {sync_issues: yes}\n")
    assert "$.tracking.sync_issues: 'yes' is not of type 'boolean'" in errors_of(
        tmp_path
    )
