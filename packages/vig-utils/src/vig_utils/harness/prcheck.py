"""``harness prcheck``: the PR rules of ADR-harness §5.

A rule runs iff it is listed in ``prcheck.rules``; an unlisted rule prints
``<rule>: disabled``.

**Inputs.** ``--base <ref>`` is the PR's base branch, ``--head <ref>`` (default
``HEAD``) its head commit, ``--body-file`` the PR body (``-`` reads stdin) and
``--pr`` its number. The config, ``ownership.yaml``, the ADRs and the tracking
items are read at the base, never from the change itself; the changed files
are the diff from the merge base of base and head to the head (renames
detected, NUL-separated, so spaces, Unicode and renames survive); the head's
items and repro files are read at the head commit, so uncommitted files never
count. A ref, diff, body or item file that cannot be read fails closed, and so
does a base config whose ``tracking.views`` paths collide (the rule ``harness
check`` and ``harness render`` apply): a matrix view on the roadmap's path would
otherwise exempt the roadmap's hand-written lines from ``size_cap``.

**scope** (the body is parsed by :mod:`.prbody`):

- every ``Implements:`` key must be an open item on the base; items the PR
  mints and closed items confer no scope. A key and its alias count once;
- a changed path (both paths of a rename) must match ``always_allowed``,
  ``shared``, a glob an implemented item's area owns, a glob an escape
  unlocks, or be a repro test the PR files: a new file (absent at the merge
  base) that a new edge item names as its repro. An area owns the
  ``Scope`` globs of the live ADRs naming it, plus its ``area_paths``;
- **paired tests**: a ``Scope`` glob of the form ``<dir>/**`` (no wildcard in
  ``<dir>``) is a whole module, ``<dir>``'s last segment, and also owns every
  ``paired_tests`` template rendered with it. ``area_paths`` and ``shared``
  globs never own paired tests;
- ``Cross-scope: [[key]] <reason>`` unlocks the areas of an open base item the
  PR does not implement; ``Cross-scope: ADR-NNNN <reason>`` unlocks a live
  base ADR's ``Scope`` and its paired tests, and must spell the number as its
  file name does (a short form fails with a hint);
- a **planning PR** has no ``Implements:`` line and changes only
  ``always_allowed`` paths and the repro tests it files. Implements-like text
  anywhere in the raw body (hidden, quoted, commented, entity-spelled or a
  look-alike; :func:`.prbody.implements_like`) revokes the exemption. Its
  escapes are still checked;
- a PR is an **implementation PR** when it has an ``Implements:`` line or such
  text. Only the keys of a parsed ``Implements:`` line confer scope: text that
  is merely Implements-like confers none, so such a PR fails until it declares
  its keys on a plain prose line. An ``Implements:`` line whose ``[[key]]`` is
  turned into a link (by a link reference definition ``[key]: url``) or that
  carries other markup is an error, never a silent drop.

**edge_items**, for every item at the head whose kind has the ``edge`` role
(the existing ones too, so a PR cannot break an open bug's repro): ``concern``,
``found_in`` and ``repro`` are required (``severity`` defaults); ``repro``
matches ``prcheck.repro_globs`` and, while the item is open, exists at the head
with one line holding both a ``prcheck.repro_markers`` word and ``[[key]]``;
the concern's ``triage.floor`` holds. At most ``batch.edge_items_max_per_pr``
**new** edge items, counted by item: an edge item is new when neither its key
nor an alias names an edge item on the base, so aliases and renames never
count and reclassifying an item as an edge kind does. A PR that implements an
edge item (by its kind on the base) touches no ``ownership.yaml: surface`` path.

**size_cap**: added plus deleted lines of the diff, at most
``batch.pr_max_changed_lines``. Not counted: paths (the new path of a rename)
matching ``batch.uncounted``; the wholly generated views ``tracking.views.matrix``,
``tracking.views.now`` and ``<views.briefs>/<milestone id>.md`` (``harness render
--check`` keeps them generated), when both paths of the change are such views,
so renaming a hand-written file onto a view counts its lines; in
``views.roadmap``, the lines between the generated-block markers. Every file is counted as text, so a file git would
call binary counts its lines too (list such paths in ``batch.uncounted`` to
exempt them); a pure rename counts no lines.

**open_pr_cap**: at most ``batch.open_prs_max`` open implementation PRs,
including this one, from ``gh pr list`` on ``.vig-os`` ``DEVKIT_REPO`` (read at
the base). A planning PR is not held and needs no ``gh``. An **owner PR**, whose
author (from ``gh``, never from the body or a label) is in ``prcheck.owners``
at the base, is not held and never counts; every other rule still applies to it.
Another open PR counts when its raw body holds Implements-like text: ``gh``
gives no changed files to tell a planning PR apart, so the looser detection
counts it, failing closed. Without ``--pr`` (a local run before the PR exists)
the PR is not looked up and counts as one more, never as an owner. ``gh``
missing, failing, taking over 60 s (``GH_TIMEOUT``), or listing 1000 open PRs or
more (``GH_LIMIT``) fails closed.

**context_marker** (§7): a PR that changes a prefix file, the root ``AGENTS.md``
or ``CLAUDE.md`` or a ``context.prefix_files`` path (both paths of a rename,
deletions included), carries a prose line in its body starting with
``context.approval_marker`` (:func:`.prbody.carries_marker`). Both settings
come from the base. Each ``context.prefix_files`` entry is a normalised path
(the schema rejects ``./x``, ``a//b``, ``x/`` and the like), so it compares
with git's paths as written. The marker is evidence of the owner's approval, not a
lock; nested context files need none.

**Telemetry.** Every run whose base and head resolve appends one
``harness.prcheck`` event (ADR-harness §3), stamped from the base: ``outcome``
(``error`` when an input cannot be read), ``failures`` (rule id to count, on
``fail``), ``changed_files``, ``counted_lines`` (absent when a view cannot be
read), ``implements`` (implemented items),
``cross_scope`` (escape lines), ``new_edge_items`` (edge items at the head that
are not edge items on the base) and ``duration_ms``. Body text is never
recorded, and neither are the owner logins. A record that cannot be written is a
warning and never changes the exit code.
"""

