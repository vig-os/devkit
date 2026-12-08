"""``harness prcheck`` scope (ADR-harness §5; test port 1-4).

Every case runs against the synthetic repo of :mod:`prcheck_fixtures`; its
docstring names the bypass it kills.
"""

from __future__ import annotations

import pytest
from prcheck_fixtures import (
    ITEMS,
    ROADMAP,
    bug,
    change,
    failures,
    item,
    items,
    last_event,
    make,
    run,
)

OUT = "scope: {} is outside the scope of this PR"
NO_LINE = (
    "scope: no Implements: line, and {} is not in always_allowed or a filed "
    "repro test, so this is not a planning PR"
)
MARKUP = (
    "holds markup (code, HTML, a link or emphasis), not plain [[key]] "
    "references; a link reference definition such as [key]: url turns "
    "[[key]] into a link"
)
REVOKED = (
    "scope: the body has Implements-like text but no Implements: line; a "
    "hidden, quoted or commented declaration does not count and revokes the "
    "planning exemption"
)


# --- 1. scope -----------------------------------------------------------------


def test_in_scope_changes_pass_and_out_of_scope_ones_fail(tmp_path, capsys):
    """Kills: a PR implementing one area changing another area's files."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n", "src/tools/x.py": "x\n"})
    code, out, found = run(tmp_path, capsys, "Implements: [[alpha]]\n")
    assert found == [OUT.format("src/tools/x.py")]
    assert out.splitlines()[:2] == ["scope: failed", "edge_items: disabled"]


def test_area_paths_and_live_adr_scopes_are_owned_but_superseded_ones_not(
    tmp_path, capsys
):
    """Kills: a superseded ADR's Scope still conferring ownership on its area."""
    make(tmp_path)
    change(
        tmp_path, **{f"{d}/x.py": "x\n" for d in ("src/tools", "scripts", "src/old")}
    )
    assert failures(tmp_path, capsys, "Implements: [[gamma]]") == [
        OUT.format("src/old/x.py")
    ]


def test_star_never_crosses_a_slash(tmp_path, capsys):
    """Kills: ``src/part/*.py`` owning ``src/part/deep/x.py``."""
    make(tmp_path)
    change(tmp_path, **{"src/part/x.py": "x\n", "src/part/deep/x.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        OUT.format("src/part/deep/x.py")
    ]


def test_paired_tests_follow_whole_module_scopes_only(tmp_path, capsys):
    """Kills: a file-glob Scope (``src/part/*.py``, ``src/gen/**/*.py``) owning tests."""
    make(tmp_path)
    change(tmp_path, **{"tests/test_core.py": "x\n", "tests/test_part.py": "x\n"})
    change(tmp_path, **{"tests/test_gen.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        OUT.format("tests/test_gen.py"),
        OUT.format("tests/test_part.py"),
    ]


def test_shared_helpers_never_widen_module_tests(tmp_path, capsys):
    """Kills: a ``shared`` ``src/util/**`` glob owning ``tests/test_util.py``."""
    make(tmp_path)
    change(tmp_path, **{"src/util/x.py": "x\n", "tests/helpers/h.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == []
    change(tmp_path, **{"tests/test_util.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        OUT.format("tests/test_util.py")
    ]


def test_a_rename_is_judged_on_both_paths_and_a_deletion_on_its_path(tmp_path, capsys):
    """Kills: moving or deleting another area's file through an in-scope path."""
    make(tmp_path, **{"src/tools/a b.py": "x\n" * 5, "src/tools/del.py": "x\n"})
    (tmp_path / "src/tools/a b.py").rename(tmp_path / "src/core/ünï b.py")
    change(tmp_path, **{"src/tools/del.py": None})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        OUT.format("src/tools/a b.py"),
        OUT.format("src/tools/del.py"),
    ]


# --- 2. Implements: parsing ---------------------------------------------------


def test_a_missing_implements_line_fails(tmp_path, capsys):
    """Kills: an implementation PR passing with no declared scope."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    assert failures(tmp_path, capsys, "Refs #1\n") == [NO_LINE.format("src/core/x.py")]


@pytest.mark.parametrize(
    ("body", "revoked"),
    [
        ("This PR implements [[alpha]].", False),
        ("Implements [[alpha]]", False),
        ("`Implements: [[alpha]]`", True),
        ("- > Implements: [[alpha]]", True),
    ],
)
def test_a_mention_is_not_a_declaration(tmp_path, capsys, body, revoked):
    """Kills: prose or code naming a key read as a scope declaration."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    expected = REVOKED if revoked else NO_LINE.format("src/core/x.py")
    assert failures(tmp_path, capsys, body) == [expected]


def test_lines_merge_keys_count_once_and_bullets_are_recognised(tmp_path, capsys):
    """Kills: only the first Implements line counting, or a bulleted one ignored."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n", "docs/guide/x.md": "x\n"})
    change(tmp_path, **{"src/tools/x.py": "x\n"})
    body = (
        "  - Implements: [[alpha]],[[beta]]\n"
        "* Implements:\t[[alpha]] , [[old-alpha]]   [[gamma]]\n"
    )
    assert failures(tmp_path, capsys, body) == []
    assert last_event(tmp_path)["implements"] == {"intValue": "3"}


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("Implements: [[alpha]] and docs", "holds text other than [[key]] references"),
        ("Implements: [[alpha]]; [[beta]]", "holds text other than [[key]] references"),
        ("Implements: [[Alpha]]", "holds text other than [[key]] references"),
        ("Implements:", "names no [[key]]"),
    ],
)
def test_other_text_on_an_implements_line_fails(tmp_path, capsys, line, message):
    """Kills: a typo silently dropping a key from the declared scope."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    found = failures(tmp_path, capsys, f"Intro\n{line}\n")
    assert found[0] == f"scope: body line 2: Implements: {message}"


def test_items_minted_by_the_pr_and_closed_items_confer_no_scope(tmp_path, capsys):
    """Kills: a PR adding an item for the area it wants, or reusing a done one."""
    make(tmp_path)
    fresh = {"key": "fresh", "areas": ["tools"]}
    change(tmp_path, **{ITEMS: items(item(**fresh)), "src/tools/x.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements: [[fresh]] [[shipped]]") == [
        "scope: Implements [[fresh]] is not an item on the base",
        "scope: Implements [[shipped]] is closed on the base (status 'done')",
        OUT.format("src/tools/x.py"),
    ]


# --- 3. escapes ---------------------------------------------------------------


def test_a_keyed_escape_unlocks_only_its_items_areas(tmp_path, capsys):
    """Kills: one escape opening every area, or a key's area left locked."""
    make(tmp_path)
    change(tmp_path, **{"scripts/x.sh": "x\n", "src/tools/x.py": "x\n"})
    change(tmp_path, **{"docs/guide/x.md": "x\n"})
    body = "Implements: [[alpha]]\n- Cross-scope: [[gamma]] shared fixture\n"
    assert failures(tmp_path, capsys, body) == [OUT.format("docs/guide/x.md")]


def test_an_adr_escape_unlocks_only_its_scope_and_paired_tests(tmp_path, capsys):
    """Kills: an ADR escape unlocking its areas' other paths (``scripts/**``)."""
    make(tmp_path)
    change(tmp_path, **{"src/tools/x.py": "x\n", "tests/test_tools.py": "x\n"})
    change(tmp_path, **{"scripts/x.sh": "x\n"})
    body = "Implements: [[alpha]]\n* Cross-scope: ADR-0003 needs a hook\n"
    assert failures(tmp_path, capsys, body) == [OUT.format("scripts/x.sh")]


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("Cross-scope: [[gamma]]", "body line 2: Cross-scope [[gamma]] has no reason"),
        ("Cross-scope: ADR-0003  ", "body line 2: Cross-scope ADR-0003 has no reason"),
        (
            "Cross-scope: ADR-3 why",
            "Cross-scope ADR-3: write ADR-0003, as its file name",
        ),
        ("Cross-scope: ADR-0099 why", "Cross-scope ADR-0099 is not an ADR on the base"),
        (
            "Cross-scope: ADR-0002 why",
            "Cross-scope ADR-0002 is not live on the base (status "
            "'superseded by 0003')",
        ),
        (
            "Cross-scope: [[alpha]] why",
            "Cross-scope [[alpha]] is implemented by this PR",
        ),
        (
            "Cross-scope: [[shipped]] why",
            "Cross-scope [[shipped]] is closed on the base (status 'done')",
        ),
        (
            "Cross-scope: [[nope]] why",
            "Cross-scope [[nope]] is not an item on the base",
        ),
        (
            "Cross-scope: tools why",
            "body line 2: Cross-scope needs [[key]] or ADR-NNNN, then a reason",
        ),
    ],
)
def test_invalid_and_superseded_escapes_fail(tmp_path, capsys, line, message):
    """Kills: an escape that names nothing live, or no reason, still unlocking."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    assert failures(tmp_path, capsys, f"Implements: [[alpha]]\n{line}\n") == [
        f"scope: {message}"
    ]


# --- 4. planning and filing PRs -----------------------------------------------


def test_a_planning_pr_needs_no_implements_line(tmp_path, capsys):
    """Kills: a tracking-only PR failing for lack of a key."""
    make(tmp_path)
    change(tmp_path, **{ROADMAP: "# Roadmap\n\nPlan.\n"})
    assert failures(tmp_path, capsys, "Plan the next milestone.\n") == []


def test_a_planning_pr_may_file_an_edge_item_and_its_repro_test(tmp_path, capsys):
    """Kills: filing a bug with its xfail test needing an Implements line."""
    make(tmp_path)
    repro = "tests/core/test_new_bug.py"
    change(tmp_path, **{ITEMS: items(bug("new-bug")), repro: "@xfail [[new-bug]]\n"})
    assert failures(tmp_path, capsys, "File a bug.\n") == []


def test_an_implementation_pr_may_file_a_repro_outside_its_area(tmp_path, capsys):
    """Kills: a bug found while implementing needing an escape for its xfail test."""
    make(tmp_path)
    repro = "tests/core/test_new_bug.py"
    change(tmp_path, **{ITEMS: items(bug("new-bug")), repro: "@xfail [[new-bug]]\n"})
    change(tmp_path, **{"src/tools/x.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements: [[gamma]]") == []


@pytest.mark.parametrize(
    "body",
    [
        "<!-- Implements: [[alpha]] -->",
        "<!--\nImplements: [[alpha]]\n-->",
        "<!-- x\n-->Implements: [[alpha]]",
        "> Implements: [[alpha]]",
        "```\nImplements: [[alpha]]\n```",
        "~~~~\nImplements: [[alpha]]\n~~~",
        "````\n```\nImplements: [[alpha]]\n````",
        "implements: [[alpha]]",
        "IMPLEMENTS :: [[alpha]]",
        "Implements​: [[alpha]]",
        "> Impl&#101;ments: [[alpha]]",
    ],
)
def test_hidden_quoted_or_commented_forms_revoke_the_exemption(tmp_path, capsys, body):
    """Kills: a declaration hidden from reviewers keeping the planning exemption."""
    make(tmp_path)
    change(tmp_path, **{ROADMAP: "# Roadmap\n\nPlan.\n"})
    assert failures(tmp_path, capsys, body) == [REVOKED]


def test_a_planning_pr_still_gets_the_escape_rules(tmp_path, capsys):
    """Kills: an invalid escape slipping through on a tracking-only PR."""
    make(tmp_path)
    change(tmp_path, **{ROADMAP: "# Roadmap\n\nPlan.\n"})
    assert failures(tmp_path, capsys, "Cross-scope: ADR-0099 why\n") == [
        "scope: Cross-scope ADR-0099 is not an ADR on the base"
    ]


def test_a_rendered_declaration_counts_and_loose_text_alone_confers_no_scope(
    tmp_path, capsys
):
    """Kills: Implements-like text granting scope, or a rendered declaration ignored.

    ``Implements&colon;`` renders as ``Implements:``, so it declares; an
    entity-spelled declaration inside a quote is only loose, which makes the PR
    an implementation PR with no scope.
    """
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements&colon; [[alpha]]") == []
    assert failures(tmp_path, capsys, "> Impl&#101;ments: [[alpha]]") == [REVOKED]
    change(tmp_path, **{"src/tools/x.py": "x\n"})
    assert failures(tmp_path, capsys, "Implements&colon; [[alpha]]") == [
        OUT.format("src/tools/x.py")
    ]


def test_a_link_definition_hiding_a_key_fails_closed(tmp_path, capsys):
    """Kills: ``[alpha]: url`` turning ``[[alpha]]`` into a link that drops the key."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    found = failures(
        tmp_path, capsys, "[alpha]: https://example.com\n\nImplements: [[alpha]]"
    )
    assert found == [
        f"scope: body line 3: Implements: {MARKUP}",
        OUT.format("src/core/x.py"),
    ]


# --- mutation-found cases (#2121 slice 5c) --------------------------------------


def test_every_escape_counts_whatever_its_neighbours(tmp_path, capsys):
    """Kills: a later escape (valid or not) discarding an earlier escape's
    unlocked globs or its error, so an invalid escape passes or a valid one
    stops unlocking."""
    make(tmp_path)
    change(tmp_path, **{"src/tools/x.py": "x\n"})
    body = (
        "Implements: [[alpha]]\n\nCross-scope: [[nope]] why\n\n"
        "Cross-scope: [[gamma]] a tool\n\nCross-scope: [[ghost]] why\n"
    )
    assert failures(tmp_path, capsys, body) == [
        "scope: Cross-scope [[nope]] is not an item on the base",
        "scope: Cross-scope [[ghost]] is not an item on the base",
    ]


def test_an_adr_escape_with_a_non_numeric_number_is_no_adr(tmp_path, capsys):
    """Kills: 'ADR-abc' compared numerically with the base ADRs (a crash, so the
    scope rule never reports the bad escape)."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    body = "Implements: [[alpha]]\n\nCross-scope: ADR-abc why\n"
    assert failures(tmp_path, capsys, body) == [
        "scope: Cross-scope ADR-abc is not an ADR on the base"
    ]
