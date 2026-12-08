"""``harness refcheck`` R6, R9 and R10 (ADR-harness §5; test port 8 and 9).

R6 and R10 compare the working tree with ``--base``. Every case runs against
synthetic fixture config in a temp git repo; its docstring names the bypass it
kills.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import yaml
from harness_fixtures import SHARD_17, drop_object, git, maintain_in_foreground
from test_harness_refcheck import ADR1, INDEX, ITEMS, ONE_ROW, commit, failures, item
from test_harness_refcheck import make as make_repo

if TYPE_CHECKING:
    from pathlib import Path


HEAD = "# Core layout\n- Status: accepted\n- Scope: `src/core/**`\n- Areas: core\n"
BODY = "\n## Decision\n\nKeep it.\n\n```md\n## Not a heading\n```\n"
ADR2 = "docs/adr/0002-next.md"
NEXT = "# Next\n- Status: proposed\n- Scope: —\n- Areas: core\n"
ROWS = ONE_ROW + "- [0002](0002-next.md)\n"


def make(root: Path, rules: str, **files: str) -> Path:
    """A committed base whose accepted ADR 0001 has a body, plus ADR 0002."""
    content = {ADR1: HEAD + BODY, ADR2: NEXT, INDEX: ROWS, **files}
    make_repo(root, rules, **content)
    commit(root)
    return root


def edit(root: Path, path: str, text: str) -> None:
    (root / path).write_text(text)


# --- base-ref invariants (test port 8) ----------------------------------------


def test_r6_and_r10_without_a_base_fail_closed(tmp_path, capsys):
    """Kills: the diff rules passing when there is nothing to compare against."""
    make(tmp_path, "R6, R10")
    assert failures(tmp_path, capsys) == [
        "R6: compares against the base; run harness refcheck with --base <ref>",
        "R10: compares against the base; run harness refcheck with --base <ref>",
    ]
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_an_unreadable_diff_fails_closed(tmp_path, capsys):
    """Kills: a diff git cannot produce read as "nothing changed".

    The renamed file's base blob is gone, so rename detection cannot read it.
    """
    make(tmp_path, "R10", **{"src/core/b.py": "line\n" * 20})
    blob = drop_object(tmp_path, "HEAD:src/core/b.py")
    git(tmp_path, "mv", "src/core/b.py", "src/core/c.py")
    (tmp_path / "src/core/c.py").write_text("line\n" * 19 + "other\n")
    (found,) = failures(tmp_path, capsys, "--base", "HEAD")
    assert found.startswith("R10: cannot diff the working tree against ")
    assert found.endswith(f"fatal: unable to read {blob}")


def test_r6_base_items_that_cannot_be_read_fail_closed(tmp_path, capsys):
    """Kills: an unreadable base item file read as "no keys on the base"."""
    make(tmp_path, "R6")
    drop_object(tmp_path, f"HEAD:{ITEMS}")
    (found,) = failures(tmp_path, capsys, "--base", "HEAD")
    assert found == f"R6: {ITEMS}: cannot read blob at " + git(
        tmp_path, "rev-parse", "HEAD"
    )


def test_the_fixture_repo_keeps_its_objects_loose(tmp_path, monkeypatch):
    """Kills: auto-maintenance packing the fixture repo (#2181), which leaves the
    unreadable-object cases no loose object file to delete."""
    maintain_in_foreground(monkeypatch)
    make(tmp_path, "R6", **SHARD_17)
    for path in SHARD_17:
        drop_object(tmp_path, f"HEAD:{path}")


# --- R6 -----------------------------------------------------------------------


def test_r6_no_key_or_alias_on_the_base_disappears(tmp_path, capsys):
    """Kills: deleting an item, or dropping an alias, orphaning old [[refs]]."""
    make(tmp_path, "R6")
    edit(tmp_path, ITEMS, yaml.safe_dump([item("beta")]))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R6: {ITEMS}: key alpha on the base no longer resolves",
        f"R6: {ITEMS}: alias old-alpha on the base no longer resolves",
    ]


def test_r6_a_rename_that_keeps_the_old_key_as_an_alias_passes(tmp_path, capsys):
    """Kills: a false positive on the documented way to rename a key."""
    make(tmp_path, "R6")
    renamed = item("alpha-two", aliases=["alpha", "old-alpha"])
    edit(tmp_path, ITEMS, yaml.safe_dump([renamed]))
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r6_reads_the_items_at_the_base_with_the_base_rules(tmp_path, capsys):
    """Kills: a PR moving tracking.dir so the base keys are never read."""
    make(tmp_path, "R6")
    harness = tmp_path / "docs/process/harness.yaml"
    harness.write_text(
        harness.read_text() + "tracking: {dir: docs/elsewhere, "
        "now_source: docs/tracking/now.yaml}\n"
    )
    edit(tmp_path, ITEMS, "[]\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R6: {ITEMS}: key alpha on the base no longer resolves",
        f"R6: {ITEMS}: alias old-alpha on the base no longer resolves",
    ]


# --- R9 -----------------------------------------------------------------------


def test_r9_every_adr_has_scope_and_areas(tmp_path, capsys):
    """Kills: an ADR owning nothing silently, or a typo'd Scope read as none."""
    files = {
        ADR2: "# Next\n- Status: proposed\n- Areas: core\n",
        "docs/adr/0003-c.md": "# C\n- Status: proposed\n- Scope:\n- Areas: —\n",
        "docs/adr/0004-d.md": "# D\n- Status: proposed\n- Scope: src/**\n"
        "- Areas: core, `docs`\n",
        "docs/adr/0005-e.md": "# E\n- Status: proposed\n- Scope: `a/**`, `b`\n"
        "\n- Areas: core\n",
        "docs/adr/notes.md": "# Not an ADR\n",
    }
    make(tmp_path, "R9", **files)
    assert failures(tmp_path, capsys) == [
        f"R9: {ADR2}: header has no Scope line",
        "R9: docs/adr/0003-c.md: Scope is empty; write — for none",
        "R9: docs/adr/0004-d.md: Scope must be — or backticked globs, not 'src/**'",
        "R9: docs/adr/0005-e.md: header has no Areas line",
    ]


# --- R10 (test port 9) --------------------------------------------------------


def test_r10_header_lines_may_change(tmp_path, capsys):
    """Kills: a false positive on the edits R10 allows (title, Scope, Areas)."""
    make(tmp_path, "R10")
    head = "# Core layout, renamed\n\n- Status: accepted\n- Scope: `src/**`\n"
    edit(tmp_path, ADR1, head + "- Areas: core, docs\n" + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_a_changed_body_line_fails_with_its_line(tmp_path, capsys):
    """Kills: rewording a decision after it was accepted."""
    make(tmp_path, "R10")
    edit(tmp_path, ADR1, HEAD + BODY.replace("Keep it.", "Drop it.") + "\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:8: changed in a frozen accepted ADR"
    ]


def test_r10_inserted_and_removed_body_lines_fail(tmp_path, capsys):
    """Kills: a decision edited by deleting or inserting, not rewording, lines."""
    make(tmp_path, "R10")
    edit(tmp_path, ADR1, HEAD + BODY.replace("Keep it.\n", ""))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:8: 1 line of the frozen body removed here"
    ]
    edit(tmp_path, ADR1, HEAD + "\nNew first line.\n" + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:5: changed in a frozen accepted ADR",
        f"R10: {ADR1}:6: changed in a frozen accepted ADR",
    ]


def test_r10_sections_may_be_appended_under_the_amendment_heading(tmp_path, capsys):
    """Kills: a false positive on an amendment, including one with subsections."""
    make(tmp_path, "R10")
    amended = "\n## Amendment (2026-12-07)\n\nNarrowed.\n\n### Detail\n\nx\n"
    edit(tmp_path, ADR1, HEAD + BODY + amended + "\n## Amendment 2\n\ny\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_appended_text_outside_an_amendment_fails(tmp_path, capsys):
    """Kills: a new decision section, or bare text, appended to a frozen ADR."""
    make(tmp_path, "R10")
    edit(tmp_path, ADR1, HEAD + BODY + "\nAn afterthought.\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:14: appended text must start with a '## Amendment' heading"
    ]
    smuggled = "\n## Amendment\n\nok\n\n## Decision, revised\n\nDrop it.\n"
    edit(tmp_path, ADR1, HEAD + BODY + smuggled)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:18: section appended to a frozen ADR is not under a "
        "'## Amendment' heading"
    ]


def test_r10_custom_amendment_heading_comes_from_the_base(tmp_path, capsys):
    """Kills: a PR renaming adr.amendment_heading to bless its own section."""
    make(tmp_path, "R10")
    harness = tmp_path / "docs/process/harness.yaml"
    harness.write_text(
        harness.read_text() + "adr: {amendment_heading: '## Decision'}\n"
    )
    edit(tmp_path, ADR1, HEAD + BODY + "\n## Decision 2\n\nDrop it.\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:14: appended text must start with a '## Amendment' heading"
    ]


def test_r10_a_supersession_note_may_be_added_with_the_status(tmp_path, capsys):
    """Kills: a false positive on superseding an accepted ADR."""
    make(tmp_path, "R10, R4")
    superseded = HEAD.replace("accepted", "superseded by 0002")
    note = "> Superseded by ADR-0002 [Next](0002-next.md)\n"
    edit(tmp_path, ADR1, superseded.replace("\n", "\n" + note, 1) + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_a_bad_supersession_note_fails(tmp_path, capsys):
    """Kills: a note without the status change, naming another ADR, or misplaced."""
    make(tmp_path, "R10")
    note = "> Superseded by ADR-0002\n"
    edit(tmp_path, ADR1, HEAD.replace("\n", "\n" + note, 1) + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:2: a supersession note needs Status: superseded by 0002"
    ]
    superseded = HEAD.replace("accepted", "superseded by 0002")
    wrong = "> Superseded by ADR-0003\n"
    edit(tmp_path, ADR1, superseded.replace("\n", "\n" + wrong, 1) + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:2: a supersession note needs Status: superseded by 0003"
    ]
    edit(tmp_path, ADR1, superseded + "\n" + note + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:2: Status: superseded by 0002 needs a '> Superseded by "
        "ADR-0002' note added under the title",
        f"R10: {ADR1}:5: changed in a frozen accepted ADR",
        f"R10: {ADR1}:6: changed in a frozen accepted ADR",
    ]


def test_r10_an_accepted_adr_cannot_be_unaccepted(tmp_path, capsys):
    """Kills: un-accepting an ADR in one PR to edit its body freely in the next."""
    make(tmp_path, "R10")
    edit(tmp_path, ADR1, HEAD.replace("accepted", "proposed") + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:2: an accepted ADR's status may only become superseded by "
        "<number>, not 'proposed'"
    ]


def test_r10_only_adrs_accepted_on_the_base_are_frozen(tmp_path, capsys):
    """Kills: freezing a proposed ADR, or an ADR quoting an accepted status line."""
    quoting = NEXT + "\nIt was:\n\n- Status: accepted\n"
    make(tmp_path, "R10", **{ADR2: quoting})
    edit(tmp_path, ADR2, quoting.replace("It was", "It is now"))
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_deleting_or_renaming_a_frozen_adr_fails(tmp_path, capsys):
    """Kills: a frozen ADR rewritten by moving it, with spaces and Unicode in names."""
    make(tmp_path, "R10")
    git(tmp_path, "mv", ADR1, "docs/adr/0001 core ü.md")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}: a frozen accepted ADR was renamed to docs/adr/0001 core ü.md"
    ]
    git(tmp_path, "rm", "-qf", "docs/adr/0001 core ü.md")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}: a frozen accepted ADR was deleted"
    ]