from __future__ import annotations

import contextlib
import difflib
import json
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from vig_utils.harness.check import fail, require_distinct_views
from vig_utils.harness.config import load_config
from vig_utils.harness.context import AGENTS, CLAUDE
from vig_utils.harness.emit import record
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.globs import match_any
from vig_utils.harness.prbody import carries_marker, implements_like, parse_body
from vig_utils.harness.source import GitRef
from vig_utils.harness.stamp import manifest_value
from vig_utils.harness.tracking import Tracking, floor_failure, load_tracking
from vig_utils.harness.views import BEGIN, END

if TYPE_CHECKING:
    from collections.abc import Callable

    from vig_utils.harness.config import Adr, Config
    from vig_utils.harness.prbody import Body
    from vig_utils.harness.source import Stat
    from vig_utils.harness.tracking import Item

PROG = "harness prcheck"
EVENT = "harness.prcheck"
RULE_IDS = ("scope", "edge_items", "size_cap", "open_pr_cap", "context_marker")
GH_LIMIT = 1000
GH_TIMEOUT = 60  # seconds
_MODULE = re.compile(r"(?:[^*]*/)?([^*/]+)/\*\*")
OUT = "{} is outside the scope of this PR"
NO_LINE = (
    "no Implements: line, and {} is not in always_allowed or a filed repro "
    "test, so this is not a planning PR"
)
REVOKED = (
    "the body has Implements-like text but no Implements: line; a hidden, "
    "quoted or commented declaration does not count and revokes the planning "
    "exemption"
)


