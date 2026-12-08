"""``harness prcheck`` edge items, surface and caps (ADR-harness §5; test port 5-7).

Every case runs against the synthetic repo of :mod:`prcheck_fixtures`; its
docstring names the bypass it kills. ``gh`` is a fake script on ``PATH``: no
test touches the network.
"""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import pytest
from prcheck_fixtures import (
    BASE_ITEMS,
    BUG_TEST,
    ITEMS,
    MARKED,
    ROADMAP,
    advance_base,
    bug,
    change,
    failures,
    item,
    items,
    last_event,
    last_resource,
    make,
    without_gh,
)
from vig_utils.harness import prcheck
from vig_utils.harness.cli import main

if TYPE_CHECKING:
    from pathlib import Path

NEW_BUG = "tests/core/test_new_bug.py"


def file_bug(root: Path, *extra: dict, **files: str) -> None:
    change(root, **{ITEMS: items(*extra)}, **files)


# --- 5. edge items ------------------------------------------------------------


def test_edge_items_need_concern_found_in_and_repro(tmp_path, capsys):
    """Kills: filing a bug nobody can triage, trace or reproduce."""
    make(tmp_path, "edge_items")
    bare = bug("new-bug") | {"concern": None, "found_in": None, "repro": None}
    file_bug(tmp_path, {k: v for k, v in bare.items() if v is not None})
    assert failures(tmp_path, capsys, "File.") == [
        f"edge_items: {ITEMS}: new-bug: missing {field}"
        for field in ("concern", "found_in", "repro")
    ]


@pytest.mark.parametrize(
    ("repro", "content", "message"),
    [
        (
            "src/core/repro.py",
            None,
            "repro src/core/repro.py does not match prcheck.repro_globs",
        ),
        (NEW_BUG, None, f"repro {NEW_BUG} does not exist"),
        (
            NEW_BUG,
            "@xfail\n# [[new-bug]]\n",
            f"repro {NEW_BUG} has no line "
            "with a prcheck.repro_markers marker (xfail) citing [[new-bug]]",
        ),
        (
            NEW_BUG,
            "@xfailing [[new-bug]]\n",
            f"repro {NEW_BUG} has no line "
            "with a prcheck.repro_markers marker (xfail) citing [[new-bug]]",
        ),
        (
            NEW_BUG,
            "@xfail [[new-bug-2]]\n",
            f"repro {NEW_BUG} has no line "
            "with a prcheck.repro_markers marker (xfail) citing [[new-bug]]",
        ),
    ],
)
def test_the_repro_file_exists_and_carries_a_one_line_marker(
    tmp_path, capsys, repro, content, message
):
    """Kills: a repro that is missing, not a test, or not tied to its item."""
    make(tmp_path, "edge_items")
    files = {repro: content} if content else {}
    file_bug(tmp_path, bug("new-bug", repro), **files)
    assert failures(tmp_path, capsys, "File.") == [
        f"edge_items: {ITEMS}: new-bug: {message}"
    ]


def test_an_open_items_repro_cannot_be_deleted_but_a_closed_ones_can(tmp_path, capsys):
    """Kills: deleting the xfail test of a still-open bug."""
    make(tmp_path, "edge_items")
    change(tmp_path, **{BUG_TEST: None})
    assert failures(tmp_path, capsys, "Implements: [[bug-old]]") == [
        f"edge_items: {ITEMS}: bug-old: repro {BUG_TEST} does not exist"
    ]
    closed = [*BASE_ITEMS[:-1], bug("bug-old", status="done")]
    change(tmp_path, **{ITEMS: items(base=closed)})
    assert failures(tmp_path, capsys, "Implements: [[bug-old]]") == []


def test_edge_fields_on_a_non_edge_kind_fail(tmp_path, capsys):
    """Kills: a feature carrying a severity to dodge the edge filing rules."""
    make(tmp_path, "edge_items")
    file_bug(tmp_path, item("feat", severity="blocking"))
    assert failures(tmp_path, capsys, "File.") == [
        f"{ITEMS}: feat: edge field 'severity' on kind 'feature'"
    ]


