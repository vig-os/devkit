"""Tracking items and ``harness validate`` (ADR-harness §2, §5; test port 5 and 11).

Every case runs against synthetic fixture config. Its docstring names the bypass
it kills.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import yaml
from harness_fixtures import git, write_repo
from vig_utils.harness import contract as contract_module
from vig_utils.harness.cli import main
from vig_utils.harness.config import ConfigError, load_config
from vig_utils.harness.source import GitRef, WorkTree
from vig_utils.harness.tracking import load_tracking, triage_failures

if TYPE_CHECKING:
    from pathlib import Path

ITEMS = "docs/tracking/items.yaml"


def item(key: str, **fields) -> dict:
    """A valid open feature item in milestone m1; ``fields`` override."""
    return {
        "key": key,
        "title": f"Title {key}",
        "kind": "feature",
        "milestone": "m1",
        "areas": ["core"],
        "status": "decided",
        "summary": f"Summary of {key}.",
        "source": ["src/core/a.py"],
        "verify": [{"method": "test", "ref": "tests/core/test_a.py"}],
        **fields,
    }


def edge(key: str, **fields) -> dict:
    """A valid edge item (a bug) with the edge fields filled in."""
    edge_fields = {"kind": "bug", "concern": "correctness", "found_in": "#7"}
    return item(key, **{**edge_fields, "repro": "tests/core/test_a.py", **fields})


def items_yaml(*items: dict) -> str:
    return yaml.safe_dump(list(items), sort_keys=False)


def load(root: Path, harness_extra: str = "", **files: str):
    write_repo(root, harness_extra, **files)
    config = load_config(WorkTree(root))
    return config, load_tracking(WorkTree(root), config)


def errors(root: Path, *items: dict, harness_extra: str = "", **files: str) -> str:
    with pytest.raises(ConfigError) as caught:
        load(root, harness_extra, **{ITEMS: items_yaml(*items)}, **files)
    return "\n".join(caught.value.errors)


def test_items_load_typed_from_every_yaml_file_but_milestones_and_now(tmp_path):
    """Kills: milestones.yaml or the now source parsed as item lists."""
    config, tracking = load(
        tmp_path,
        **{
            ITEMS: items_yaml(item("a", aliases=["old-a"], depends_on=["b"])),
            "docs/tracking/more.yaml": items_yaml(edge("b")),
            "docs/tracking/notes.md": "not items\n",
        },
    )
    a, b = tracking.items
    assert (a.key, a.path, a.areas, a.severity) == ("a", ITEMS, ("core",), None)
    assert (a.aliases, a.depends_on) == (("old-a",), ("b",))
    assert (b.severity, b.concern, b.found_in) == ("deferred", "correctness", "#7")
    assert tracking.resolve("old-a") is a
    assert tracking.resolve("nope") is None
    assert tracking.is_open(a, config.vocabulary)


def test_no_item_files_is_an_empty_tracking(repo: Path):
    config = load_config(WorkTree(repo))
    assert load_tracking(WorkTree(repo), config).items == ()


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ([item("a"), item("a")], "duplicate key or alias 'a'"),
        ([item("a"), item("b", aliases=["a"])], "duplicate key or alias 'a'"),
        ([item("a", aliases=["a"])], "duplicate key or alias 'a'"),
        ([item("a", kind="epic")], "a: kind 'epic' is not in the vocabulary"),
        ([item("a", status="open")], "a: status 'open' is not in the vocabulary"),
        (
            [item("a", verify=[{"method": "proof", "ref": "x"}])],
            "a: verify method 'proof' is not in the vocabulary",
        ),
        ([item("a", milestone="m9")], "a: milestone 'm9' is not in"),
        ([item("a", areas=["ui"])], "a: area 'ui' is not in"),
        ([item("a", source=["srcx/a.py"])], "a: source 'srcx/a.py' is not under"),
        ([item("a", source=["lib/a.py"])], "a: source 'lib/a.py' is not under"),
        ([item("a", depends_on=["ghost"])], "a: depends_on 'ghost' is not an item"),
        ([item("a", depends_on=["a"])], "depends_on cycle: a -> a"),
        (
            [
                item("a", depends_on=["old-b"]),
                item("b", aliases=["old-b"], depends_on=["a"]),
            ],
            "depends_on cycle: a -> b -> a",
        ),
        (
            [item("a", severity="deferred")],
            "a: edge field 'severity' on kind 'feature'",
        ),
        ([item("a", repro="tests/x.py")], "a: edge field 'repro' on kind 'feature'"),
        ([edge("a", severity="huge")], "a: severity 'huge' is not in the vocabulary"),
        ([edge("a", concern="style")], "a: concern 'style' is not in triage.concerns"),
        ([edge("a", found_in="[[ghost]]")], "a: found_in '[[ghost]]' is not an item"),
        ([edge("a", found_in="PR 7")], "does not match"),
        ([item("a", owner="x")], "('owner' was unexpected)"),
        ([{"key": "a"}], "'title' is a required property"),
        ([item("Bad Key")], "does not match"),
    ],
)
def test_invalid_items_fail_closed(tmp_path: Path, items: list, expected: str):
    """Kills: each item-model rule of §2 being skipped or loosened."""
    assert expected in errors(tmp_path, *items)


def test_an_item_file_must_be_a_list(tmp_path: Path):
    """Kills: a mapping file silently read as no items."""
    with pytest.raises(
        ConfigError, match=r"items\.yaml: \$: .* is not of type 'array'"
    ):
        load(tmp_path, **{ITEMS: "key: a\n"})


def test_a_source_root_is_matched_by_whole_segment(tmp_path: Path):
    """Kills: a prefix match letting ``srcx/`` pass as under root ``src``."""
    _, tracking = load(tmp_path, **{ITEMS: items_yaml(item("a", source=["src"]))})
    assert tracking.items[0].source == ("src",)


def test_now_refers_to_items(tmp_path: Path):
    """Kills: a NOW page naming keys that resolve to nothing."""
    now = (
        "updated: 2026-12-07\nfocus: [ghost]\nwaiting: [{key: a, on: owner}, "
        "{key: a, on: phantom}]\nnotes: []\n"
    )
    found = errors(tmp_path, item("a"), now=now)
    assert "docs/tracking/now.yaml: focus 'ghost' is not an item" in found
    assert "waiting on 'phantom' is not owner, external or an item" in found
    assert "on 'owner'" not in found


def test_an_added_edge_kind_takes_edge_fields_and_added_closed_closes(tmp_path):
    """Kills: guards holding their own name lists instead of the merged vocabulary."""
    extra = (
        "tracking: {vocabulary: {kinds: {add: [{name: incident, role: edge}, chore]},"
        " statuses: {add: [{name: wontfix, role: closed}]}}}\n"
    )
    config, tracking = load(
        tmp_path,
        extra,
        **{
            ITEMS: items_yaml(
                edge("a", kind="incident"), item("b", kind="chore", status="wontfix")
            )
        },
    )
    a, b = tracking.items
    assert a.severity == "deferred"
    assert not tracking.is_open(b, config.vocabulary)


def test_a_removed_default_name_is_rejected_by_the_config(tmp_path: Path):
    """Kills: a consumer dropping ``bug`` and orphaning the items written with it."""
    found = errors(
        tmp_path,
        edge("a"),
        harness_extra="tracking: {vocabulary: {kinds: {remove: [bug]}}}\n",
    )
    assert "contract 1 cannot remove or rename a default name" in found


def test_items_are_read_at_a_git_ref(tmp_path: Path):
    """Kills: validate at a base ref reading the working tree's items instead."""
    write_repo(tmp_path, **{ITEMS: items_yaml(item("a"))})
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    (tmp_path / ITEMS).write_text(items_yaml(item("a", kind="epic")))
    source = GitRef(tmp_path, "HEAD")
    assert load_tracking(source, load_config(source)).items[0].kind == "feature"


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ([edge("a", concern=None)], "a: edge item has no concern"),
        (
            [edge("a", concern="security_privacy", milestone="later")],
            "a: urgency 'backlog' is below the triage floor 'next' of concern "
            "'security_privacy'",
        ),
        (
            [edge("a", concern="data_integrity", milestone="later", severity="soon")],
            "below the triage floor 'next'",
        ),
    ],
)
def test_every_filed_edge_item_passes_triage(tmp_path, items, expected):
    """Kills: an edge item filed under its concern's floor, or with no concern."""
    extra = "tracking: {vocabulary: {severities: {add: [{name: soon, urgency: derived}]}}}\n"
    items = [{k: v for k, v in i.items() if v is not None} for i in items]
    config, tracking = load(tmp_path, extra, **{ITEMS: items_yaml(*items)})
    assert expected in "\n".join(triage_failures(config, tracking))