@dataclass
class Pr:
    """One PR: the base config and items, the head items, the diff and the body."""

    config: Config
    base: GitRef
    fork: GitRef
    head: GitRef
    stats: list[Stat]
    old: Tracking
    new: Tracking
    body: Body
    number: int | None
    text: str

    @cached_property
    def paths(self) -> list[str]:
        """Every changed path, both paths of a rename, sorted."""
        return sorted({p for stat in self.stats for p in (stat.path, stat.new)})

    def edge(self, item: Item) -> bool:
        return item.kind in self.config.vocabulary.edge_kinds

    def resolve_open(self, name: str, label: str) -> tuple[Item | None, str | None]:
        """The open base item ``name`` names, or why there is none."""
        item = self.old.resolve(name)
        if item is None:
            return None, f"{label} [[{name}]] is not an item on the base"
        if not Tracking.is_open(item, self.config.vocabulary):
            return (
                None,
                f"{label} [[{name}]] is closed on the base (status {item.status!r})",
            )
        return item, None

    @cached_property
    def implemented(self) -> tuple[dict[str, Item], list[str]]:
        """The implemented items by key, and the keys that confer no scope."""
        items, errors = {}, []
        for name in self.body.keys:
            item, error = self.resolve_open(name, "Implements")
            if item is None:
                errors.append(error)
            else:
                items[item.key] = item
        return items, errors

    @cached_property
    def new_edge(self) -> list[str]:
        """Keys of head edge items whose key and aliases name no base edge item."""

        def on_base(item: Item) -> bool:
            names = (item.key, *item.aliases)
            return any((o := self.old.resolve(n)) and self.edge(o) for n in names)

        return sorted(i.key for i in self.new.items if self.edge(i) and not on_base(i))

    @cached_property
    def filed_repros(self) -> set[str]:
        """The repro tests the PR files: new files named by the new edge items.

        A test that exists at the merge base is never a filed repro, so a new
        edge item cannot claim another area's existing test to edit it.
        """
        globs = self.config.harness["prcheck"]["repro_globs"]
        new = set(self.new_edge)
        return {
            i.repro
            for i in self.new.items
            if i.key in new
            and i.repro
            and match_any(i.repro, globs)
            and self.fork.read(i.repro) is None
        }

    def planning_allowed(self, path: str) -> bool:
        return match_any(path, self.config.ownership.always_allowed) or (
            path in self.filed_repros
        )

    @cached_property
    def planning(self) -> bool:
        """No Implements line or Implements-like text; only planning paths."""
        body = self.body
        if body.declared or body.loose:
            return False
        return all(self.planning_allowed(path) for path in self.paths)


# --- scope ----------------------------------------------------------------------


def _adr_globs(config: Config, adr: Adr) -> list[str]:
    """An ADR's Scope plus the paired tests of its whole-module globs."""
    globs = list(adr.scope)
    for glob in adr.scope:
        if module := _MODULE.fullmatch(glob):
            globs += [
                t.replace("{module}", module[1]) for t in config.ownership.paired_tests
            ]
    return globs


def _area_globs(config: Config, areas: tuple[str, ...]) -> list[str]:
    globs = []
    for area in areas:
        for adr in config.adrs:
            if adr.live and area in adr.areas:
                globs += _adr_globs(config, adr)
        globs += config.ownership.area_paths.get(area, ())
    return globs


def _adr_escape(config: Config, written: str) -> tuple[list[str], str | None]:
    prefix = config.harness["adr"]["ref_prefix"]
    number = written[len(prefix) :]
    adr = next((a for a in config.adrs if a.number == number), None)
    if adr is None:
        same = [a for a in config.adrs if number.isdigit() and a.number.isdigit()]
        same = [a for a in same if int(a.number) == int(number)]
        if same:
            spelled = f"{prefix}{same[0].number}"
            return [], f"Cross-scope {written}: write {spelled}, as its file name"
        return [], f"Cross-scope {written} is not an ADR on the base"
    if not adr.live:
        return (
            [],
            f"Cross-scope {written} is not live on the base (status {adr.status!r})",
        )
    return _adr_globs(config, adr), None