def test_r10_a_note_on_the_base_is_frozen_with_the_body(tmp_path, capsys):
    """Kills: an existing note re-pointed at another ADR, or deleted."""
    noted = HEAD.replace("\n", "\n> Superseded by ADR-0002\n", 1)
    make(tmp_path, "R10", **{ADR1: noted + BODY})
    superseded = noted.replace("accepted", "superseded by 0003")
    edit(tmp_path, ADR1, superseded.replace("0002\n", "0003\n", 1) + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:3: Status: superseded by 0003 needs a '> Superseded by "
        "ADR-0003' note added under the title",
        f"R10: {ADR1}:2: the supersession note of a frozen ADR may not change",
    ]
    edit(tmp_path, ADR1, HEAD + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:2: the supersession note of a frozen ADR may not change"
    ]


def test_r10_superseding_needs_the_note_and_an_existing_adr(tmp_path, capsys):
    """Kills: Status moved to superseded with no note, or naming no ADR at the head."""
    make(tmp_path, "R10")
    edit(tmp_path, ADR1, HEAD.replace("accepted", "superseded by 0002") + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:2: Status: superseded by 0002 needs a '> Superseded by "
        "ADR-0002' note added under the title"
    ]
    gone = HEAD.replace("accepted", "superseded by 0009")
    edit(tmp_path, ADR1, gone.replace("\n", "\n> Superseded by ADR-0009\n", 1) + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:3: superseded by 0009, which is not an ADR at the head"
    ]


