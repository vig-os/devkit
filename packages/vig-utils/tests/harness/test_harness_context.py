"""refcheck R7, the context layout guards, and ``harness context template``.

ADR-harness §7, test-port category 10: each R7 guard and the ``CLAUDE.md``
import rule. Every case runs against synthetic fixture config in a temp git
repo, and its docstring names the bypass it kills.

The fixture config's context directories are the root, ``src/core`` and
``tests/core`` (where the live ADR's ``Scope`` globs root) and ``docs/guide``
(where the ``docs`` area's ``area_paths`` glob roots).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from harness_fixtures import git, write_repo
from vig_utils.harness.cli import main

if TYPE_CHECKING:
    from pathlib import Path

SHIM = "@AGENTS.md\n"
DIRS = ("", "src/core", "tests/core", "docs/guide")
MANIFEST = "DEVKIT_VERSION=2.0.0\nDEVKIT_REPO=owner/name\n"
BEGIN = "<!-- harness:governing-adrs:begin -->"
END = "<!-- harness:governing-adrs:end -->"


def _pair(directory: str) -> dict[str, str]:
    prefix = f"{directory}/" if directory else ""
    return {
        f"{prefix}AGENTS.md": f"# {directory or 'root'}\n",
        f"{prefix}CLAUDE.md": SHIM,
    }


def layout(root: Path, context: str = "", **files: str | None) -> Path:
    """A git repo listing only R7, every context directory holding its pair."""
    content = {".vig-os": MANIFEST}
    for directory in DIRS:
        content |= _pair(directory)
    content |= files
    extra = f"refcheck: {{rules: [R7]}}\ncontext: {{{context}}}\n"
    write_repo(root, extra, **content)
    git(root, "init", "-q", "-b", "main")
    return root


def commit(root: Path) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "c")


def failures(root: Path, capsys: pytest.CaptureFixture[str], *args: str) -> list[str]:
    """The R7 failure lines of a run; warnings are dropped."""
    code = main(["refcheck", "--root", str(root), *args])
    _, err = capsys.readouterr()
    lines = [line.removeprefix("harness refcheck: ") for line in err.splitlines()]
    lines = [line for line in lines if not line.startswith(("warning: ", "FAILED"))]
    assert (code == 0) is (lines == [])
    return lines


def test_a_complete_layout_passes(tmp_path, capsys):
    """Kills: R7 failing a layout that has every file it asks for."""
    layout(tmp_path)
    assert failures(tmp_path, capsys) == []
    main(["refcheck", "--root", str(tmp_path)])
    assert "R7: ok" in capsys.readouterr().out.splitlines()


# --- guard 1: every context directory has AGENTS.md and a CLAUDE.md --------------


def test_a_context_directory_without_its_files_fails_with_the_template(
    tmp_path, capsys
):
    """Kills: a context directory silently missing its AGENTS.md or CLAUDE.md."""
    layout(tmp_path, **{"src/core/AGENTS.md": None, "docs/guide/CLAUDE.md": None})
    assert failures(tmp_path, capsys) == [
        "R7: docs/guide: no CLAUDE.md; write one whose first line is @AGENTS.md",
        "R7: src/core: no AGENTS.md; print a template with "
        "`harness context template src/core`",
    ]


def test_the_root_is_a_context_directory(tmp_path, capsys):
    """Kills: a repo without the root pair passing because only nested dirs count."""
    layout(tmp_path, **{"AGENTS.md": None, "CLAUDE.md": None})
    assert failures(tmp_path, capsys) == [
        "R7: .: no AGENTS.md; print a template with `harness context template .`",
        "R7: .: no CLAUDE.md; write one whose first line is @AGENTS.md",
    ]


def test_scope_globs_root_before_their_first_wildcard_segment(tmp_path, capsys):
    """Kills: a one-segment wildcard (``lib/*.py``) or a file glob naming no
    context directory, and a superseded ADR's scope still demanding files."""
    adr = (
        "# Core layout\n- Status: accepted\n- Scope: `lib/*.py`, `pkg/sub/x.py`\n"
        "- Areas: core\n"
    )
    dead = "# Old\n- Status: rejected\n- Scope: `old/**`\n- Areas: core\n"
    layout(tmp_path, adr=adr, **{"docs/adr/0002-old.md": dead})
    assert failures(tmp_path, capsys) == [
        f"R7: {d}: no {name}" + hint
        for d in ("lib", "pkg/sub")
        for name, hint in (
            ("AGENTS.md", f"; print a template with `harness context template {d}`"),
            ("CLAUDE.md", "; write one whose first line is @AGENTS.md"),
        )
    ]


def test_extra_dirs_are_context_directories(tmp_path, capsys):
    """Kills: context.extra_dirs being ignored."""
    layout(tmp_path, "extra_dirs: [tools]", **{"tools/AGENTS.md": "# Tools\n"})
    assert failures(tmp_path, capsys) == [
        "R7: tools: no CLAUDE.md; write one whose first line is @AGENTS.md"
    ]


def test_the_context_directories_come_from_the_base(tmp_path, capsys):
    """Kills: a change dropping a directory from its own config to skip its files."""
    layout(tmp_path, "extra_dirs: [tools]", **_pair("tools"))
    commit(tmp_path)
    harness = tmp_path / "docs/process/harness.yaml"
    harness.write_text(harness.read_text().replace("extra_dirs: [tools]", ""))
    for name in ("AGENTS.md", "CLAUDE.md"):
        (tmp_path / "tools" / name).unlink()
    found = failures(tmp_path, capsys, "--base", "HEAD")
    assert [line.split(";")[0] for line in found] == [
        "R7: tools: no AGENTS.md",
        "R7: tools: no CLAUDE.md",
    ]


# --- the CLAUDE.md import rule ---------------------------------------------------


def test_a_claude_md_that_does_not_import_agents_md_fails_with_the_migration(
    tmp_path, capsys
):
    """Kills: a non-shim CLAUDE.md passing, so its content shadows AGENTS.md."""
    layout(tmp_path, **{"CLAUDE.md": "# My rules\n@AGENTS.md\n"})
    assert failures(tmp_path, capsys) == [
        "R7: CLAUDE.md:1: the first non-blank line must be @AGENTS.md; move the "
        "content into AGENTS.md and leave the shim, or add the import line"
    ]


def test_the_import_may_follow_blank_lines_and_precede_content(tmp_path, capsys):
    """Kills: rejecting the shim forms §7 allows (other content may follow)."""
    layout(tmp_path, **{"src/core/CLAUDE.md": "\n  \n@AGENTS.md  \nMore rules.\n"})
    assert failures(tmp_path, capsys) == []


def test_lookalike_imports_fail(tmp_path, capsys):
    """Kills: an import of another file, a fenced or decorated line passing."""
    looks = ("@./AGENTS.md\n", "@AGENTS.md extra\n", "```\n@AGENTS.md\n```\n", "")
    for at, text in enumerate(looks):
        layout(tmp_path / str(at), **{"CLAUDE.md": text})
        found = failures(tmp_path / str(at), capsys)
        assert len(found) == 1, text
        assert "must be @AGENTS.md" in found[0], text


def test_a_symlinked_context_file_fails_without_being_read(tmp_path, capsys):
    """Kills: a CLAUDE.md symlink (to AGENTS.md) crashing or passing unread."""
    layout(tmp_path, **{"CLAUDE.md": None})
    (tmp_path / "CLAUDE.md").symlink_to("AGENTS.md")
    assert failures(tmp_path, capsys) == [
        "R7: CLAUDE.md: is a symlink; write a regular file whose first line is "
        "@AGENTS.md"
    ]


# --- guard 2: line budgets -------------------------------------------------------


def test_the_root_budget_holds_at_its_limit_and_fails_past_it(tmp_path, capsys):
    """Kills: an off-by-one budget, or the root using the nested budget."""
    layout(tmp_path, "root_max_lines: 4", **{"AGENTS.md": "x\n" * 4})
    assert failures(tmp_path, capsys) == []
    layout(tmp_path / "over", "root_max_lines: 4", **{"AGENTS.md": "x\n" * 5})
    assert failures(tmp_path / "over", capsys) == [
        "R7: .: AGENTS.md, CLAUDE.md and their imports hold 5 lines, above "
        "context.root_max_lines 4"
    ]


def test_claude_md_content_counts_towards_the_budget_beside_it(tmp_path, capsys):
    """Kills: rules moved from AGENTS.md into CLAUDE.md escaping the budget."""
    files = {"src/core/AGENTS.md": "x\n" * 2, "src/core/CLAUDE.md": SHIM + "y\n"}
    layout(tmp_path, "nested_max_lines: 3", **files)
    assert failures(tmp_path, capsys) == []
    files["src/core/CLAUDE.md"] += "z\n"
    layout(tmp_path / "over", "nested_max_lines: 3", **files)
    assert failures(tmp_path / "over", capsys) == [
        "R7: src/core: AGENTS.md, CLAUDE.md and their imports hold 4 lines, above "
        "context.nested_max_lines 3"
    ]


def test_the_budget_counts_the_lines_of_imported_files(tmp_path, capsys):
    """Kills: rules moved into an imported file escaping the budget, since an
    imported file is loaded too; a file imported twice counts once."""
    files = {
        "AGENTS.md": "@docs/rules.md\n@docs/rules.md\n",
        "docs/rules.md": "x\n" * 2,
    }
    layout(tmp_path, "root_max_lines: 4", **files)
    assert failures(tmp_path, capsys) == []
    files["docs/rules.md"] += "x\n"
    layout(tmp_path / "over", "root_max_lines: 4", **files)
    assert failures(tmp_path / "over", capsys) == [
        "R7: .: AGENTS.md, CLAUDE.md and their imports hold 5 lines, above "
        "context.root_max_lines 4"
    ]


# --- guard 3: generated blocks only in nested files ------------------------------


def test_a_generated_block_marker_in_a_root_file_fails(tmp_path, capsys):
    """Kills: a generated (churning) block in the shared prefix, even fenced."""
    root = f"# Root\n```\n  {BEGIN}\n```\n"
    layout(
        tmp_path, **{"AGENTS.md": root, "CLAUDE.md": SHIM + "<!-- harness:x:end -->\n"}
    )
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:3: a generated block marker; generated blocks belong in "
        "nested files only",
        "R7: CLAUDE.md:2: a generated block marker; generated blocks belong in "
        "nested files only",
    ]


def test_a_paired_block_in_a_nested_file_passes(tmp_path, capsys):
    """Kills: guard 3 refusing the governing-ADRs block where §7 puts it."""
    nested = f"# Core\n{BEGIN}\n- ADR-0001\n{END}\n"
    layout(tmp_path, **{"src/core/AGENTS.md": nested})
    assert failures(tmp_path, capsys) == []


def test_unpaired_or_misordered_markers_in_a_nested_file_fail(tmp_path, capsys):
    """Kills: a broken block that render would splice wrongly or not at all."""
    cases = {
        f"{BEGIN}\n": "2: harness:governing-adrs:begin is never ended",
        f"{END}\n{BEGIN}\n{END}\n": "2: harness:governing-adrs:end without a begin",
        f"{BEGIN}\n<!-- harness:other:end -->\n": "3: harness:other:end inside "
        "harness:governing-adrs",
        f"{BEGIN}\n<!-- harness:inner:begin -->\n{END}\n": "3: harness:inner:begin "
        "inside harness:governing-adrs",
    }
    for at, (text, message) in enumerate(cases.items()):
        layout(tmp_path / str(at), **{"src/core/AGENTS.md": "# Core\n" + text})
        found = failures(tmp_path / str(at), capsys)
        assert found[0] == f"R7: src/core/AGENTS.md:{message}", text


# --- guard 4: no import or embed of a volatile file ------------------------------


def test_importing_a_volatile_file_fails(tmp_path, capsys):
    """Kills: NOW or a brief pulled into the cached prefix by an @ import,
    written from the root, relative from a nested file, or matched by a glob."""
    files = {
        "AGENTS.md": "# Root\nRead @docs/NOW.md first.\n",
        "src/core/AGENTS.md": "# Core\n@../../docs/tracking/briefs/m1.md\n",
    }
    layout(tmp_path, **files)
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:2: imports docs/NOW.md, which is in context.volatile",
        "R7: src/core/AGENTS.md:2: imports docs/tracking/briefs/m1.md, which is in "
        "context.volatile",
    ]


def test_non_imports_of_a_volatile_file_pass(tmp_path, capsys):
    """Kills: false positives on code, fences, addresses, home paths and links."""
    text = (
        "# Root\n`@docs/NOW.md` and me@docs/NOW.md and `x`@docs/NOW.md and @~/docs/NOW.md and "
        "@/docs/NOW.md.\n\n```\n@docs/NOW.md\n```\n\nSee [NOW](docs/NOW.md).\n"
    )
    layout(tmp_path, **{"AGENTS.md": text})
    assert failures(tmp_path, capsys) == []


def test_a_volatile_file_imported_through_another_file_fails(tmp_path, capsys):
    """Kills: laundering NOW through an intermediate import (cycles terminate)."""
    files = {
        "AGENTS.md": "# Root\n@docs/rules.md\n",
        "docs/rules.md": "@NOW.md\n@rules.md\n",
    }
    layout(tmp_path, **files)
    assert failures(tmp_path, capsys) == [
        "R7: docs/rules.md:1: imports docs/NOW.md, which is in context.volatile"
    ]


def test_importing_through_a_symlink_fails(tmp_path, capsys):
    """Kills: NOW laundered through a symlinked file or a symlinked directory,
    whose written name matches no volatile glob."""
    layout(tmp_path, **{"AGENTS.md": "@notes.md\n@d/NOW.md\n", "docs/NOW.md": "now\n"})
    (tmp_path / "notes.md").symlink_to("docs/NOW.md")
    (tmp_path / "d").symlink_to("docs")
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:1: imports notes.md, which is a symlink; import the file itself",
        "R7: AGENTS.md:2: imports d/NOW.md, which is a symlink; import the file itself",
    ]


def test_embedding_a_volatile_file_fails(tmp_path, capsys):
    """Kills: NOW embedded with image syntax, written relative or root-absolute."""
    files = {
        "AGENTS.md": "# Root\n![now](docs/NOW.md)\n",
        "docs/guide/AGENTS.md": "# Guide\n![now](/docs/NOW.md)\n",
    }
    layout(tmp_path, **files)
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:2: embeds docs/NOW.md, which is in context.volatile",
        "R7: docs/guide/AGENTS.md:2: embeds docs/NOW.md, which is in context.volatile",
    ]


def test_imports_outside_the_repository_are_ignored(tmp_path, capsys):
    """Kills: a home, absolute or parent-relative path read as a repository path
    and matched by a ``**/`` volatile glob."""
    text = "@~/NOW.md and @/abs/NOW.md and @../out/NOW.md\n"
    layout(tmp_path, "volatile: ['**/NOW.md']", **{"AGENTS.md": text})
    assert failures(tmp_path, capsys) == []


def test_embedding_through_a_symlink_fails(tmp_path, capsys):
    """Kills: NOW embedded under a symlinked file or directory name that matches
    no volatile glob."""
    files = {"AGENTS.md": "![a](notes.md)\n\n![b](d/NOW.md)\n", "docs/NOW.md": "now\n"}
    layout(tmp_path, **files)
    (tmp_path / "notes.md").symlink_to("docs/NOW.md")
    (tmp_path / "d").symlink_to("docs")
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:1: embeds notes.md, which is a symlink; embed the file itself",
        "R7: AGENTS.md:3: embeds d/NOW.md, which is a symlink; embed the file itself",
    ]


def test_an_embedded_file_is_not_followed(tmp_path, capsys):
    """Kills: an embed treated as an import, so an embedded file's own text
    would be checked and budgeted as if it were loaded."""
    files = {"AGENTS.md": "![d](docs/d.md)\n", "docs/d.md": "@NOW.md\n" + "x\n" * 99}
    layout(tmp_path, **files)
    assert failures(tmp_path, capsys) == []


def test_volatile_globs_match_case_insensitively(tmp_path, capsys):
    """Kills: ``@docs/now.md`` loading docs/NOW.md on a case-insensitive file
    system (macOS) while the case-sensitive glob match lets it through."""
    files = {"AGENTS.md": "@docs/now.md\n\n![n](DOCS/Tracking/Briefs/m1.md)\n"}
    layout(tmp_path, **files)
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:1: imports docs/now.md, which is in context.volatile",
        "R7: AGENTS.md:3: embeds DOCS/Tracking/Briefs/m1.md, which is in "
        "context.volatile",
    ]


def test_the_volatile_globs_come_from_the_config(tmp_path, capsys):
    """Kills: a hard-coded volatile list ignoring context.volatile."""
    layout(
        tmp_path,
        "volatile: [ledger/**]",
        **{"AGENTS.md": "@docs/NOW.md\n@ledger/a.md\n"},
    )
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:2: imports ledger/a.md, which is in context.volatile"
    ]


# --- guard 5: bytes along a root-to-directory path -------------------------------


def test_path_bytes_sum_the_ancestor_context_files_only(tmp_path, capsys):
    """Kills: no check when set, counting siblings, or skipping an ancestor.

    root (8 + 11 bytes) + src (6 + 11) + src/core (7 + 11) = 54 bytes; the
    sibling docs/guide files never count towards src/core.
    """
    files = {
        "AGENTS.md": "# root\n\n",
        "src/AGENTS.md": "# src\n",
        "src/CLAUDE.md": SHIM,
        "src/core/AGENTS.md": "# core\n",
        "docs/guide/AGENTS.md": "x" * 500,
    }
    layout(tmp_path, "extra_dirs: [src], path_max_bytes: 54", **files)
    found = failures(tmp_path, capsys)
    assert found == [
        "R7: docs/guide: 530 auto-loaded bytes from the root, above "
        "context.path_max_bytes 54"
    ]
    layout(tmp_path / "over", "extra_dirs: [src], path_max_bytes: 53", **files)
    assert "R7: src/core: 54 auto-loaded bytes from the root, above " in " ".join(
        failures(tmp_path / "over", capsys)
    )


def test_path_bytes_count_imported_files_once(tmp_path, capsys):
    """Kills: bytes moved into an imported file escaping path_max_bytes, or a
    file imported from two directories on one path counted twice.

    Along src/core: root (15 + 11) + src/core (19 + 11) + docs/big.md (100) =
    156 bytes; the root and src/core both import docs/big.md.
    """
    files = {
        "AGENTS.md": "@docs/big.md\nr\n",
        "src/core/AGENTS.md": "@../../docs/big.md\n",
        "docs/big.md": "x" * 100,
    }
    layout(tmp_path, "path_max_bytes: 156", **files)
    assert failures(tmp_path, capsys) == []
    layout(tmp_path / "over", "path_max_bytes: 155", **files)
    assert failures(tmp_path / "over", capsys) == [
        "R7: src/core: 156 auto-loaded bytes from the root, above "
        "context.path_max_bytes 155"
    ]


def test_managed_files_are_not_exempt(tmp_path, capsys):
    """Kills: R7 reusing refcheck's .vig-os.managed exemption, so a context file
    listed there would escape every guard."""
    managed = "src/core/AGENTS.md\nsrc/core/CLAUDE.md\n"
    files = {".vig-os.managed": managed, "src/core/CLAUDE.md": "# rules\n"}
    layout(tmp_path, **files)
    assert failures(tmp_path, capsys) == [
        "R7: src/core/CLAUDE.md:1: the first non-blank line must be @AGENTS.md; "
        "move the content into AGENTS.md and leave the shim, or add the import line"
    ]


# --- harness context template ----------------------------------------------------


def test_the_template_prints_a_nested_file_that_passes_r7(tmp_path, capsys):
    """Kills: a template that R7 itself would reject (budget, markers): the
    root's carries no generated block, a nested one carries the governing-ADRs
    block for ``harness render`` to fill."""
    assert main(["context", "template", "src/core/"]) == 0
    template = capsys.readouterr().out
    assert template.startswith("# src/core\n")
    assert [line for line in template.splitlines() if "harness:" in line] == [
        BEGIN,
        END,
    ]
    assert main(["context", "template", "."]) == 0
    root = capsys.readouterr().out
    assert "harness:" not in root
    layout(tmp_path, **{"src/core/AGENTS.md": template, "AGENTS.md": root})
    assert failures(tmp_path, capsys) == []


def test_the_template_refuses_a_directory_outside_the_root(capsys):
    """Kills: a template for a path no repository file can sit under."""
    for written in ("/abs", "../out", "a/../../out"):
        with pytest.raises(SystemExit) as error:
            main(["context", "template", written])
        assert error.value.code == 2, written
    capsys.readouterr()


# --- mutation-found cases (#2121 slice 5d) --------------------------------------

ROOT_TEMPLATE = (
    "# Agents\n\nRules for every agent in this repository. This file is "
    "auto-loaded:\nkeep it short, stable and free of volatile state.\n\n"
    "## Folder map\n\n- `docs/`: documentation\n\n## Always-rules\n\n"
    "- Rule.\n\n## Principles\n\n- Principle.\n"
)
NESTED_TEMPLATE = (
    "# src/core\n\nRules for agents working in `src/core/`, beyond the root "
    "AGENTS.md. This\nfile is auto-loaded: keep it short, and batch its "
    f"edits.\n\n## Rules\n\n- Rule.\n\n## Governing ADRs\n\n{BEGIN}\n{END}\n"
)


def test_the_templates_print_the_sections_adr_7_names(capsys):
    """Kills: a template drifting from ADR §7 (the root's folder map,
    always-rules and principles; a nested file's rules and governing-ADRs
    block), its headings recased or its text garbled."""
    for folder, expected in ((".", ROOT_TEMPLATE), ("src/core/", NESTED_TEMPLATE)):
        assert main(["context", "template", folder]) == 0
        assert capsys.readouterr().out == expected


def test_directories_keep_their_own_characters(tmp_path, capsys):
    """Kills: directory names normalised beyond their slashes, so ' docs' (a
    schema-valid extra_dirs entry) or 'toolsX' names another directory."""
    layout(tmp_path, "extra_dirs: [' docs', toolsX]", **_pair("toolsX"))
    assert failures(tmp_path, capsys) == [
        "R7:  docs: no AGENTS.md; print a template with "
        "`harness context template  docs`",
        "R7:  docs: no CLAUDE.md; write one whose first line is @AGENTS.md",
    ]
    assert main(["context", "template", "toolsX"]) == 0
    assert capsys.readouterr().out.startswith("# toolsX\n")


def test_a_deep_wildcard_roots_at_its_prefix(tmp_path, capsys):
    """Kills: 'src/**/*.py' rooting at 'src/**' instead of 'src'."""
    adr = "# Core layout\n- Status: accepted\n- Scope: `src/**/*.py`\n- Areas: core\n"
    layout(tmp_path, adr=adr)
    assert [line.split(";")[0] for line in failures(tmp_path, capsys)] == [
        "R7: src: no AGENTS.md",
        "R7: src: no CLAUDE.md",
    ]


def test_a_missing_claude_md_takes_no_import_line_off_the_budget(tmp_path, capsys):
    """Kills: a directory without CLAUDE.md having its budget eased by a line."""
    layout(tmp_path, "root_max_lines: 4", **{"AGENTS.md": "x\n" * 5, "CLAUDE.md": None})
    assert failures(tmp_path, capsys) == [
        "R7: .: no CLAUDE.md; write one whose first line is @AGENTS.md",
        "R7: .: AGENTS.md, CLAUDE.md and their imports hold 5 lines, above "
        "context.root_max_lines 4",
    ]


def test_an_empty_claude_md_fails_on_its_first_line(tmp_path, capsys):
    """Kills: an empty CLAUDE.md reported at a line it does not have."""
    layout(tmp_path, **{"CLAUDE.md": ""})
    assert failures(tmp_path, capsys) == [
        "R7: CLAUDE.md:1: the first non-blank line must be @AGENTS.md; move the "
        "content into AGENTS.md and leave the shim, or add the import line"
    ]


def test_a_symlinked_agents_md_needs_no_import_line(tmp_path, capsys):
    """Kills: a symlinked AGENTS.md told to start with the CLAUDE.md import."""
    layout(tmp_path, **{"AGENTS.md": None, "real.md": "# root\n"})
    (tmp_path / "AGENTS.md").symlink_to("real.md")
    assert (
        failures(tmp_path, capsys)[0]
        == "R7: AGENTS.md: is a symlink; write a regular file"
    )


def test_importing_a_file_symlink_below_the_root_fails(tmp_path, capsys):
    """Kills: a symlinked file two levels down passing as a regular import."""
    layout(tmp_path, **{"AGENTS.md": "# root\n@docs/link.md\n", "docs/real.md": "r\n"})
    (tmp_path / "docs/link.md").symlink_to("real.md")
    assert failures(tmp_path, capsys) == [
        "R7: AGENTS.md:2: imports docs/link.md, which is a symlink; import the "
        "file itself"
    ]


def test_external_embeds_and_the_parent_directory_are_outside(tmp_path, capsys):
    """Kills: an external image embed crashing R7, or '@..' (the root's parent)
    read as a repository path and checked against context.volatile."""
    agents = "# root\n@..\n![x](https://example.com/a.png)\n"
    layout(tmp_path, "volatile: ['.*']", **{"AGENTS.md": agents})
    assert failures(tmp_path, capsys) == []


def test_an_imported_path_that_is_a_directory_counts_no_lines(tmp_path, capsys):
    """Kills: a tracked file replaced by a directory counted as one line of text."""
    agents = "# root\n@docs/d.md\n"
    layout(tmp_path, "root_max_lines: 2", **{"AGENTS.md": agents, "docs/d.md": "d\n"})
    git(tmp_path, "add", "docs/d.md")
    (tmp_path / "docs/d.md").unlink()
    (tmp_path / "docs/d.md").mkdir()
    (tmp_path / "docs/d.md/x.txt").write_text("x\n")
    assert failures(tmp_path, capsys) == []