@pytest.mark.parametrize(
    "fields",
    [
        {"concern": "security_privacy"},
        {"concern": "security_privacy", "milestone": "later", "severity": "attached"},
        {"concern": "correctness", "milestone": "later"},
    ],
)
def test_edge_items_at_or_above_the_floor_pass_triage(tmp_path, fields):
    """Kills: a floor that rejects a derived ``next`` or an ``attached`` backlog item."""
    config, tracking = load(tmp_path, **{ITEMS: items_yaml(edge("a", **fields))})
    assert triage_failures(config, tracking) == []


def run(root: Path, capsys, *args: str):
    code = main([*args, "--root", str(root)])
    out, err = capsys.readouterr()
    return code, out, err


def test_validate_and_check_exit_codes(tmp_path: Path, capsys):
    """Kills: ``harness check`` passing an edge item below its triage floor."""
    write_repo(tmp_path, **{ITEMS: items_yaml(item("a"), edge("b"))})
    assert run(tmp_path, capsys, "validate") == (
        0,
        "harness validate: OK (2 items)\n",
        "",
    )
    (tmp_path / ITEMS).write_text(
        items_yaml(edge("b", concern="security_privacy", milestone="later"))
    )
    assert run(tmp_path, capsys, "validate")[0] == 0
    code, _, err = run(tmp_path, capsys, "check")
    assert code == 1
    assert (
        "harness check: docs/tracking/items.yaml: b: urgency 'backlog' is below the triage floor"
        in err
    )
    (tmp_path / ITEMS).write_text(items_yaml(item("a", kind="epic")))
    code, out, err = run(tmp_path, capsys, "validate")
    assert (code, out) == (1, "")
    assert err.endswith("harness validate: FAILED (1 error)\n")
    assert run(tmp_path, capsys, "check")[0] == 1