def test_a_concern_is_never_filed_below_its_floor(tmp_path, capsys):
    """Kills: a security bug parked in the backlog milestone."""
    make(tmp_path, "edge_items")
    low = bug("new-bug", NEW_BUG, concern="security_privacy", milestone="later")
    file_bug(tmp_path, low, **{NEW_BUG: MARKED.format(key="new-bug")})
    assert failures(tmp_path, capsys, "File.") == [
        f"edge_items: {ITEMS}: new-bug: urgency 'backlog' is below the triage "
        "floor 'next' of concern 'security_privacy'"
    ]
    file_bug(tmp_path, low | {"milestone": "m1"})
    assert failures(tmp_path, capsys, "File.") == []


def test_the_cap_counts_new_edge_items_by_unique_key(tmp_path, capsys):
    """Kills: aliases double-counting, renames counting, or reclassifying dodging."""
    make(tmp_path, "edge_items")
    one = bug("new-bug", NEW_BUG, aliases=["new-bug-alias"])
    file_bug(tmp_path, one, **{NEW_BUG: MARKED.format(key="new-bug")})
    assert failures(tmp_path, capsys, "File.") == []
    assert last_event(tmp_path)["new_edge_items"] == {"intValue": "1"}
    renamed = [*BASE_ITEMS[:-1], bug("bug-renamed", BUG_TEST, aliases=["bug-old"])]
    change(tmp_path, **{ITEMS: items(one, base=renamed)})
    change(tmp_path, **{BUG_TEST: MARKED.format(key="bug-renamed")})
    assert failures(tmp_path, capsys, "File.") == []
    gamma = bug("gamma", "tests/core/test_gamma.py", areas=["tools"])
    reclassified = [b for b in renamed if b["key"] != "gamma"]
    change(tmp_path, **{ITEMS: items(one, gamma, base=reclassified)})
    change(tmp_path, **{"tests/core/test_gamma.py": MARKED.format(key="gamma")})
    assert failures(tmp_path, capsys, "File.") == [
        "edge_items: 2 new edge items (gamma, new-bug), above "
        "batch.edge_items_max_per_pr 1"
    ]


# --- 6. surface ---------------------------------------------------------------


def test_an_edge_pr_may_not_touch_the_surface_even_mixed_with_a_feature(
    tmp_path, capsys
):
    """Kills: a bug fix changing the public contract by also naming a feature."""
    make(tmp_path, "edge_items")
    change(tmp_path, **{"src/core/api.py": "API = 2\n"})
    surface = (
        "edge_items: src/core/api.py is in ownership.yaml surface, and this PR "
        "implements edge item [[bug-old]]"
    )
    assert failures(tmp_path, capsys, "Implements: [[bug-old]]") == [surface]
    assert failures(tmp_path, capsys, "Implements: [[alpha]] [[bug-old]]") == [surface]
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == []


# --- 7. caps ------------------------------------------------------------------