def test_r10_only_known_header_keys_may_change(tmp_path, capsys):
    """Kills: a new or edited header bullet smuggling content into a frozen ADR,
    or a second Status bullet overriding the first."""
    make(tmp_path, "R10", **{ADR1: HEAD + "- Owner: core team\n" + BODY})
    edit(tmp_path, ADR1, HEAD + "- Owner: someone else\n- Decision: Drop it\n" + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:5: changed in a frozen accepted ADR",
        f"R10: {ADR1}:6: changed in a frozen accepted ADR",
        f"R10: {ADR1}: header line '- Owner: core team' removed from a frozen "
        "accepted ADR",
    ]
    doubled = HEAD + "- Owner: core team\n- Status: accepted\n"
    edit(tmp_path, ADR1, doubled + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:6: changed in a frozen accepted ADR"
    ]


def test_r10_the_amendment_heading_must_match_exactly(tmp_path, capsys):
    """Kills: '## Amendments' or '## Amendmentally' passing as an amendment."""
    make(tmp_path, "R10")
    for heading in ("## Amendment", "## Amendment: scope", "## Amendment\t2"):
        edit(tmp_path, ADR1, HEAD + BODY + f"\n{heading}\n\nok\n")
        assert failures(tmp_path, capsys, "--base", "HEAD") == []
    edit(tmp_path, ADR1, HEAD + BODY + "\n## Amendments\n\nok\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:14: appended text must start with a '## Amendment' heading"
    ]