def _escape_globs(pr: Pr) -> tuple[list[str], list[str]]:
    """The globs the escapes unlock, and why an escape is invalid."""
    implemented = pr.implemented[0]
    globs, errors = [], []
    for escape in pr.body.escapes:
        if escape.key is None:
            unlocked, error = _adr_escape(pr.config, escape.adr)
        else:
            item, error = pr.resolve_open(escape.key, "Cross-scope")
            if item is not None and item.key in implemented:
                error = f"Cross-scope [[{escape.key}]] is implemented by this PR"
            unlocked = _area_globs(pr.config, item.areas) if item and not error else []
        globs += unlocked
        errors += [error] if error else []
    return globs, errors


def scope(pr: Pr) -> list[str]:
    implemented, failures = pr.implemented
    escape_globs, escape_errors = _escape_globs(pr)
    failures = [*pr.body.errors, *failures, *escape_errors]
    if not pr.body.declared:
        if pr.body.loose:
            return [*failures, REVOKED]
        return failures + [
            NO_LINE.format(p) for p in pr.paths if not pr.planning_allowed(p)
        ]
    ownership = pr.config.ownership
    areas = tuple(area for item in implemented.values() for area in item.areas)
    allowed = [*ownership.always_allowed, *ownership.shared, *escape_globs]
    allowed += _area_globs(pr.config, areas)
    return failures + [
        OUT.format(path)
        for path in pr.paths
        if not match_any(path, allowed) and path not in pr.filed_repros
    ]


# --- edge_items -------------------------------------------------------------------


def _marked(text: str, key: str, markers: list[str]) -> bool:
    words = [re.compile(rf"\b{re.escape(marker)}\b") for marker in markers]
    return any(
        f"[[{key}]]" in line and any(word.search(line) for word in words)
        for line in text.splitlines()
    )


def _repro_failure(pr: Pr, item: Item) -> str | None:
    settings = pr.config.harness["prcheck"]
    if not match_any(item.repro, settings["repro_globs"]):
        return f"repro {item.repro} does not match prcheck.repro_globs"
    if not Tracking.is_open(item, pr.config.vocabulary):
        return None
    text = pr.head.read(item.repro)
    if text is None:
        return f"repro {item.repro} does not exist"
    markers = settings["repro_markers"]
    if not _marked(text, item.key, markers):
        return (
            f"repro {item.repro} has no line with a prcheck.repro_markers marker "
            f"({', '.join(markers)}) citing [[{item.key}]]"
        )
    return None


def _edge_item_failures(pr: Pr, item: Item) -> list[str]:
    where = f"{item.path}: {item.key}"
    missing = [f for f in ("concern", "found_in", "repro") if getattr(item, f) is None]
    failures = [f"{where}: missing {field}" for field in missing]
    if item.repro is not None and (failure := _repro_failure(pr, item)):
        failures.append(f"{where}: {failure}")
    if item.concern is not None and (failure := floor_failure(item, pr.config)):
        failures.append(failure)
    return failures


def edge_items(pr: Pr) -> list[str]:
    failures = []
    for item in pr.new.items:
        if pr.edge(item):
            failures += _edge_item_failures(pr, item)
    cap = pr.config.harness["batch"]["edge_items_max_per_pr"]
    if len(pr.new_edge) > cap:
        failures.append(
            f"{len(pr.new_edge)} new edge items ({', '.join(pr.new_edge)}), above "
            f"batch.edge_items_max_per_pr {cap}"
        )
    edge = sorted(key for key, item in pr.implemented[0].items() if pr.edge(item))
    if edge:
        named = ", ".join(f"[[{key}]]" for key in edge)
        failures += [
            f"{path} is in ownership.yaml surface, and this PR implements edge item {named}"
            for path in pr.paths
            if match_any(path, pr.config.ownership.surface)
        ]
    return failures


# --- size_cap ---------------------------------------------------------------------


def _outside_block(text: str | None) -> list[str]:
    """The roadmap's lines without its generated block (all of them if malformed)."""
    lines = (text or "").splitlines()
    stripped = [line.rstrip() for line in lines]
    if stripped.count(BEGIN) != 1 or stripped.count(END) != 1:
        return lines
    begin, end = stripped.index(BEGIN), stripped.index(END)
    return lines if end < begin else lines[:begin] + lines[end + 1 :]