REQUIRED = (
    *("key", "title", "kind", "milestone", "areas"),
    *("status", "summary", "source", "verify"),
)


@pytest.mark.parametrize("field", REQUIRED)
def test_every_required_item_field_is_required(tmp_path: Path, field: str):
    """Kills: a field dropped from the schema's ``required`` list going unnoticed."""
    raw = {k: v for k, v in item("a").items() if k != field}
    assert f"'{field}' is a required property" in errors(tmp_path, raw)


@pytest.mark.parametrize("field", REQUIRED)
def test_a_field_the_schema_misses_fails_closed_not_with_a_crash(
    tmp_path, monkeypatch, field: str
):
    """Kills: ``_build`` raising a bare KeyError once the schema stops requiring a field."""
    original = contract_module.schema

    def loose(name: str, major: int) -> dict:
        found = original(name, major)
        if name == "items":
            found["items"]["required"].remove(field)
        return found

    monkeypatch.setattr(contract_module, "schema", loose)
    raw = {k: v for k, v in item("a").items() if k != field}
    assert f"item 1: missing field {field!r}" in errors(tmp_path, raw)


def test_a_long_depends_on_chain_is_checked_without_recursion(tmp_path: Path):
    """Kills: a recursive cycle walk dying with RecursionError on a long chain."""
    count = 5000
    chain = [item(f"k{n}", depends_on=[f"k{(n + 1) % count}"]) for n in range(count)]
    found = errors(tmp_path, *chain)
    assert found.count("depends_on cycle: k0 -> k1 -> k2") == 1
    assert found.endswith("k4999 -> k0")