def test_r10_an_amendment_inserted_mid_file_fails(tmp_path, capsys):
    """Kills: an amendment section accepted anywhere but at the end."""
    make(tmp_path, "R10")
    inserted = BODY.replace("Keep it.\n", "Keep it.\n\n## Amendment\n\nx\n")
    edit(tmp_path, ADR1, HEAD + inserted)
    found = failures(tmp_path, capsys, "--base", "HEAD")
    assert found
    assert all(line.endswith("changed in a frozen accepted ADR") for line in found)


def test_r10_trailing_whitespace_on_an_existing_note_is_no_change(tmp_path, capsys):
    """Kills: a base note with trailing spaces reported as changed when untouched."""
    noted = HEAD.replace("\n", "\n> Superseded by ADR-0002  \n", 1)
    make(tmp_path, "R10", **{ADR1: noted + BODY})
    edit(tmp_path, ADR1, noted.replace("ADR-0002  ", "ADR-0002") + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_an_adr_cannot_be_superseded_by_itself(tmp_path, capsys):
    """Kills: 'superseded by <own number>' unfreezing an ADR that names itself."""
    make(tmp_path, "R10")
    own = HEAD.replace("accepted", "superseded by 0001")
    edit(tmp_path, ADR1, own.replace("\n", "\n> Superseded by ADR-0001\n", 1) + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:3: an ADR cannot be superseded by itself (0001)"
    ]


# --- mutation-found cases (#2121 slice 5b) --------------------------------------


def test_r9_a_misnamed_file_does_not_end_the_scan(tmp_path, capsys):
    """Kills: one misnamed file in the ADR directory hiding every later ADR from R9."""
    areas = NEXT.replace("- Areas: core", "- Areas: c`o`re")
    make(tmp_path, "R9", **{"docs/adr/00-misnamed.md": "# M\n", ADR2: areas})
    assert failures(tmp_path, capsys) == [
        f"R9: {ADR2}: Areas must be — or area names, not 'c`o`re'"
    ]


def test_r10_a_change_outside_the_adrs_does_not_end_the_scan(tmp_path, capsys):
    """Kills: an unrelated change listed first hiding a frozen ADR's edit from R10."""
    make(tmp_path, "R10", **{"README.md": "# Readme\n"})
    edit(tmp_path, "README.md", "# Readme, edited\n")
    edit(tmp_path, ADR1, HEAD + BODY.replace("Keep it.", "Drop it."))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:8: changed in a frozen accepted ADR"
    ]


def test_r10_every_frozen_adr_is_reported(tmp_path, capsys):
    """Kills: a second frozen ADR's verdict overwriting the first's."""
    third = "docs/adr/0003-third.md"
    make(
        tmp_path,
        "R10",
        **{third: HEAD + BODY, INDEX: ROWS + "- [0003](0003-third.md)\n"},
    )
    git(tmp_path, "rm", "-q", ADR1)
    edit(tmp_path, third, HEAD + BODY.replace("Keep it.", "Drop it."))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}: a frozen accepted ADR was deleted",
        f"R10: {third}:8: changed in a frozen accepted ADR",
    ]


def test_r10_a_removed_status_with_a_new_note_fails_both_ways(tmp_path, capsys):
    """Kills: deleting the Status line (read as no status) unfreezing an ADR."""
    make(tmp_path, "R10")
    no_status = HEAD.replace("- Status: accepted\n", "")
    edit(
        tmp_path,
        ADR1,
        no_status.replace("\n", "\n> Superseded by ADR-0002\n", 1) + BODY,
    )
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:1: an accepted ADR's status may only become superseded by "
        "<number>, not ''",
        f"R10: {ADR1}:2: a supersession note needs Status: superseded by 0002",
    ]


