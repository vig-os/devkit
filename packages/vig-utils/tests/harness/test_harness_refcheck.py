"""``harness refcheck`` R1–R5 and its runner (ADR-harness §2, §5; test port 8).

Every case runs against synthetic fixture config in a temp git repo. Its
docstring names the bypass it kills.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import yaml
from harness_fixtures import consumer, git, write_repo
from vig_utils.harness import events
from vig_utils.harness.cli import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

ITEMS = "docs/tracking/items.yaml"
INDEX = "docs/adr/README.md"
ADR1 = "docs/adr/0001-core-layout.md"
ONE_ROW = "# ADR index\n\n- [0001](0001-core-layout.md)\n"


def item(key: str, **fields) -> dict:
    """A valid open item; ``fields`` override."""
    return {
        "key": key,
        "title": f"Title {key}",
        "kind": "feature",
        "milestone": "m1",
        "areas": ["core"],
        "status": "decided",
        "summary": "S.",
        "source": ["src/core/a.py"],
        "verify": [{"method": "test", "ref": "tests/core/test_a.py"}],
        **fields,
    }


def make(root: Path, rules: str, refcheck: str = "", **files: str) -> Path:
    """A git repo (nothing committed) whose refcheck lists ``rules``."""
    content = {
        ITEMS: yaml.safe_dump([item("alpha", aliases=["old-alpha"])]),
        "src/core/a.py": "",
        "tests/core/test_a.py": "",
        **files,
    }
    write_repo(root, f"refcheck: {{rules: [{rules}]{refcheck}}}\n", **content)
    git(root, "init", "-q", "-b", "main")
    return root


def commit(root: Path, message: str = "c") -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def run(root: Path, capsys: pytest.CaptureFixture[str], *args: str):
    code = main(["refcheck", "--root", str(root), *args])
    out, err = capsys.readouterr()
    return code, out, err


def failures(root: Path, capsys: pytest.CaptureFixture[str], *args: str) -> list[str]:
    """The failure lines of a run; warnings (telemetry, deprecations) are dropped."""
    code, _, err = run(root, capsys, *args)
    lines = [line.removeprefix("harness refcheck: ") for line in err.splitlines()]
    lines = [line for line in lines if not line.startswith("warning: ")]
    assert (code == 0) is (lines == [])
    return [line for line in lines if not line.startswith("FAILED")]


# --- runner -------------------------------------------------------------------


def test_listed_rules_report_ok_and_unlisted_ones_disabled(tmp_path, capsys):
    """Kills: an unlisted rule running anyway, or a run that prints nothing."""
    make(tmp_path, "R1, R3", **{"docs/a.md": "[gone](missing.md) [[alpha]]\n"})
    code, out, _ = run(tmp_path, capsys)
    assert (code, failures(tmp_path, capsys)) == (0, [])
    lines = out.splitlines()
    assert lines[:3] == ["R1: ok", "R2: disabled", "R3: ok"]
    assert lines[3:10] == [f"R{n}: disabled" for n in range(4, 11)]
    assert lines[-1].startswith("harness refcheck: OK (2 rules, ")


# --- devkit-managed files (#2164) -----------------------------------------------

MANAGED_LIST = ".vig-os.managed"
NO_LIST = (
    "harness refcheck: note: no .vig-os.managed, so every Markdown file is"
    " checked, devkit-managed ones included"
)
BROKEN = "[[beta]] [x](gone.md)\n"


def test_the_managed_paths_are_not_checked(tmp_path, capsys):
    """Kills: refcheck failing a consumer on files devkit manages there."""
    listed = "# Managed by vigOS devkit\n.claude/skills/x/README.md\ndocs/managed.md\n"
    make(
        tmp_path,
        "R1, R2",
        **{
            MANAGED_LIST: listed,
            "docs/managed.md": BROKEN,
            ".claude/skills/x/README.md": BROKEN,
            "docs/own.md": BROKEN,
        },
    )
    assert failures(tmp_path, capsys) == [
        "R1: docs/own.md:1: [[beta]] resolves to no key or alias",
        "R2: docs/own.md:1: link target docs/gone.md does not exist",
    ]
    _, out, _ = run(tmp_path, capsys)
    assert NO_LIST not in out


def test_only_exactly_the_listed_paths_are_skipped(tmp_path, capsys):
    """Kills: a listed directory, prefix or comment line hiding other files."""
    listed = "docs\ndocs/own\n# docs/own.md\n"
    make(tmp_path, "R1", **{MANAGED_LIST: listed, "docs/own.md": BROKEN})
    assert failures(tmp_path, capsys) == [
        "R1: docs/own.md:1: [[beta]] resolves to no key or alias",
    ]


def test_without_the_list_every_file_is_checked_and_it_says_so_once(tmp_path, capsys):
    """Kills: a missing list skipping files, or the fallback going unannounced."""
    make(tmp_path, "R1", **{"docs/managed.md": BROKEN, "docs/own.md": BROKEN})
    code, out, _ = run(tmp_path, capsys)
    assert code == 1
    assert out.splitlines().count(NO_LIST) == 1
    assert failures(tmp_path, capsys) == [
        "R1: docs/managed.md:1: [[beta]] resolves to no key or alias",
        "R1: docs/own.md:1: [[beta]] resolves to no key or alias",
    ]


def test_with_a_base_the_list_comes_from_the_base(tmp_path, capsys):
    """Kills: a PR listing its own broken file as managed to skip the check."""
    make(
        tmp_path,
        "R1",
        **{MANAGED_LIST: "docs/managed.md\n", "docs/managed.md": "[[alpha]]\n"},
    )
    commit(tmp_path)
    (tmp_path / "docs/managed.md").write_text(BROKEN)
    (tmp_path / "docs/mine.md").write_text(BROKEN)
    (tmp_path / MANAGED_LIST).write_text("docs/managed.md\ndocs/mine.md\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        "R1: docs/mine.md:1: [[beta]] resolves to no key or alias",
    ]


def test_a_list_the_base_lacks_skips_nothing(tmp_path, capsys):
    """Kills: a PR creating the list in a repo without one, as in devkit."""
    make(tmp_path, "R1", **{"docs/mine.md": "[[alpha]]\n"})
    commit(tmp_path)
    (tmp_path / "docs/mine.md").write_text(BROKEN)
    (tmp_path / MANAGED_LIST).write_text("docs/mine.md\n")
    code, out, _ = run(tmp_path, capsys, "--base", "HEAD")
    assert code == 1
    assert out.splitlines().count(NO_LIST) == 1
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        "R1: docs/mine.md:1: [[beta]] resolves to no key or alias",
    ]


def test_a_symlinked_managed_list_fails_closed(tmp_path, capsys):
    """Kills: a list read through a symlink from outside the checkout."""
    make(tmp_path, "R1", **{"docs/own.md": "[[alpha]]\n", "elsewhere": "docs/own.md\n"})
    (tmp_path / MANAGED_LIST).symlink_to("elsewhere")
    code, _, err = run(tmp_path, capsys)
    assert code == 1
    assert ".vig-os.managed" in err


def test_r7_listed_runs_through_the_runner(tmp_path, capsys):
    """Kills: R7 listed but silently passing in a repo without its context files.

    The cases of each R7 guard are in test_harness_context.py.
    """
    make(tmp_path, "R1, R7")
    found = failures(tmp_path, capsys)
    assert len(found) == 8
    assert found[0] == (
        "R7: .: no AGENTS.md; print a template with `harness context template .`"
    )
    assert all(line.startswith("R7: ") for line in found)


def test_r5_listed_without_its_input_is_a_config_error(tmp_path, capsys):
    """Kills: a listed rule with no inputs skipping instead of failing."""
    make(tmp_path, "R5")
    assert failures(tmp_path, capsys) == [
        "docs/process/harness.yaml: refcheck.rules lists R5 but probe_index is "
        "not configured"
    ]


def test_outside_a_git_repository_it_fails_closed(tmp_path, capsys):
    """Kills: listing files from disk when git cannot say what is tracked."""
    write_repo(tmp_path, "refcheck: {rules: [R2]}\n")
    (found,) = failures(tmp_path, capsys)
    assert found.startswith("cannot list the files of")


# --- base-ref invariants (test port 8) ----------------------------------------


def test_rules_and_inputs_come_from_the_base_not_the_change(tmp_path, capsys):
    """Kills: a PR switching R2 off, or excluding its file, in its own config."""
    make(tmp_path, "R2")
    commit(tmp_path)
    harness = tmp_path / "docs/process/harness.yaml"
    harness.write_text(
        "contract: 1\nversion: 1.0.0\n"
        "refcheck: {rules: [R1], markdown: {exclude: [docs/a.md]}}\n"
    )
    (tmp_path / "docs/a.md").write_text("[x](missing.md)\n")
    assert failures(tmp_path, capsys) == []
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        "R2: docs/a.md:1: link target docs/missing.md does not exist"
    ]


def test_a_bad_base_fails_closed(tmp_path, capsys):
    """Kills: an unresolvable base falling back to the working tree's config."""
    make(tmp_path, "R1")
    commit(tmp_path)
    (found,) = failures(tmp_path, capsys, "--base", "no-such-ref")
    assert "cannot resolve git ref 'no-such-ref'" in found


def test_a_rename_breaks_the_old_link_and_resolves_the_new(tmp_path, capsys):
    """Kills: a renamed file still resolving under its old name."""
    make(tmp_path, "R2", **{"docs/a.md": "[b](b.md)\n", "docs/b.md": "# B\n"})
    commit(tmp_path)
    git(tmp_path, "mv", "docs/b.md", "docs/b ü.md")
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        "R2: docs/a.md:1: link target docs/b.md does not exist"
    ]
    (tmp_path / "docs/a.md").write_text("[b](<b ü.md>) [c](b%20%C3%BC.md#b)\n")
    assert failures(tmp_path, capsys, "--base", "HEAD") == []


def test_a_file_deleted_from_disk_is_not_a_link_target(tmp_path, capsys):
    """Kills: a tracked file removed by plain rm or mv still resolving."""
    files = {
        "docs/a.md": "[b](b.md) [c](c.md)\n",
        "docs/b.md": "b\n",
        "docs/c.md": "c\n",
    }
    make(tmp_path, "R2", **files)
    commit(tmp_path)
    (tmp_path / "docs/b.md").unlink()
    (tmp_path / "docs/c.md").rename(tmp_path / "docs/moved.md")
    assert failures(tmp_path, capsys) == [
        "R2: docs/a.md:1: link target docs/b.md does not exist",
        "R2: docs/a.md:1: link target docs/c.md does not exist",
    ]


def test_ignored_files_are_neither_checked_nor_link_targets(tmp_path, capsys):
    """Kills: a link resolving only on the author's disk, or a vendored tree."""
    make(
        tmp_path,
        "R2",
        **{
            ".gitignore": "build/\n",
            "build/x.md": "[x](nowhere.md)\n",
            "docs/a.md": "[x](../build/x.md)\n",
        },
    )
    assert failures(tmp_path, capsys) == [
        "R2: docs/a.md:1: link target build/x.md does not exist"
    ]


def test_a_symlinked_markdown_file_is_not_followed(tmp_path, capsys):
    """Kills: a link escaping the tree, or a crash on a CLAUDE.md shim symlink."""
    make(tmp_path, "R1, R2", **{"AGENTS.md": "[[alpha]] [a](docs/x.md)\n"})
    (tmp_path / "docs/x.md").write_text("x\n")
    (tmp_path / "CLAUDE.md").symlink_to("AGENTS.md")
    assert failures(tmp_path, capsys) == []
    (tmp_path / "docs/x.md").write_text("[c](../CLAUDE.md#top) [d](../nope.md)\n")
    assert failures(tmp_path, capsys) == [
        "R2: docs/x.md:1: anchor #top points into a symlink, not followed",
        "R2: docs/x.md:1: link target nope.md does not exist",
    ]


# --- R1 -----------------------------------------------------------------------


def test_r1_every_reference_resolves_to_a_key_or_alias(tmp_path, capsys):
    """Kills: a dangling [[key]] passing, or an alias not resolving."""
    text = "[[alpha]] and [[old-alpha]]\n\nsee [[beta]], [[Not A Key]]\n"
    make(tmp_path, "R1", **{"docs/a.md": text})
    assert failures(tmp_path, capsys) == [
        "R1: docs/a.md:3: [[beta]] resolves to no key or alias",
        "R1: docs/a.md:3: [[Not A Key]] resolves to no key or alias",
    ]


def test_r1_skips_code_comments_and_files_outside_the_globs(tmp_path, capsys):
    """Kills: false positives on documented syntax, excluded or non-Markdown files."""
    text = "`[[x]]` ``a [[y]]``\n```\n[[z]]\n```\n~~~~\n[[w]]\n~~~~\n<!-- [[v]] -->\n"
    make(
        tmp_path,
        "R1",
        refcheck=", markdown: {include: ['docs/**'], exclude: ['docs/old/**']}",
        **{
            "docs/a.md": text,
            "docs/old/b.md": "[[gone]]\n",
            "README.md": "[[gone]]\n",
        },
    )
    assert failures(tmp_path, capsys) == []


def test_r1_items_are_read_at_the_head_with_the_base_rules(tmp_path, capsys):
    """Kills: a key the PR removes still resolving because items came from the base."""
    make(tmp_path, "R1", **{"docs/a.md": "[[alpha]]\n"})
    commit(tmp_path)
    (tmp_path / ITEMS).write_text(yaml.safe_dump([item("beta")]))
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        "R1: docs/a.md:1: [[alpha]] resolves to no key or alias"
    ]


# --- R2 -----------------------------------------------------------------------


def test_r2_relative_links_resolve_and_external_ones_are_skipped(tmp_path, capsys):
    """Kills: a broken relative, root-relative or reference-style link passing."""
    text = (
        "[ok](b.md) [dir](../src) [root](/src/core/a.py) [web](https://x.example/y)\n"
        "[mail](mailto:a@example.com) [q](b.md?plain=1) ![img](pic.png)\n"
        "[ref][r]\n\n[r]: gone.md\n[up](../../outside.md)\n"
    )
    make(tmp_path, "R2", **{"docs/a.md": text, "docs/b.md": "b\n"})
    assert failures(tmp_path, capsys) == [
        "R2: docs/a.md:2: link target docs/pic.png does not exist",
        "R2: docs/a.md:3: link target docs/gone.md does not exist",
        "R2: docs/a.md:6: link target ../../outside.md leaves the repository",
    ]


def test_r2_anchors_resolve_to_headings_and_html_ids(tmp_path, capsys):
    """Kills: a link to a renamed heading passing because only the file exists."""
    b = '# Intro: `The` Thing!\n## Dup\n## Dup\nSetext\n---\n<a id="pin"></a>\n'
    text = (
        "[a](#local) [b](b.md#intro-the-thing) [c](b.md#dup-1) [d](b.md#setext)\n"
        "[e](b.md#pin) [f](b.md#nope) [g](#Local) [h](../src/core/a.py#L3)\n"
        "## Local\n"
    )
    make(tmp_path, "R2", **{"docs/a.md": text, "docs/b.md": b})
    assert failures(tmp_path, capsys) == [
        "R2: docs/a.md:2: anchor #nope is not in docs/b.md",
        "R2: docs/a.md:2: anchor #Local is not in docs/a.md",
    ]


def test_r2_links_inside_code_are_not_links(tmp_path, capsys):
    """Kills: false positives on example links in code blocks and spans."""
    text = "`[x](missing.md)`\n```md\n[y](missing.md)\n```\n"
    make(tmp_path, "R2", **{"docs/a.md": text})
    assert failures(tmp_path, capsys) == []


def test_a_stray_backtick_never_hides_later_paragraphs(tmp_path, capsys):
    """Kills: two stray backticks in different paragraphs masking all between."""
    text = "use a ` tick\n\n[[missing]] [x](gone.md)\n\n## H\n\nanother ` here\n"
    make(tmp_path, "R1, R2", **{"docs/a.md": text})
    assert failures(tmp_path, capsys) == [
        "R1: docs/a.md:3: [[missing]] resolves to no key or alias",
        "R2: docs/a.md:3: link target docs/gone.md does not exist",
    ]


def test_an_unclosed_fence_fails_instead_of_hiding_the_rest(tmp_path, capsys):
    """Kills: one unclosed fence silently exempting the rest of the file."""
    text = "[[alpha]]\n\n```sh\n[[missing]] [x](gone.md)\n"
    make(tmp_path, "R1, R2", **{"docs/a.md": text})
    assert failures(tmp_path, capsys) == [
        "R1: docs/a.md:3: code fence is never closed; the rest of the file is "
        "not checked",
        "R2: docs/a.md:3: code fence is never closed; the rest of the file is "
        "not checked",
    ]


def test_an_unclosed_html_comment_fails_instead_of_hiding_the_rest(tmp_path, capsys):
    """Kills: an unterminated <!-- block silently exempting the rest of the file."""
    text = "text\n\n<!-- open\n\n[[hidden1]]\n[l](missing.md)\n"
    make(tmp_path, "R1, R2", **{"docs/a.md": text})
    message = "HTML block <!-- is never closed; the rest of the file is not checked"
    assert failures(tmp_path, capsys) == [
        f"R1: docs/a.md:3: {message}",
        f"R2: docs/a.md:3: {message}",
    ]


def test_crlf_files_close_fences_and_keep_their_anchors(tmp_path, capsys):
    """Kills: a CRLF fence never closing (hiding the file) or headings lost."""
    text = "```sh\r\n[[gone]]\r\n```\r\n## Top\r\n[t](#top) [[missing]]\r\n"
    make(tmp_path, "R1, R2", **{"docs/a.md": text})
    assert failures(tmp_path, capsys) == [
        "R1: docs/a.md:5: [[missing]] resolves to no key or alias"
    ]


# --- R3 -----------------------------------------------------------------------


def test_r3_sources_and_test_refs_exist(tmp_path, capsys):
    """Kills: an item citing a deleted file or test, or a typo in a source path."""
    items = [
        item("alpha", source=["src/core", "src/core/gone.py"]),
        item(
            "beta",
            verify=[
                {"method": "test", "ref": "tests/core/test_gone.py"},
                {"method": "analysis", "ref": "free text, not a path"},
            ],
        ),
    ]
    make(tmp_path, "R3", **{ITEMS: yaml.safe_dump(items)})
    assert failures(tmp_path, capsys) == [
        f"R3: {ITEMS}: alpha: source src/core/gone.py does not exist",
        f"R3: {ITEMS}: beta: test ref tests/core/test_gone.py does not exist",
    ]


# --- R4 -----------------------------------------------------------------------


def test_r4_passes_with_one_index_row_per_adr(tmp_path, capsys):
    """Kills: a false positive on a well-formed ADR directory."""
    make(tmp_path, "R4", **{INDEX: ONE_ROW, "docs/adr/diagram.png": "x"})
    assert failures(tmp_path, capsys) == []


def test_r4_markdown_names_must_match_the_pattern(tmp_path, capsys):
    """Kills: a misnamed ADR silently dropped by the loader."""
    files = {INDEX: ONE_ROW, "docs/adr/7-misnamed.md": "# M\n- Status: accepted\n"}
    make(tmp_path, "R4", **files)
    assert failures(tmp_path, capsys) == [
        "R4: docs/adr/7-misnamed.md: file name does not match adr.name_pattern"
    ]


def test_r4_numbers_are_unique_and_statuses_valid(tmp_path, capsys):
    """Kills: two ADR-0001s, a typo'd status, a supersession pointing nowhere."""
    names = ("0001-b", "0002-c", "0003-d", "0004-e")
    rows = "".join(f"- [{n}]({n}.md)\n" for n in names)
    files = {
        INDEX: ONE_ROW + rows,
        "docs/adr/0001-b.md": "# B\n- Status: accepted\n",
        "docs/adr/0002-c.md": "# C\n- Status: Accepted\n",
        "docs/adr/0003-d.md": "# D\n- Status: superseded by 0009\n",
        "docs/adr/0004-e.md": "# E\n- Status: superseded by 0002\n",
    }
    make(tmp_path, "R4", **files)
    assert failures(tmp_path, capsys) == [
        "R4: docs/adr/0001-core-layout.md: number 0001 is also used by "
        "docs/adr/0001-b.md",
        "R4: docs/adr/0002-c.md: status 'Accepted' is not proposed, accepted, "
        "rejected or superseded by <number>",
        "R4: docs/adr/0003-d.md: superseded by 0009, which is not an ADR",
    ]


def test_r4_every_adr_has_exactly_one_index_row(tmp_path, capsys):
    """Kills: an ADR missing from the index, or listed twice."""
    files = {
        INDEX: ONE_ROW + "| 0001 | [again](./0001-core-layout.md) |\n",
        "docs/adr/0002-new.md": "# N\n- Status: proposed\n",
    }
    make(tmp_path, "R4", **files)
    assert failures(tmp_path, capsys) == [
        f"R4: {INDEX}: docs/adr/0001-core-layout.md has 2 index rows, not one",
        f"R4: {INDEX}: docs/adr/0002-new.md has 0 index rows, not one",
    ]


def test_r4_a_missing_index_fails(tmp_path, capsys):
    """Kills: deleting the index to dodge the row check."""
    make(tmp_path, "R4")
    (tmp_path / INDEX).unlink()
    assert failures(tmp_path, capsys) == [f"R4: {INDEX}: index not found"]


# --- R5 -----------------------------------------------------------------------

PROBES = ", probe_index: {file: docs/probes.md, glob: 'probes/**'}"


def test_r5_lists_every_probe_and_nothing_else(tmp_path, capsys):
    """Kills: an unlisted probe, a stale entry, or an entry outside the glob."""
    index = (
        "- [a](../probes/a.py)\n- [gone](../probes/gone.py)\n- [x](../src/core/a.py)\n"
    )
    files = {
        "docs/probes.md": index,
        "probes/a.py": "",
        "probes/deep/b c.py": "",
    }
    make(tmp_path, "R5", refcheck=PROBES, **files)
    assert failures(tmp_path, capsys) == [
        "R5: docs/probes.md: probes/deep/b c.py matches probes/** but is not listed",
        "R5: docs/probes.md: lists probes/gone.py, which is not a probes/** file",
        "R5: docs/probes.md: lists src/core/a.py, which is not a probes/** file",
    ]


def test_r5_passes_when_the_index_matches_and_fails_without_one(tmp_path, capsys):
    """Kills: a false positive on an exact index; a deleted index passing."""
    files = {"docs/probes.md": "[a](../probes/a.py) [a again](../probes/a.py)\n"}
    make(tmp_path, "R5", refcheck=PROBES, **files, **{"probes/a.py": ""})
    assert failures(tmp_path, capsys) == []
    (tmp_path / "docs/probes.md").unlink()
    assert failures(tmp_path, capsys) == ["R5: docs/probes.md: index not found"]


# --- the harness.refcheck event (ADR-harness §3) ------------------------------

LANES = "events: {lanes: [lane-a]}\n"
ENV = ("OTEL_RESOURCE_ATTRIBUTES", "role=ci,lane=lane-a")


def plain(value):
    """An OTLP AnyValue (decoded by events.validate) as a plain Python value."""
    if isinstance(value, dict) and len(value) == 1:
        ((kind, inner),) = value.items()
        if kind == "kvlistValue":
            return {key: plain(item) for key, item in inner.items()}
        if kind == "arrayValue":
            return [plain(item) for item in inner]
        return inner
    return value


def events_of(root: Path) -> list[dict]:
    """Every recorded event as {"name", "resource", "attributes"}, validated."""
    sink = root / ".harness/events.jsonl"
    found = []
    for line in sink.read_text().splitlines() if sink.exists() else []:
        doc = events.validate(json.loads(line))
        (resource_logs,) = doc["resourceLogs"]
        (record,) = resource_logs["scopeLogs"][0]["logRecords"]
        found.append(
            {
                "name": record["eventName"],
                "resource": plain(
                    {"kvlistValue": resource_logs["resource"]["attributes"]}
                ),
                "attributes": plain({"kvlistValue": record["attributes"]}),
            }
        )
    return found


def consumer_repo(root: Path, rules: str, **files: str) -> Path:
    """A git repo with the manifest and AGENTS.md the event stamp needs."""
    files = {ITEMS: yaml.safe_dump([item("alpha")]), "src/core/a.py": "", **files}
    files |= {"tests/core/test_a.py": ""}
    consumer(root, f"refcheck: {{rules: [{rules}]}}\n" + LANES, **files)
    git(root, "init", "-q", "-b", "main")
    return root


def test_a_run_records_one_refcheck_event(tmp_path, capsys, monkeypatch):
    """Kills: a run recording nothing, or an event that miscounts its rules
    (one failure per rule instead of the rule's failure count)."""
    monkeypatch.setenv(*ENV)
    adr = "docs/adr/0002-no-scope.md"
    files = {"docs/a.md": "[[gone]] [[alpha]] [[lost]]\n", adr: "# N\n- Areas: —\n"}
    consumer_repo(tmp_path, "R1, R2, R9", **files)
    assert failures(tmp_path, capsys) == [
        "R1: docs/a.md:1: [[gone]] resolves to no key or alias",
        "R1: docs/a.md:1: [[lost]] resolves to no key or alias",
        f"R9: {adr}: header has no Scope line",
    ]
    (event,) = events_of(tmp_path)
    attributes = event["attributes"]
    duration = attributes.pop("duration_ms")
    assert event["name"] == "harness.refcheck"
    assert attributes == {
        "outcome": "fail",
        "failures": {"R1": 2, "R9": 1},
        "rules_enabled": ["R1", "R2", "R9"],
        "files_checked": 5,
    }
    assert duration >= 0
    assert (event["resource"]["role"], event["resource"]["lane"]) == ("ci", "lane-a")
    (tmp_path / "docs/a.md").write_text("[[alpha]]\n")
    (tmp_path / adr).write_text("# N\n- Scope: —\n- Areas: —\n")
    assert failures(tmp_path, capsys) == []
    assert events_of(tmp_path)[1]["attributes"]["outcome"] == "pass"
    assert "failures" not in events_of(tmp_path)[1]["attributes"]


def test_config_that_cannot_load_records_error(tmp_path, capsys, monkeypatch):
    """Kills: a broken config recording no event, so the failure is invisible.

    harness.yaml stays schema-valid (the stamp reads it) but points tracking at a
    directory without milestones.yaml, so loading the config fails.
    """
    monkeypatch.setenv(*ENV)
    consumer_repo(tmp_path, "R1")
    harness = tmp_path / "docs/process/harness.yaml"
    harness.write_text(harness.read_text() + "tracking: {dir: docs/nowhere}\n")
    code, _, _ = run(tmp_path, capsys)
    assert code == 1
    (event,) = events_of(tmp_path)
    attributes = event["attributes"]
    attributes.pop("duration_ms")
    assert attributes == {"outcome": "error", "rules_enabled": []}


def test_a_rule_that_cannot_read_its_inputs_records_error(
    tmp_path, capsys, monkeypatch
):
    """Kills: an R6 run without a base recorded as an ordinary failure or a pass."""
    monkeypatch.setenv(*ENV)
    consumer_repo(tmp_path, "R1, R6")
    assert failures(tmp_path, capsys) == [
        "R6: compares against the base; run harness refcheck with --base <ref>"
    ]
    (event,) = events_of(tmp_path)
    assert event["attributes"]["outcome"] == "error"
    assert "failures" not in event["attributes"]


def test_the_event_is_stamped_from_the_base(tmp_path, capsys, monkeypatch):
    """Kills: a PR bumping its own harness version onto its own telemetry."""
    monkeypatch.setenv(*ENV)
    consumer_repo(tmp_path, "R1")
    commit(tmp_path)
    harness = tmp_path / "docs/process/harness.yaml"
    harness.write_text(harness.read_text().replace("1.0.0", "1.1.0"))
    assert failures(tmp_path, capsys, "--base", "HEAD") == []
    assert failures(tmp_path, capsys) == []
    versions = [e["resource"]["harness.version"] for e in events_of(tmp_path)]
    assert versions == ["1.0.0", "1.1.0"]


def test_telemetry_never_gates(tmp_path, capsys, monkeypatch):
    """Kills: an unwritable sink or a missing manifest changing the verdict."""
    monkeypatch.setenv(*ENV)
    consumer_repo(tmp_path, "R1")
    (tmp_path / ".harness").write_text("not a directory\n")
    code, _, err = run(tmp_path, capsys)
    assert code == 0
    assert "harness refcheck: warning: harness.refcheck not recorded: " in err
    (tmp_path / ".harness").unlink()
    (tmp_path / ".vig-os").unlink()
    code, _, err = run(tmp_path, capsys)
    assert code == 0
    assert err == (
        "harness refcheck: warning: harness.refcheck not recorded: .vig-os: not found\n"
    )
    assert events_of(tmp_path) == []


# --- mutation-found cases (#2121 slice 5b) --------------------------------------


def test_a_failing_rule_is_reported_failed(tmp_path, capsys):
    """Kills: a failing rule's status line reading 'ok', or misspelt."""
    make(tmp_path, "R1", **{"docs/a.md": "[[gone]]\n"})
    code, out, _ = run(tmp_path, capsys)
    assert (code, out.splitlines()[0]) == (1, "R1: failed")


def test_a_comment_line_in_the_managed_list_skips_nothing(tmp_path, capsys):
    """Kills: a '#' comment in the managed list read as a path, skipping a file
    whose name starts with '#'."""
    listed = "# Managed by vigOS devkit\n\n#notes.md\n"
    make(tmp_path, "R1", **{MANAGED_LIST: listed, "#notes.md": BROKEN})
    assert failures(tmp_path, capsys) == [
        "R1: #notes.md:1: [[beta]] resolves to no key or alias"
    ]


def test_a_bad_base_warns_that_no_event_was_recorded(tmp_path, capsys):
    """Kills: a run whose base cannot be read stamping its event from the working
    tree (a config the PR wrote), or dropping the event silently."""
    make(tmp_path, "R1")
    _, _, err = run(tmp_path, capsys, "--base", "nope")
    assert (
        "harness refcheck: warning: harness.refcheck not recorded: the base cannot "
        "be read"
    ) in err.splitlines()
    assert not (tmp_path / ".harness/events.jsonl").exists()


def test_config_warnings_are_printed(tmp_path, capsys, monkeypatch):
    """Kills: a deprecated config contract read without telling the consumer."""
    from vig_utils.harness import contract

    monkeypatch.setattr(contract, "NEWEST_MINOR", {1: 0, 2: 0})
    make(tmp_path, "R1")
    _, _, err = run(tmp_path, capsys)
    assert (
        "harness refcheck: warning: docs/process/harness.yaml: contract 1 is "
        "deprecated; this devkit reads contract 2 and drops 1 in its next major"
    ) in err.splitlines()


def test_the_event_records_the_run_duration_in_milliseconds(
    tmp_path, capsys, monkeypatch
):
    """Kills: duration_ms in seconds, offset by the clock, or mis-scaled."""
    from vig_utils.harness import refcheck

    monkeypatch.setenv(*ENV)
    consumer_repo(tmp_path, "R1")
    ticks = iter([100.0])
    monkeypatch.setattr(refcheck.time, "monotonic", lambda: next(ticks, 101.0))
    assert failures(tmp_path, capsys) == []
    (event,) = events_of(tmp_path)
    assert event["attributes"]["duration_ms"] == 1000


def test_r4_a_misnamed_file_does_not_end_the_scan(tmp_path, capsys):
    """Kills: one misnamed file in the ADR directory hiding every later ADR from R4."""
    files = {
        INDEX: ONE_ROW + "- [0002](0002-c.md)\n",
        "docs/adr/00-misnamed.md": "# M\n",
        "docs/adr/0002-c.md": "# C\n- Status: done\n",
    }
    make(tmp_path, "R4", **files)
    assert failures(tmp_path, capsys) == [
        "R4: docs/adr/00-misnamed.md: file name does not match adr.name_pattern",
        "R4: docs/adr/0002-c.md: status 'done' is not proposed, accepted, rejected "
        "or superseded by <number>",
    ]


def test_r5_a_probe_listed_with_an_anchor_is_listed(tmp_path, capsys):
    """Kills: a probe linked with a fragment read as unlisted, or the index's
    links to its own headings read as entries."""
    index = "# Probes\n\n[top](#probes) [a](../probes/a.py#L3)\n"
    files = {"docs/probes.md": index, "probes/a.py": ""}
    make(tmp_path, "R5", refcheck=PROBES, **files)
    assert failures(tmp_path, capsys) == []
