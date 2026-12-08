"""``harness prcheck`` rule ``context_marker`` (ADR-harness §7; test port 10).

A PR that changes a prefix file (the root ``AGENTS.md`` or ``CLAUDE.md``, or a
``context.prefix_files`` path) needs a body line starting with
``context.approval_marker``, read from the base. Every case runs against the
synthetic repo of :mod:`prcheck_fixtures`; its docstring names the bypass it
kills.
"""

from __future__ import annotations

from harness_fixtures import git
from prcheck_fixtures import change, failures, make

RULE = "context_marker"
MARKER = "Owner-approved-context: the new folder map"


def needs(path: str, marker: str = "Owner-approved-context:") -> str:
    return (
        f"{RULE}: {path} is a prefix file; the PR body needs a line starting "
        f"with {marker}"
    )


def test_a_root_pair_change_needs_the_marker(tmp_path, capsys):
    """Kills: the shared prefix (every agent's cache) changing unapproved."""
    make(tmp_path, RULE)
    change(tmp_path, **{"AGENTS.md": "# New\n", "CLAUDE.md": "@AGENTS.md\n"})
    assert failures(tmp_path, capsys, "No marker here.\n") == [
        needs("AGENTS.md"),
        needs("CLAUDE.md"),
    ]
    assert failures(tmp_path, capsys, f"Summary.\n\n{MARKER}\n") == []
    linked = f"- {MARKER} in [#12](https://example.com/12) `ok`\n"
    assert failures(tmp_path, capsys, linked) == []


def test_a_nested_file_or_other_change_needs_no_marker(tmp_path, capsys):
    """Kills: the rule firing on nested context files, which §7 exempts."""
    make(tmp_path, RULE)
    change(tmp_path, **{"src/core/AGENTS.md": "# Core\n", "docs/agents.md": "x\n"})
    assert failures(tmp_path, capsys, "") == []


def test_a_hidden_or_mid_line_marker_does_not_count(tmp_path, capsys):
    """Kills: a marker in a comment, code, a quote, a heading or mid-sentence
    counting as the owner's approval."""
    make(tmp_path, RULE)
    change(tmp_path, **{"AGENTS.md": "# New\n"})
    bodies = (
        f"<!-- {MARKER} -->\n",
        f"`{MARKER}`\n",
        f"```\n{MARKER}\n```\n",
        f"> {MARKER}\n",
        f"## {MARKER}\n",
        f"Not yet {MARKER}\n",
        f"`x` {MARKER}\n",
        f"**{MARKER}**\n",
        "owner-approved-context: yes\n",
    )
    for body in bodies:
        assert failures(tmp_path, capsys, body) == [needs("AGENTS.md")], body


def test_a_renamed_or_deleted_root_file_needs_the_marker(tmp_path, capsys):
    """Kills: moving the root AGENTS.md away (or deleting it) unapproved."""
    make(tmp_path, RULE)
    git(tmp_path, "mv", "AGENTS.md", "docs/OLD-AGENTS.md")
    change(tmp_path)
    assert failures(tmp_path, capsys, "") == [needs("AGENTS.md")]


def test_a_rename_into_a_prefix_file_needs_the_marker(tmp_path, capsys):
    """Kills: checking only the old path of a rename, so a file renamed onto a
    prefix path (or a new root AGENTS.md moved into place) goes unapproved."""
    extra = "context: {prefix_files: [docs/skills.md]}\n"
    make(tmp_path, RULE, extra, **{"docs/draft.md": "draft skills\n"})
    git(tmp_path, "mv", "docs/draft.md", "docs/skills.md")
    change(tmp_path)
    assert failures(tmp_path, capsys, "") == [needs("docs/skills.md")]


def test_a_root_agents_md_put_in_place_by_a_rename_needs_the_marker(tmp_path, capsys):
    """Kills: the same old-path-only check for the root pair."""
    text = "# Agents\n\nThe rules for every agent.\n"
    make(tmp_path / "r", RULE, **{"AGENTS.md": None, "docs/agents-draft.md": text})
    git(tmp_path / "r", "mv", "docs/agents-draft.md", "AGENTS.md")
    change(tmp_path / "r")
    assert failures(tmp_path / "r", capsys, "") == [needs("AGENTS.md")]


def test_prefix_files_and_the_marker_come_from_the_base(tmp_path, capsys):
    """Kills: a PR unlisting its prefix file, or renaming the marker to one it
    already carries, in its own config."""
    extra = "context: {prefix_files: [docs/skills.md], approval_marker: 'Owner-ok:'}\n"
    make(tmp_path, RULE, extra, **{"docs/skills.md": "skills\n"})
    harness = (tmp_path / "docs/process/harness.yaml").read_text()
    changed = harness.replace("prefix_files: [docs/skills.md]", "prefix_files: []")
    changed = changed.replace("'Owner-ok:'", "'Mine:'")
    change(
        tmp_path,
        **{"docs/process/harness.yaml": changed, "docs/skills.md": "new skills\n"},
    )
    assert failures(tmp_path, capsys, "Mine: yes\n") == [
        needs("docs/skills.md", "Owner-ok:")
    ]
    assert failures(tmp_path, capsys, "Owner-ok: yes\n") == []