def test_r10_a_malformed_note_says_how_to_write_one(tmp_path, capsys):
    """Kills: a note without the ADR prefix accepted, or its fix left unexplained."""
    make(tmp_path, "R10")
    superseded = HEAD.replace("accepted", "superseded by 0002")
    edit(tmp_path, ADR1, superseded.replace("\n", "\n> Superseded by 0002\n", 1) + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:2: a supersession note reads '> Superseded by ADR-<number>', "
        "optionally followed by a link"
    ]


def test_r10_trailing_whitespace_added_to_a_note_is_no_change(tmp_path, capsys):
    """Kills: whitespace an editor adds to an untouched note read as a change."""
    noted = HEAD.replace("\n", "\n> Superseded by ADR-0002\n", 1)
    make(tmp_path, "R10", **{ADR1: noted + BODY})
    edit(tmp_path, ADR1, noted.replace("ADR-0002", "ADR-0002  ") + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_unknown_header_lines_keep_their_count_not_their_spacing(tmp_path, capsys):
    """Kills: trailing whitespace on a kept header line read as a change, or a
    repeated unknown bullet counted twice when it is kept."""
    owner = "- Owner: core team\n"
    make(tmp_path, "R10", **{ADR1: HEAD + owner + owner + "- Team: x  \n" + BODY})
    edit(tmp_path, ADR1, HEAD + "- Owner: core team  \n" + owner + "- Team: x\n" + BODY)
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_r10_removed_lines_are_counted_in_the_message(tmp_path, capsys):
    """Kills: a two-line deletion reported as one line (the count is the evidence)."""
    make(tmp_path, "R10")
    edit(tmp_path, ADR1, HEAD + BODY.replace("## Decision\n\nKeep it.\n", ""))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:6: 3 lines of the frozen body removed here"
    ]
    edit(tmp_path, ADR1, HEAD + BODY.replace("\nKeep it.\n", ""))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:7: 2 lines of the frozen body removed here"
    ]


def test_r10_every_body_edit_is_reported_with_the_others(tmp_path, capsys):
    """Kills: a later edit or an appended section overwriting earlier failures."""
    make(tmp_path, "R10")
    removed = BODY.replace("## Decision\n", "").replace("## Not", "## Now")
    edit(tmp_path, ADR1, HEAD + removed + "\nAn afterthought.\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:6: 1 line of the frozen body removed here",
        f"R10: {ADR1}:10: changed in a frozen accepted ADR",
        f"R10: {ADR1}:13: appended text must start with a '## Amendment' heading",
    ]


def test_r10_a_long_body_reports_exactly_the_changed_line(tmp_path, capsys):
    """Kills: difflib's autojunk heuristic (bodies of 200+ lines) widening a
    one-line edit, so the report names a line that did not change."""
    body = "".join("x\n" if n % 2 else f"line {n}\n" for n in range(210))
    make(tmp_path, "R10", **{ADR1: HEAD + body})
    edit(tmp_path, ADR1, HEAD + body.replace("line 208\n", "CHANGED\n"))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:213: changed in a frozen accepted ADR"
    ]


def test_r10_a_plain_text_amendment_heading_fails_instead_of_crashing(tmp_path, capsys):
    """Kills: an amendment heading without '#' (the schema allows it) crashing R10."""
    make(tmp_path, "R10")
    harness = tmp_path / "docs/process/harness.yaml"
    harness.write_text(harness.read_text() + "adr: {amendment_heading: Amendment}\n")
    commit(tmp_path)
    edit(tmp_path, ADR1, HEAD + BODY + "\nAmendment\n\nx\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R10: {ADR1}:14: appended text must start with a 'Amendment' heading"
    ]


def test_r10_an_indented_atx_amendment_heading_is_accepted(tmp_path, capsys):
    """Kills: an amendment under an indented depth-6 heading (a heading CommonMark
    reads at depth 6, which the configured text does not start with '#' for)
    rejected as not under the amendment heading."""
    make(tmp_path, "R10")
    harness = tmp_path / "docs/process/harness.yaml"
    heading = " ###### Amendment"
    harness.write_text(
        harness.read_text() + f"adr: {{amendment_heading: '{heading}'}}\n"
    )
    commit(tmp_path)
    edit(tmp_path, ADR1, HEAD + BODY + f"\n{heading}\n\nx\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == []
