"""The harness role and pass skills (#2123, slice 1; ADR-harness §1, §6).

The default-off ``harness`` group enumerates exactly the
``.claude/skills/harness_*`` directories, and no other group does: the
``skills`` group excludes them, so a consumer that disabled ``skills`` still
gets them with ``harness`` enabled, and never gets them without it. A leftover
skill directory of a disabled ``harness`` group is devkit's (pruned, reported)
only when its ``SKILL.md`` carries the managed banner the sync stamps after the
front matter; any other directory there is the consumer's.

The content contract (§6): each skill opens by deferring to the consumer's
operating model, cites numbers as ``harness.yaml: <key>`` without restating
them, and names only commands, recipes, judgment types and events that exist.

Refs: #2123
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from typing import TYPE_CHECKING
from unittest import mock

import pytest
import yaml

from tests.test_scaffold_feature_groups import _run, _seeded
from tests.workflow_scaffold import REPO_ROOT, WORKSPACE, scaffold

if TYPE_CHECKING:
    from pathlib import Path

SKILLS = (
    "harness_architect",
    "harness_lead",
    "harness_implementer",
    "harness_triage",
    "harness_consolidate",
    "harness_demo-review",
    "harness_premortem",
    "harness_postmortem",
    "harness_tuning",
)
PLAIN = "DEVKIT_VERSION=1.0.0\n"
ENABLED = "DEVKIT_VERSION=1.0.0\nDEVKIT_FEATURES_ENABLED=harness\n"
NO_LEGACY = "DEVKIT_FEATURES_DISABLED=skills,worktree\n"
HARNESS_PKG = REPO_ROOT / "packages/vig-utils/src/vig_utils/harness"
SEED_HARNESS = WORKSPACE / "docs/process/harness.yaml"
SEED_OWNERSHIP = WORKSPACE / "docs/process/ownership.yaml"
MANAGED_BANNER = "<!-- Managed by vigOS devkit"


def _tree(tmp_path: Path, name: str, manifest: str) -> Path:
    proc = _run(tmp_path, name, manifest)
    assert proc.returncode == 0, proc.stderr
    return tmp_path / name


def _rescaffold(tmp_path: Path, seed: Path, name: str, *, preview: bool = False):
    proc = scaffold(tmp_path, seed=seed, name=name, check=False, preview=preview)
    assert proc.returncode == 0, proc.stderr
    return proc


def _skill_dirs(tree: Path) -> list[str]:
    return sorted(p.name for p in (tree / ".claude/skills").glob("harness_*"))


# --- what the group scaffolds ---------------------------------------------------


def test_the_template_ships_exactly_the_adr_skill_set() -> None:
    assert _skill_dirs(WORKSPACE) == sorted(SKILLS)
    assert _skill_dirs(REPO_ROOT) == sorted(SKILLS)


def test_disabled_ships_no_harness_skill(tmp_path: Path) -> None:
    """Since 2.0.0 a default scaffold ships no skill at all (#2123)."""
    tree = _tree(tmp_path, "plain", PLAIN)
    assert not (tree / ".claude/skills").exists()


def test_enabled_ships_every_harness_skill(tmp_path: Path) -> None:
    tree = _tree(tmp_path, "enabled", ENABLED)
    assert _skill_dirs(tree) == sorted(SKILLS)
    for name in SKILLS:
        assert (tree / ".claude/skills" / name / "SKILL.md").is_file(), name


def test_skills_disabled_keeps_the_harness_skills(tmp_path: Path) -> None:
    """The slice-order guard (#2123): disabling ``skills`` (and ``worktree``)
    leaves exactly the harness set, on a fresh scaffold and on an upgrade."""
    tree = _tree(tmp_path, "only", ENABLED + NO_LEGACY)
    names = sorted(p.name for p in (tree / ".claude/skills").iterdir())
    assert names == sorted(SKILLS)
    proc = _rescaffold(tmp_path, tree, "again")
    assert _skill_dirs(tmp_path / "again") == sorted(SKILLS)
    assert "Pruning .claude/skills/harness_" not in proc.stdout


def test_the_managed_list_names_the_skills_only_when_enabled(
    tmp_path: Path,
) -> None:
    rel = ".claude/skills/harness_lead/SKILL.md"
    enabled = (_tree(tmp_path, "on", ENABLED) / ".vig-os.managed").read_text()
    plain = (_tree(tmp_path, "off", PLAIN) / ".vig-os.managed").read_text()
    assert rel in enabled.splitlines()
    assert "harness_" not in plain


# --- disabling, and the provenance rule -------------------------------------------


def test_disabling_prunes_the_managed_skills(tmp_path: Path) -> None:
    first = _tree(tmp_path, "first", ENABLED)
    (first / ".vig-os").write_text(PLAIN)
    preview = _rescaffold(tmp_path, first, "preview", preview=True)
    assert "DELETED" in preview.stdout
    deletions = preview.stdout.split("DELETED", 1)[-1]
    proc = _rescaffold(tmp_path, first, "second")
    assert _skill_dirs(tmp_path / "second") == []
    for name in SKILLS:
        rel = f".claude/skills/{name}"
        assert rel in deletions, rel
        assert f"Pruning {rel} for feature 'harness' (not enabled)" in proc.stdout


def _own_skill(seed: Path, name: str, text: str) -> Path:
    skill = seed / ".claude/skills" / name / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(text)
    return skill


def test_a_consumer_skill_at_a_harness_path_is_left_alone(tmp_path: Path) -> None:
    """A never-enabled consumer's own ``harness_lead`` skill has no banner."""
    seed = _seeded(tmp_path, "own", PLAIN)
    text = "---\nname: harness_lead\ndescription: mine\n---\n\n# Mine\n"
    _own_skill(seed, "harness_lead", text)
    preview = _rescaffold(tmp_path, seed, "own-preview", preview=True)
    proc = _rescaffold(tmp_path, seed, "own-tree")
    skill = tmp_path / "own-tree/.claude/skills/harness_lead/SKILL.md"
    assert skill.read_text() == text
    assert "harness_lead" not in preview.stdout
    assert "harness_lead" not in proc.stdout


BANNER_LINE = f"{MANAGED_BANNER} — regenerated on upgrade; local edits are lost. -->"


@pytest.mark.parametrize(
    "text",
    [
        "---\nname: harness_triage\n---\n\n" + BANNER_LINE + "\n",
        BANNER_LINE + "\n",
        "---\nname: harness_triage\n" + BANNER_LINE + "\n",
        "",
    ],
    ids=["banner-after-a-blank", "no-front-matter", "unterminated", "empty"],
)
def test_a_banner_outside_the_header_slot_is_not_provenance(
    tmp_path: Path, text: str
) -> None:
    """Only the line right after the closing front-matter line is the slot."""
    seed = _seeded(tmp_path, "quoted", PLAIN)
    _own_skill(seed, "harness_triage", text)
    preview = _rescaffold(tmp_path, seed, "quoted-preview", preview=True)
    proc = _rescaffold(tmp_path, seed, "quoted-tree")
    assert (
        tmp_path / "quoted-tree/.claude/skills/harness_triage/SKILL.md"
    ).read_text() == text
    assert "harness_triage" not in preview.stdout
    assert "harness_triage" not in proc.stdout


def test_a_crlf_managed_skill_is_still_devkits(tmp_path: Path) -> None:
    """A CRLF checkout (``core.autocrlf``) of a managed skill is pruned too, as
    a CRLF managed plain file is."""
    first = _tree(tmp_path, "first", ENABLED)
    for skill in (first / ".claude/skills").glob("harness_*/SKILL.md"):
        skill.write_bytes(skill.read_bytes().replace(b"\n", b"\r\n"))
    (first / ".vig-os").write_text(PLAIN)
    _rescaffold(tmp_path, first, "second")
    assert _skill_dirs(tmp_path / "second") == []


def test_a_symlinked_skill_is_left_alone(tmp_path: Path) -> None:
    """A symlinked directory or SKILL.md is never devkit's, banner or not.

    The scaffold helper's seed copy follows symlinks, so the links are made in
    the tree the upgrade then runs in (no seed).
    """
    tree = tmp_path / "tree"
    shutil.copytree(_tree(tmp_path, "first", ENABLED), tree, symlinks=True)
    skills = tree / ".claude/skills"
    (tree / "elsewhere").mkdir()
    (skills / "harness_tuning").rename(tree / "elsewhere/harness_tuning")
    (skills / "harness_tuning").symlink_to("../../elsewhere/harness_tuning")
    managed = skills / "harness_premortem/SKILL.md"
    managed.rename(tree / "premortem.md")
    managed.symlink_to("../../../premortem.md")
    (tree / ".vig-os").write_text(PLAIN)
    proc = scaffold(tmp_path, name="tree", check=False)
    assert proc.returncode == 0, proc.stderr
    assert _skill_dirs(tree) == ["harness_premortem", "harness_tuning"]
    assert (skills / "harness_tuning").is_symlink()
    assert (skills / "harness_tuning/SKILL.md").is_file()
    assert managed.is_symlink() and managed.is_file()


# --- the content contract (ADR-harness §6) --------------------------------------


def _skill_text(name: str) -> str:
    return (WORKSPACE / ".claude/skills" / name / "SKILL.md").read_text()


def _front_matter(text: str) -> tuple[dict, list[str]]:
    lines = text.splitlines()
    assert lines[0] == "---"
    end = lines.index("---", 1)
    return yaml.safe_load("\n".join(lines[1:end])), lines[end + 1 :]


def _skill_files() -> list[Path]:
    return sorted((WORKSPACE / ".claude/skills").glob("harness_*/*.md"))


def test_the_content_checks_see_every_file() -> None:
    """The parametrized checks below would pass vacuously on an empty glob."""
    assert len(_skill_files()) == len(SKILLS) + 1


# Every Markdown file of the set, the shared judge reference included.
EACH_FILE = pytest.mark.parametrize(
    "path", _skill_files(), ids=lambda p: f"{p.parent.name}/{p.name}"
)


def _spans(path: Path) -> list[str]:
    """Inline code spans, with a span that wraps a line read as one space."""
    return re.findall(r"`([^`]+)`", re.sub(r"\s+", " ", path.read_text()))


def _key_exists(doc: dict, dotted: str) -> bool:
    node = doc
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


@pytest.mark.parametrize("name", SKILLS)
def test_each_skill_opens_by_deferring_to_the_operating_model(name: str) -> None:
    meta, body = _front_matter(_skill_text(name))
    assert meta["name"] == name
    assert meta["description"].strip()
    assert "disable-model-invocation" not in meta
    assert body[0].startswith(MANAGED_BANNER), body[0]
    prose = [line for line in body if line and not line.startswith(("<!--", "#"))]
    assert "`docs/process/operating-model.md`" in " ".join(prose[:2]), name


@EACH_FILE
def test_every_cited_config_key_exists(path: Path) -> None:
    seeds = {
        "harness.yaml": yaml.safe_load(SEED_HARNESS.read_text()),
        "ownership.yaml": yaml.safe_load(SEED_OWNERSHIP.read_text()),
    }
    for span in _spans(path):
        match = re.fullmatch(r"(harness\.yaml|ownership\.yaml): ([a-z_.]+)", span)
        if match:
            assert _key_exists(seeds[match[1]], match[2]), span


def _numbers(node: object) -> set[str]:
    if isinstance(node, dict):
        return set().union(*(_numbers(v) for v in node.values()))
    if isinstance(node, list):
        return set().union(set(), *(_numbers(v) for v in node))
    if isinstance(node, float) or (isinstance(node, int) and node >= 10):
        return {f"{node:g}", str(node)}
    return set()


@EACH_FILE
def test_no_skill_restates_a_tunable_number(path: Path) -> None:
    """A number lives in harness.yaml; a skill names its key instead.

    Every float and every integer of two or more digits in the seed is
    checked. Single digits (caps such as ``open_prs_max``) are left out: exit
    codes and section numbers would make the check fire on prose.
    """
    numbers = _numbers(yaml.safe_load(SEED_HARNESS.read_text()))
    words = set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", path.read_text()))
    assert not words & numbers, sorted(words & numbers)


class _ParserCapturedError(Exception):
    def __init__(self, parser: argparse.ArgumentParser) -> None:
        self.parser = parser


def _harness_parser() -> argparse.ArgumentParser:
    """The ``harness`` CLI's own parser, captured before it parses anything."""
    from vig_utils.harness.cli import main

    def capture(self: argparse.ArgumentParser, *_: object, **__: object) -> None:
        raise _ParserCapturedError(self)

    with mock.patch.object(argparse.ArgumentParser, "parse_args", capture):
        try:
            main([])
        except _ParserCapturedError as parsed:
            return parsed.parser
    raise AssertionError("harness main never parsed its arguments")


def _subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def _harness_command(
    words: list[str],
) -> tuple[argparse.ArgumentParser | None, list[str]]:
    """The leaf parser ``harness <words>`` names, and the words after it.

    None when a word names no command, or the words stop at a group.
    """
    parser, rest = _harness_parser(), list(words)
    while (choices := _subcommands(parser)) and rest and rest[0] in choices:
        parser = choices[rest.pop(0)]
    return (None if _subcommands(parser) else parser), rest


def _choice_errors(action: argparse.Action, token: str) -> list[str]:
    """The alternatives of literal ``token`` (split on ``|``) outside the
    choices of ``action``; none for a ``<placeholder>`` or a free value."""
    if not action.choices or token.startswith("<"):
        return []
    return [alt for alt in token.split("|") if alt not in action.choices]


def _argument_errors(parser: argparse.ArgumentParser, tokens: list[str]) -> list[str]:
    """Each token of a citation that ``parser`` does not take as written.

    A flag must be one of the command's option strings exactly (argparse's
    prefix matching would accept a shortened one); each other word is a
    positional, at most as many as the command has. A literal value, of an
    option or a positional, must be among its choices.
    """
    options = {flag: act for act in parser._actions for flag in act.option_strings}
    positionals = [act for act in parser._actions if not act.option_strings]
    errors, given, tokens = [], [], list(tokens)
    while tokens:
        token = tokens.pop(0)
        if token.startswith("-"):
            if token not in options:
                errors.append(token)
            elif options[token].nargs != 0 and tokens:
                errors += _choice_errors(options[token], tokens.pop(0))
        else:
            given.append(token)
    if len(given) > len(positionals):
        errors.append(" ".join(given[len(positionals) :]))
    for token, action in zip(given, positionals, strict=False):
        errors += _choice_errors(action, token)
    return errors


def _recipe_params() -> dict[str, int]:
    """Each ``justfile.harness`` recipe and its number of parameters."""
    text = (WORKSPACE / "justfile.harness").read_text()
    return {
        match[1]: len(re.findall(r"(?:^|\s)[a-z][a-z_-]*(?==|\s|$)", match[2]))
        for match in re.finditer(r"^([a-z][a-z-]*)(.*):$", text, re.M)
    }


def _event_names(node: object = None) -> list[str]:
    """The closed ``eventName`` enum of the event schema."""
    if node is None:
        path = HARNESS_PKG / "schemas/events.v1.schema.json"
        node = json.loads(path.read_text())
    if isinstance(node, dict):
        if "eventName" in node and "enum" in node["eventName"]:
            return node["eventName"]["enum"]
        return [name for value in node.values() for name in _event_names(value)]
    if isinstance(node, list):
        return [name for value in node for name in _event_names(value)]
    return []


def _citation_errors(spans: list[str]) -> list[str]:
    """Each cited command, flag, recipe, type or event that does not exist.

    A ``harness ...`` span is checked against its own command only; a bare
    ``--flag`` span against the ``harness`` command cited last before it. A
    flag of another tool (``gh pr view --json``) is not ours to check.
    """
    errors: list[str] = []
    recipes = _recipe_params()
    types = {p.stem for p in (HARNESS_PKG / "judgments").glob("*.json")}
    events = set(_event_names())
    command: argparse.ArgumentParser | None = None
    for span in spans:
        words = span.split()
        if words[0] == "harness" and len(words) > 1:
            command, rest = _harness_command(words[1:])
            if command is None:
                errors.append(span)
            else:
                errors += [f"{span}: {e}" for e in _argument_errors(command, rest)]
        elif span.startswith("--"):
            if command is None:
                errors.append(f"{span}: no harness command cited before it")
            else:
                errors += [f"{span}: {e}" for e in _argument_errors(command, words)]
        elif words[0] == "just":
            args = words[2:]
            if (
                len(words) < 2
                or len(args) > recipes.get(words[1], -1)
                or any(arg.startswith("-") for arg in args)
            ):
                errors.append(span)
        elif re.fullmatch(r"(harness|context)\.[a-z_.]+", span) and span not in (
            "harness.yaml",
        ):
            if span not in events and span not in {
                "harness.version",
                "harness.files_hash",
            }:
                errors.append(span)
        elif re.fullmatch(r"[a-z_]+\.[a-z_]+", span) and not span.endswith(
            (".yaml", ".md", ".json", ".jsonl")
        ):
            if span not in types:
                errors.append(span)
    return errors


@EACH_FILE
def test_every_command_recipe_type_and_event_exists(path: Path) -> None:
    assert not _citation_errors(_spans(path))


# Citations the check must refuse, each with what makes it wrong.
REJECTED = {
    "shortened flag": ["harness judge record --call <id>"],
    "flag cut at a hyphen": ["harness judge record --call-id <id> --provider-call x"],
    "flag of a sibling subcommand": [
        "harness judge record --call-id <id> --label x",
        "harness judge verdict <call_id> right --label x",
    ],
    "bare flag of a sibling subcommand": [
        "harness judge record --call-id <id>",
        "harness judge prepare <type>",
        "--label",
    ],
    "extra positional": ["harness check foo"],
    "value outside the choices": ["harness judge verdict <call_id> maybe"],
    "option value outside its choices": [
        "harness judge record --call-id <id> --provider bogus"
    ],
    "unknown command": ["harness bogus"],
    "group without its subcommand": ["harness judge"],
    "recipe flag": ["just ci-local --bogus"],
    "extra recipe argument": ["just ci-local <pr> <extra>"],
    "unknown recipe": ["just bogus"],
}


@pytest.mark.parametrize("spans", REJECTED.values(), ids=REJECTED.keys())
def test_the_citation_check_refuses_a_wrong_citation(spans: list[str]) -> None:
    assert _citation_errors(spans), spans


# Citations the check must accept: one of each shape the skills use.
ACCEPTED = {
    "flags of the command": ["harness judge record --call-id <id> --provider s1"],
    "bare flag after its command": ["harness judge record --call-id <id>", "--p"],
    "positionals and choices": ["harness judge verdict <call_id> right|wrong"],
    "repeatable option value": ["harness judge prepare <type> --input <n>=@<f>"],
    "flag of another tool": ["gh pr view <pr> --json headRefOid"],
    "recipe with all its arguments": ["just prcheck <base> <pr> <head-sha>"],
}


@pytest.mark.parametrize("spans", ACCEPTED.values(), ids=ACCEPTED.keys())
def test_the_citation_check_accepts_a_right_citation(spans: list[str]) -> None:
    assert not _citation_errors(spans), spans


def test_no_root_context_file_imports_a_skill() -> None:
    """On demand only (§6): auto-loaded context is paid in cache per agent."""
    for rel in ("AGENTS.md", "CLAUDE.md"):
        assert "harness_" not in (WORKSPACE / rel).read_text(), rel