def _spliced_lines(pr: Pr, stat: Stat) -> int:
    old = _outside_block(pr.fork.read(stat.path))
    new = _outside_block(pr.head.read(stat.new))
    opcodes = difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
    return sum(i2 - i1 + j2 - j1 for tag, i1, i2, j1, j2 in opcodes if tag != "equal")


def _generated(config: Config) -> set[str]:
    views = config.harness["tracking"]["views"]
    briefs = {f"{views['briefs']}/{m.id}.md" for m in config.milestones}
    return {views["matrix"], views["now"], *briefs}


def counted_lines(pr: Pr) -> int:
    uncounted = pr.config.harness["batch"]["uncounted"]
    generated = _generated(pr.config)
    roadmap = pr.config.harness["tracking"]["views"]["roadmap"]
    total = 0
    for stat in pr.stats:
        if match_any(stat.new, uncounted) or {stat.path, stat.new} <= generated:
            continue
        if stat.new == roadmap:
            total += _spliced_lines(pr, stat)
        else:
            total += stat.added + stat.deleted
    return total


def size_cap(pr: Pr) -> list[str]:
    cap, lines = pr.config.harness["batch"]["pr_max_changed_lines"], counted_lines(pr)
    if lines <= cap:
        return []
    return [f"{lines} counted changed lines, above batch.pr_max_changed_lines {cap}"]


# --- open_pr_cap ------------------------------------------------------------------


def _open_prs(pr: Pr) -> list[tuple[int, str | None, str]]:
    """(number, author login, body) of every open PR, from ``gh``; fails closed."""
    gh = shutil.which("gh")
    if gh is None:
        raise ConfigError(["needs gh, which is not on PATH"])
    repo = manifest_value(pr.base, "DEVKIT_REPO")
    command = [gh, "pr", "list", "--repo", repo, "--state", "open"]
    command += ["--limit", str(GH_LIMIT), "--json", "number,author,body"]
    try:
        result = subprocess.run(
            command, capture_output=True, check=False, timeout=GH_TIMEOUT
        )
    except subprocess.TimeoutExpired as error:
        raise ConfigError([f"gh pr list timed out after {GH_TIMEOUT} s"]) from error
    if result.returncode:
        message = " ".join(result.stderr.decode(errors="replace").split())
        raise ConfigError([f"gh pr list failed (exit {result.returncode}): {message}"])
    try:
        rows = json.loads(result.stdout)
        prs = [
            (row["number"], (row["author"] or {}).get("login"), row["body"] or "")
            for row in rows
        ]
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise ConfigError([f"gh pr list returned malformed JSON: {error}"]) from error
    if len(prs) >= GH_LIMIT:
        raise ConfigError(
            [f"gh pr list returned {len(prs)} PRs; cannot count them all"]
        )
    return prs


def open_pr_cap(pr: Pr) -> list[str]:
    if pr.planning:
        return []
    prs = _open_prs(pr)
    owners = set(pr.config.harness["prcheck"]["owners"])
    if pr.number is not None:
        this = [author for number, author, _ in prs if number == pr.number]
        if not this:
            raise ConfigError([f"PR #{pr.number} is not among the open PRs"])
        if this[0] in owners:
            return []
    others = [
        number
        for number, author, body in prs
        if number != pr.number and author not in owners and implements_like(body)
    ]
    cap, total = pr.config.harness["batch"]["open_prs_max"], len(others) + 1
    if total <= cap:
        return []
    return [
        f"{total} open implementation PRs including this one, above "
        f"batch.open_prs_max {cap}"
    ]


# --- context_marker ---------------------------------------------------------------


def context_marker(pr: Pr) -> list[str]:
    settings = pr.config.harness["context"]
    prefix = {AGENTS, CLAUDE, *settings["prefix_files"]}
    marker = settings["approval_marker"]
    if carries_marker(pr.text, marker):
        return []
    return [
        f"{path} is a prefix file; the PR body needs a line starting with {marker}"
        for path in pr.paths
        if path in prefix
    ]