def test_size_cap_counts_changed_lines(tmp_path, capsys):
    """Kills: an oversized PR passing, or the boundary off by one."""
    make(tmp_path, "size_cap", **{"src/core/x.py": "a\n" * 10})
    change(tmp_path, **{"src/core/x.py": "b\n" * 10})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == []
    change(tmp_path, **{"src/core/y.py": "y\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        "size_cap: 21 counted changed lines, above batch.pr_max_changed_lines 20"
    ]
    assert last_event(tmp_path)["counted_lines"] == {"intValue": "21"}


def test_locks_tests_views_and_generated_blocks_are_not_counted(tmp_path, capsys):
    """Kills: counting generated or uncounted lines, or hand text hiding in a view."""
    begin, end = "<!-- harness:roadmap:begin -->", "<!-- harness:roadmap:end -->"
    make(tmp_path, "size_cap", **{ROADMAP: f"# R\n{begin}\nold\n{end}\n"})
    big = "x\n" * 50
    change(tmp_path, **{"uv.lock": big, "tests/core/test_x.py": big})
    change(tmp_path, **{"docs/tracking/MATRIX.md": big, "docs/NOW.md": big})
    change(tmp_path, **{"docs/tracking/briefs/m1.md": big})
    change(tmp_path, **{ROADMAP: f"# R\n{begin}\n{big}{end}\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == []
    change(tmp_path, **{ROADMAP: f"# R\n{big}{begin}\n{big}{end}\n"})
    change(tmp_path, **{"docs/tracking/briefs/notes.md": "n\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        "size_cap: 51 counted changed lines, above batch.pr_max_changed_lines 20"
    ]


def test_a_rename_onto_a_view_path_counts_its_lines(tmp_path, capsys):
    """Kills: hand-written changes hidden by renaming a file onto a generated view."""
    make(
        tmp_path,
        "size_cap",
        **{"src/core/notes.md": "".join(f"{n}\n" for n in range(40))},
    )
    (tmp_path / "src/core/notes.md").rename(tmp_path / "docs/NOW.md")
    change(
        tmp_path, **{"docs/NOW.md": "".join(f"{n}\n" for n in range(25)) + "y\n" * 15}
    )
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        "size_cap: 30 counted changed lines, above batch.pr_max_changed_lines 20"
    ]


def test_a_pure_rename_counts_no_lines(tmp_path, capsys):
    """Kills: a rename counted as a whole delete plus a whole add."""
    make(tmp_path, "size_cap", **{"src/core/a b.py": "x\n" * 30})
    (tmp_path / "src/core/a b.py").rename(tmp_path / "src/core/ü.py")
    change(tmp_path)
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == []


@pytest.fixture
def gh(tmp_path, monkeypatch):
    """A fake ``gh`` printing ``prs`` (set the list on the returned dict)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    state = {"prs": [], "exit": 0, "log": tmp_path / "gh.log"}
    script = bin_dir / "gh"
    script.write_text(
        '#!/bin/sh\necho "$@" >> "$FAKE_GH_LOG"\n'
        'cat "$FAKE_GH_OUT"\nexit "$FAKE_GH_EXIT"\n'
    )
    script.chmod(0o755)
    out = tmp_path / "gh.json"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_LOG", str(state["log"]))
    monkeypatch.setenv("FAKE_GH_OUT", str(out))

    def write() -> None:
        out.write_text(json.dumps(state["prs"]))
        monkeypatch.setenv("FAKE_GH_EXIT", str(state["exit"]))

    state["write"] = write
    return state


def pr(number: int, login: str, body: str) -> dict:
    return {"number": number, "author": {"login": login}, "body": body}


def cap_repo(root: Path, gh: dict, *prs: dict) -> Path:
    repo = make(root / "repo", "scope, open_pr_cap")
    change(repo, **{"src/core/x.py": "x\n"})
    gh["prs"] = [pr(9, "dev9", "Implements: [[alpha]]"), *prs]
    gh["write"]()
    return repo


CAP = "open_pr_cap: 3 open implementation PRs including this one, above "
CAP += "batch.open_prs_max 2"


def test_the_open_pr_cap_counts_implementation_prs(tmp_path, capsys, gh):
    """Kills: a third implementation PR opening past the cap."""
    repo = cap_repo(tmp_path, gh, pr(1, "a", "- Implements: [[beta]]"))
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == []
    gh["prs"].append(pr(2, "b", "Implements: [[gamma]]"))
    gh["write"]()
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == [CAP]
    assert "pr list --repo owner/name --state open" in gh["log"].read_text()


def test_planning_and_owner_prs_neither_count_nor_are_held(tmp_path, capsys, gh):
    """Kills: tracking PRs or the owner's PRs eating the implementation slots."""
    others = [pr(1, "a", "Implements: [[beta]]"), pr(2, "b", "Plan the roadmap.")]
    repo = cap_repo(tmp_path, gh, *others, pr(3, "boss", "Implements: [[gamma]]"))
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == []
    gh["prs"] += [pr(4, "c", "Implements: [[beta]]"), pr(5, "d", "Implements: [[x]]")]
    gh["prs"][0] = pr(9, "boss", "Implements: [[alpha]]")
    gh["write"]()
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == []
    change(repo, **{"src/tools/x.py": "x\n"})
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == [
        "scope: src/tools/x.py is outside the scope of this PR"
    ]
    assert "boss" not in (repo / ".harness/events.jsonl").read_text()


def test_hidden_implements_text_in_another_pr_counts(tmp_path, capsys, gh):
    """Kills: hiding an implementation PR from the cap behind a comment."""
    others = [pr(1, "a", "Implements: [[beta]]"), pr(2, "b", "<!-- implements: -->")]
    repo = cap_repo(tmp_path, gh, *others)
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == [CAP]


def test_owners_are_read_at_the_base(tmp_path, capsys, gh):
    """Kills: a PR adding its own author to prcheck.owners to skip the cap."""
    others = [pr(1, "a", "Implements: [[beta]]"), pr(2, "b", "Implements: [[g]]")]
    repo = cap_repo(tmp_path, gh, *others)
    harness = repo / "docs/process/harness.yaml"
    change(
        repo,
        **{
            str(harness.relative_to(repo)): harness.read_text().replace(
                "owners: [boss]", "owners: [boss, dev9]"
            )
        },
    )
    found = failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9")
    assert CAP in found


def test_the_open_pr_cap_fails_closed_without_gh(tmp_path, capsys, gh, monkeypatch):
    """Kills: the cap passing on a runner that has no gh, or gh failing."""
    repo = cap_repo(tmp_path, gh)
    gh["exit"] = 4
    gh["write"]()
    (found,) = failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9")
    assert found.startswith("open_pr_cap: gh pr list failed (exit 4)")
    assert last_event(repo)["outcome"] == {"stringValue": "error"}
    without_gh(tmp_path, monkeypatch)
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == [
        "open_pr_cap: needs gh, which is not on PATH"
    ]


def test_the_open_pr_cap_fails_closed_at_the_gh_list_limit(tmp_path, capsys, gh):
    """Kills: a truncated ``gh pr list`` hiding implementation PRs from the cap."""
    plans = [pr(n, f"p{n}", "Plan.") for n in range(100, 100 + prcheck.GH_LIMIT - 2)]
    repo = cap_repo(tmp_path, gh, *plans)
    assert len(gh["prs"]) == prcheck.GH_LIMIT - 1
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == []
    assert f"--limit {prcheck.GH_LIMIT}" in gh["log"].read_text()
    gh["prs"].append(pr(99, "p99", "Plan."))
    gh["write"]()
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == [
        f"open_pr_cap: gh pr list returned {prcheck.GH_LIMIT} PRs; "
        "cannot count them all"
    ]
    assert last_event(repo)["outcome"] == {"stringValue": "error"}


def test_the_open_pr_cap_fails_closed_when_gh_hangs(tmp_path, capsys, gh, monkeypatch):
    """Kills: a hung ``gh`` stalling the gate instead of failing it."""
    repo = cap_repo(tmp_path, gh)
    hung = tmp_path / "hung"
    hung.mkdir()
    (hung / "gh").write_text("#!/bin/sh\nexec sleep 30\n")
    (hung / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{hung}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(prcheck, "GH_TIMEOUT", 0.2)
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == [
        "open_pr_cap: gh pr list timed out after 0.2 s"
    ]
    assert last_event(repo)["outcome"] == {"stringValue": "error"}


def test_this_pr_counts_once_without_a_pr_number(tmp_path, capsys, gh):
    """Kills: a local run (no --pr yet) not counting the PR being checked."""
    repo = cap_repo(tmp_path, gh, pr(1, "a", "Implements: [[beta]]"))
    gh["prs"] = gh["prs"][1:] + [pr(2, "b", "Implements: [[gamma]]")]
    gh["write"]()
    assert failures(repo, capsys, "Implements: [[alpha]]") == [CAP]


def test_a_planning_pr_is_not_held_by_the_cap_and_needs_no_gh(
    tmp_path, capsys, monkeypatch
):
    """Kills: a tracking-only PR held by the open-PR cap or failing without gh."""
    make(tmp_path, "scope, open_pr_cap")
    change(tmp_path, **{ROADMAP: "# Roadmap\n\nPlan.\n"})
    without_gh(tmp_path, monkeypatch)
    assert failures(tmp_path, capsys, "Plan the next milestone.\n") == []


@pytest.mark.parametrize(
    "body", ["<!-- Implements: [[alpha]] -->", "> Impl&#101;ments: [[alpha]]"]
)
def test_hidden_implements_text_makes_the_pr_held_by_the_open_pr_cap(
    tmp_path, capsys, monkeypatch, body
):
    """Kills: a hidden declaration making a PR exempt from the open-PR cap."""
    make(tmp_path, "open_pr_cap")
    change(tmp_path, **{ROADMAP: "# Roadmap\n\nPlan.\n"})
    without_gh(tmp_path, monkeypatch)
    assert failures(tmp_path, capsys, body) == [
        "open_pr_cap: needs gh, which is not on PATH"
    ]


def test_a_planning_pr_filing_an_edge_item_passes_the_filing_rules(tmp_path, capsys):
    """Kills: filing a bug with its xfail test failing the scope or filing rules."""
    make(tmp_path, "scope, edge_items")
    file_bug(tmp_path, bug("new-bug", NEW_BUG), **{NEW_BUG: "@xfail [[new-bug]]\n"})
    assert failures(tmp_path, capsys, "File a bug.\n") == []


def test_binary_files_count_their_lines_unless_uncounted(tmp_path, capsys):
    """Kills: a NUL byte making git call a file binary, so its lines go uncounted."""
    make(tmp_path, "size_cap")
    change(tmp_path, **{"src/core/blob.dat": "\x00\n" + "x\n" * 25})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        "size_cap: 26 counted changed lines, above batch.pr_max_changed_lines 20"
    ]
    config = "docs/process/harness.yaml"
    harness = (tmp_path / config).read_text()
    uncounted = "edge_items_max_per_pr: 1, uncounted: ['**/*.dat']}"
    advance_base(
        tmp_path, **{config: harness.replace("edge_items_max_per_pr: 1}", uncounted)}
    )
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == []


@pytest.mark.parametrize("body", ["Implements: [[alpha]]", "File a bug."])
def test_a_new_edge_item_cannot_claim_an_existing_test_as_its_repro(
    tmp_path, capsys, body
):
    """Kills: naming another area's existing test as a repro to edit it freely."""
    make(
        tmp_path, "scope, edge_items", **{"tests/tools/test_tool.py": "def t(): pass\n"}
    )
    repro = "tests/tools/test_tool.py"
    marked = "def t(): pass\n" + MARKED.format(key="new-bug") + "# rewritten\n"
    file_bug(tmp_path, bug("new-bug", repro), **{repro: marked})
    expected = (
        f"scope: {repro} is outside the scope of this PR"
        if body.startswith("Implements")
        else f"scope: no Implements: line, and {repro} is not in always_allowed "
        "or a filed repro test, so this is not a planning PR"
    )
    assert failures(tmp_path, capsys, body) == [expected]


def test_an_error_event_keeps_the_base_lanes(tmp_path, capsys, monkeypatch):
    """Kills: an error run recording lane ``unknown`` though the base names it."""
    make(tmp_path, "scope", "events: {lanes: [lane-a]}\n")
    change(tmp_path)
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "lane=lane-a")
    argv = ["prcheck", "--root", str(tmp_path), "--base", "base"]
    assert main([*argv, "--body-file", str(tmp_path / "none.md")]) == 1
    capsys.readouterr()
    assert last_event(tmp_path)["outcome"] == {"stringValue": "error"}
    assert last_resource(tmp_path)["lane"] == "lane-a"


# --- mutation-found cases (#2121 slice 5c) --------------------------------------

BEGIN, END = "<!-- harness:roadmap:begin -->", "<!-- harness:roadmap:end -->"


def counted(root: Path) -> int:
    return int(last_event(root)["counted_lines"]["intValue"])


@pytest.mark.parametrize(
    ("before", "after", "lines"),
    [
        pytest.param(
            f"# R\n{END}\nm\n{BEGIN}\n",
            f"# R\n{END}\nM\n{BEGIN}\n",
            2,
            id="reversed-markers",
        ),
        pytest.param(
            f"# R\n{BEGIN}\nx\n{END}\na\n",
            f"# R\n{BEGIN}\nx\n{END}\nA\n",
            2,
            id="line-after-end",
        ),
        pytest.param(None, "# R\na\nb\n", 3, id="added"),
        pytest.param(
            f"# R\n{BEGIN}  \nx\n{END}  \n",
            f"# R\n{BEGIN}  \ny\n{END}  \n",
            0,
            id="spaced-markers",
        ),
        pytest.param(f"# R\n{BEGIN}\nx\n", f"# R\n{BEGIN}\ny\n", 2, id="begin-only"),
    ],
)
def test_the_roadmap_block_is_spliced_out_exactly(
    tmp_path, capsys, before, after, lines
):
    """Kills: hand text hidden after or around a malformed generated block, the
    line after the end marker dropped, an added roadmap over-counted, or markers
    with trailing spaces not recognised."""
    make(tmp_path, "size_cap", **{ROADMAP: before})
    change(tmp_path, **{ROADMAP: after})
    failures(tmp_path, capsys, "Implements: [[alpha]]")
    assert counted(tmp_path) == lines


def test_a_long_roadmap_counts_exactly_the_changed_line(tmp_path, capsys):
    """Kills: difflib's autojunk heuristic (200+ lines) inflating a one-line edit."""
    text = "".join("x\n" if n % 2 else f"line {n}\n" for n in range(210))
    make(tmp_path, "size_cap", **{ROADMAP: text})
    change(tmp_path, **{ROADMAP: text.replace("line 208\n", "CHANGED\n")})
    failures(tmp_path, capsys, "Implements: [[alpha]]")
    assert counted(tmp_path) == 2


def test_roadmap_lines_add_to_the_other_files(tmp_path, capsys):
    """Kills: the roadmap's count replacing, not adding to, the files before it."""
    make(tmp_path, "size_cap")
    change(tmp_path, **{"a.txt": "a\n" * 15, ROADMAP: "# Roadmap\n" + "r\n" * 9})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        "size_cap: 24 counted changed lines, above batch.pr_max_changed_lines 20"
    ]


def test_a_rename_between_two_generated_views_counts_nothing(tmp_path, capsys):
    """Kills: the view exemption needing a proper subset, so a rename between
    the only two generated views (a config prcheck loads: one milestone,
    matrix and now on one path) is counted."""
    views = "tracking: {views: {matrix: docs/V.md, now: docs/V.md}}\n"
    text = "".join(f"{n}\n" for n in range(30))
    milestones = {"docs/tracking/milestones.yaml": "- {id: m1, title: First}\n"}
    make(tmp_path, "size_cap", views, **milestones, **{"docs/V.md": text})
    brief = tmp_path / "docs/tracking/briefs/m1.md"
    brief.parent.mkdir(parents=True)
    (tmp_path / "docs/V.md").rename(brief)
    brief.write_text(text.replace("29\n", "x\n"))
    change(tmp_path)
    failures(tmp_path, capsys, "Implements: [[alpha]]")
    assert counted(tmp_path) == 0


def test_an_unreadable_view_fails_size_cap_and_leaves_counted_lines_out(
    tmp_path, capsys
):
    """Kills: a view that cannot be read crashing the run instead of erroring the
    rule and leaving counted_lines out of the event."""
    make(tmp_path, "size_cap")
    (tmp_path / ROADMAP).write_bytes(b"# R\n\xff\n")
    change(tmp_path)
    (found,) = failures(tmp_path, capsys, "Implements: [[alpha]]")
    assert found.startswith(f"size_cap: {ROADMAP}: not UTF-8: ")
    event = last_event(tmp_path)
    assert event["outcome"] == {"stringValue": "error"}
    assert "counted_lines" not in event


def test_every_edge_item_is_reported_and_named(tmp_path, capsys):
    """Kills: a later valid edge item clearing an earlier one's failures, and the
    surface message listing only part of the implemented edge items."""
    two = bug("bug-two")
    make(
        tmp_path,
        "edge_items",
        **{ITEMS: items(two), two["repro"]: MARKED.format(key="bug-two")},
    )
    bad = bug("bad")
    del bad["found_in"]
    change(
        tmp_path,
        **{
            ITEMS: items(bad, two),
            bad["repro"]: MARKED.format(key="bad"),
            "src/core/api.py": "API = 2\n",
        },
    )
    assert failures(tmp_path, capsys, "Implements: [[bug-old]] [[bug-two]]") == [
        f"edge_items: {ITEMS}: bad: missing found_in",
        "edge_items: src/core/api.py is in ownership.yaml surface, and this PR "
        "implements edge item [[bug-old]], [[bug-two]]",
    ]


def test_an_unmarked_repro_lists_every_configured_marker(tmp_path, capsys):
    """Kills: the repro-marker message naming the markers wrongly, so the fix is
    unclear when several markers are configured."""
    make(tmp_path, "edge_items")
    harness = (tmp_path / "docs/process/harness.yaml").read_text()
    two = harness.replace(
        "owners: [boss]}", "owners: [boss], repro_markers: [xfail, skip]}"
    )
    advance_base(tmp_path, **{"docs/process/harness.yaml": two})
    change(tmp_path, **{BUG_TEST: "def test_it():\n    pass\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        f"edge_items: {ITEMS}: bug-old: repro {BUG_TEST} has no line with a "
        "prcheck.repro_markers marker (xfail, skip) citing [[bug-old]]"
    ]


def test_the_pr_must_be_open_and_gh_is_asked_for_the_fields(tmp_path, capsys, gh):
    """Kills: a PR number missing from the open PRs passing unexplained, or gh
    asked for other fields than number, author and body."""
    repo = cap_repo(tmp_path, gh)
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "99") == [
        "open_pr_cap: PR #99 is not among the open PRs"
    ]
    assert "--limit 1000 --json number,author,body" in gh["log"].read_text()


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        (
            "printf 'boom\\n  \\377 more\\n' >&2\nexit 4\n",
            "open_pr_cap: gh pr list failed (exit 4): boom � more",
        ),
        (
            "echo 'not json'\n",
            "open_pr_cap: gh pr list returned malformed JSON: Expecting value: "
            "line 1 column 1 (char 0)",
        ),
    ],
)
def test_a_failing_gh_is_reported_with_its_error(
    tmp_path, capsys, gh, monkeypatch, script, expected
):
    """Kills: gh's failure reported without its stderr (or crashing on a byte
    that is not UTF-8), or malformed JSON reported without saying so."""
    repo = cap_repo(tmp_path, gh)
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "gh").write_text("#!/bin/sh\n" + script)
    (bad / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bad}{os.pathsep}{os.environ['PATH']}")
    assert failures(repo, capsys, "Implements: [[alpha]]", "--pr", "9") == [expected]