@pytest.mark.parametrize(
    ("status", "is_open"),
    [
        *((s, True) for s in ("idea", "evidence", "decided", "in-progress")),
        *((s, False) for s in ("done", "rejected")),
    ],
)
def test_only_closed_role_statuses_are_closed(tmp_path: Path, status, is_open):
    """Kills: open/closed read from a hard-coded list or inverted."""
    config, tracking = load(tmp_path, **{ITEMS: items_yaml(item("a", status=status))})
    assert tracking.is_open(tracking.items[0], config.vocabulary) is is_open


def test_a_node_on_two_cycles_is_reported_once_per_cycle(tmp_path: Path):
    """Kills: a cycle walk that stops at the first cycle through a shared node, or repeats one."""
    found = errors(
        tmp_path,
        item("a", depends_on=["b", "c"]),
        item("b", depends_on=["a"]),
        item("c", depends_on=["a"]),
    ).splitlines()
    cycles = [line.split(": ", 2)[-1] for line in found if "depends_on cycle" in line]
    assert cycles == ["a -> b -> a", "a -> c -> a"]


# --- mutation-found cases (#2121 slice 5d) --------------------------------------


def test_errors_name_their_file_and_every_cycle(tmp_path: Path):
    """Kills: a cycle reported without its file, a cycle off the first item's
    path looping forever or missed, and a milestone error naming another file."""
    found = errors(
        tmp_path,
        item("a", depends_on=["b"]),
        item("b"),
        item("c", depends_on=["d"]),
        item("d", depends_on=["e"]),
        item("e", depends_on=["d"]),
        item("f", milestone="m9"),
    ).splitlines()
    assert (
        f"{ITEMS}: f: milestone 'm9' is not in docs/tracking/milestones.yaml" in found
    )
    assert f"{ITEMS}: depends_on cycle: d -> e -> d" in found


def test_found_in_may_reference_an_item(tmp_path: Path):
    """Kills: a found_in '[[key]]' resolved with the wrong slice, so a valid
    reference to the item a bug was found in fails."""
    _, tracking = load(
        tmp_path, **{ITEMS: items_yaml(item("a"), edge("b", found_in="[[a]]"))}
    )
    assert [i.found_in for i in tracking.items] == [None, "[[a]]"]


def test_every_invalid_item_file_is_reported(tmp_path: Path):
    """Kills: the first invalid item file hiding the errors of the ones after it,
    or a later one's replacing them."""
    bad = items_yaml({"key": "a"})
    found = errors(tmp_path, {"key": "a"}, **{"docs/tracking/more.yaml": bad})
    assert f"{ITEMS}: " in found
    assert "docs/tracking/more.yaml: " in found


def test_a_field_of_the_wrong_type_fails_closed_not_with_a_crash(tmp_path, monkeypatch):
    """Kills: _build's TypeError (a schema no longer typing a field) reported
    without its item and cause."""
    original = contract_module.schema

    def loose(name: str, major: int) -> dict:
        found = original(name, major)
        if name == "items":
            found["items"]["properties"]["areas"] = {}
        return found

    monkeypatch.setattr(contract_module, "schema", loose)
    found = errors(tmp_path, item("a", areas=5))
    assert f"{ITEMS}: item 1: malformed field: 'int' object is not iterable" in found


def test_now_names_the_field_and_resolves_every_reference(tmp_path: Path):
    """Kills: a valid focus key or a waiting-on-item reported as unknown, or an
    unknown waiting key reported under another field."""
    now = "updated: 2026-12-07\nfocus: [a]\nwaiting: [{key: ghost, on: a}]\nnotes: []\n"
    assert errors(tmp_path, item("a"), now=now) == (
        "docs/tracking/now.yaml: waiting 'ghost' is not an item"
    )


def test_triage_reads_every_item_after_a_non_edge_one(tmp_path: Path):
    """Kills: the first non-edge item ending triage, so no edge item is checked."""
    raw = {k: v for k, v in edge("b").items() if k != "concern"}
    config, tracking = load(tmp_path, **{ITEMS: items_yaml(item("a"), raw)})
    assert triage_failures(config, tracking) == [
        f"{ITEMS}: b: edge item has no concern"
    ]