RULES: dict[str, Callable[[Pr], list[str]]] = {
    "scope": scope,
    "edge_items": edge_items,
    "size_cap": size_cap,
    "open_pr_cap": open_pr_cap,
    "context_marker": context_marker,
}


# --- runner -----------------------------------------------------------------------


def _read_body(body_file: str) -> str:
    try:
        if body_file == "-":
            return sys.stdin.read()
        return Path(body_file).read_text(encoding="utf-8")
    except OSError as error:
        raise ConfigError([f"{body_file}: cannot read: {error.strerror}"]) from error
    except UnicodeDecodeError as error:
        raise ConfigError([f"{body_file}: not UTF-8: {error}"]) from error


def load_pr(
    root: Path, refs: tuple[GitRef, GitRef], body: str, number: int | None
) -> Pr:
    """Read everything prcheck judges; any unreadable input is a ConfigError."""
    base, head = refs
    config = load_config(base)
    require_distinct_views(config)
    for warning in config.warnings:
        _warn(warning)
    fork = base.merge_base(head)
    stats = fork.numstat(head)
    old, new = load_tracking(base, config), load_tracking(head, config)
    parsed = parse_body(body, config.harness["adr"]["ref_prefix"])
    return Pr(config, base, fork, head, stats, old, new, parsed, number, body)


def _warn(message: str) -> None:
    print(f"{PROG}: warning: {message}", file=sys.stderr)


def _counts(pr: Pr) -> dict:
    """The event's counts; ``counted_lines`` is absent when a view cannot be read."""
    counts = {
        "changed_files": len(pr.stats),
        "implements": len(pr.implemented[0]),
        "cross_scope": len(pr.body.escapes),
        "new_edge_items": len(pr.new_edge),
    }
    with contextlib.suppress(ConfigError):
        counts["counted_lines"] = counted_lines(pr)
    return counts


def _run_rules(pr: Pr) -> tuple[list[str], dict[str, int], bool]:
    listed, failures, counts, errored = (
        pr.config.harness["prcheck"]["rules"],
        [],
        {},
        False,
    )
    for rule in RULE_IDS:
        found = []
        if rule in listed:
            try:
                found = RULES[rule](pr)
            except ConfigError as error:
                found, errored = error.errors, True
        print(
            f"{rule}: {'disabled' if rule not in listed else 'failed' if found else 'ok'}"
        )
        failures += [f"{rule}: {message}" for message in found]
        if found:
            counts[rule] = len(found)
    return failures, counts, errored


def run_prcheck(
    root: Path, base: str, head: str, body_file: str, number: int | None
) -> int:
    """Run every listed rule; exit 0 when all pass, 1 on any failure or bad input."""
    started = time.monotonic()

    def finish(refs: tuple[GitRef, GitRef], attrs: dict) -> None:
        attrs |= {"pr": number, "head_sha": refs[1].sha}
        attrs["duration_ms"] = int((time.monotonic() - started) * 1000)
        record(root, EVENT, refs[0], attrs, warn=_warn)

    try:
        refs = (GitRef(root, base), GitRef(root, head))
    except ConfigError as error:
        _warn(f"{EVENT} not recorded: the base or head cannot be resolved")
        return fail(error.errors, PROG)
    try:
        pr = load_pr(root, refs, _read_body(body_file), number)
    except ConfigError as error:
        finish(refs, {"outcome": "error"})
        return fail(error.errors, PROG)
    failures, counts, errored = _run_rules(pr)
    outcome = "error" if errored else "fail" if failures else "pass"
    attributes = {"outcome": outcome, "failures": counts if outcome == "fail" else None}
    finish(refs, attributes | _counts(pr))
    if failures:
        return fail(failures, PROG)
    print(
        f"{PROG}: OK ({len(pr.config.harness['prcheck']['rules'])} rules, "
        f"{len(pr.stats)} changed files)"
    )
    return 0
