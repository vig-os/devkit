"""``harness prcheck``: the PR rules of ADR-harness §5.

A rule runs iff it is listed in ``prcheck.rules``; an unlisted rule prints
``<rule>: disabled``. ``scope`` is implemented; ``edge_items``, ``size_cap`` and
``open_pr_cap`` land in the next slice of #2121 part 2 and ``context_marker``
(§7) with #2124. Until then each fails when listed with ``listed but not
implemented yet``, so a rule never silently passes.

**Inputs.** ``--base <ref>`` is the PR's base branch, ``--head <ref>`` (default
``HEAD``) its head commit, ``--body-file`` the PR body (``-`` reads stdin) and
``--pr`` its number. The config, ``ownership.yaml``, the ADRs and the tracking
items are read at the base, never from the change itself; the changed files
are the diff from the merge base of base and head to the head (renames
detected, NUL-separated, so spaces, Unicode and renames survive); the head's
items and repro files are read at the head commit, so uncommitted files never
count. A ref, diff, body or item file that cannot be read fails closed.

**scope** (the body is parsed by :mod:`.prbody`):

- every ``Implements:`` key must be an open item on the base; items the PR
  mints and closed items confer no scope. A key and its alias count once;
- a changed path (both paths of a rename) must match ``always_allowed``,
  ``shared``, a glob an implemented item's area owns, a glob an escape
  unlocks, or be a repro test of an edge item the PR files. An area owns the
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

**Telemetry.** Every run whose base and head resolve appends one
``harness.prcheck`` event (ADR-harness §3), stamped from the base: ``outcome``
(``error`` when an input cannot be read), ``failures`` (rule id to count, on
``fail``), ``changed_files``, ``implements`` (implemented items),
``cross_scope`` (escape lines), ``new_edge_items`` (edge items at the head that
are not edge items on the base) and ``duration_ms``. Body text is never
recorded. A record that cannot be written is a
warning and never changes the exit code.
"""

from __future__ import annotations

import re
import sys
import time
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from vig_utils.harness.check import fail
from vig_utils.harness.config import load_config
from vig_utils.harness.emit import Stamp, emit
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.globs import match_any
from vig_utils.harness.prbody import parse_body
from vig_utils.harness.source import GitRef
from vig_utils.harness.tracking import Tracking, load_tracking

if TYPE_CHECKING:
    from collections.abc import Callable

    from vig_utils.harness.config import Adr, Config
    from vig_utils.harness.prbody import Body
    from vig_utils.harness.source import Stat
    from vig_utils.harness.tracking import Item

PROG = "harness prcheck"
EVENT = "harness.prcheck"
UNIMPLEMENTED = "listed but not implemented yet"
RULE_IDS = ("scope", "edge_items", "size_cap", "open_pr_cap", "context_marker")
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
        """The repro tests of the edge items this PR files."""
        globs = self.config.harness["prcheck"]["repro_globs"]
        new = set(self.new_edge)
        return {
            i.repro
            for i in self.new.items
            if i.key in new and i.repro and match_any(i.repro, globs)
        }

    def planning_allowed(self, path: str) -> bool:
        return match_any(path, self.config.ownership.always_allowed) or (
            path in self.filed_repros
        )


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


RULES: dict[str, Callable[[Pr], list[str]]] = {"scope": scope}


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
    for warning in config.warnings:
        _warn(warning)
    fork = base.merge_base(head)
    stats = fork.numstat(head)
    old, new = load_tracking(base, config), load_tracking(head, config)
    parsed = parse_body(body, config.harness["adr"]["ref_prefix"])
    return Pr(config, base, fork, head, stats, old, new, parsed, number)


def _warn(message: str) -> None:
    print(f"{PROG}: warning: {message}", file=sys.stderr)


def _record(root: Path, base: GitRef, config: Config | None, attributes: dict) -> None:
    """Emit the ``harness.prcheck`` event, stamped from the base; never a verdict."""
    try:
        stamp = Stamp.from_config(base)
        lanes = config.harness["events"]["lanes"] if config else []
    except ConfigError as error:
        _warn(f"{EVENT} not recorded: {'; '.join(error.errors)}")
        return
    emit(root, EVENT, attributes, stamp, lanes, warn=_warn)


def _counts(pr: Pr) -> dict:
    """The event's counts."""
    return {
        "changed_files": len(pr.stats),
        "implements": len(pr.implemented[0]),
        "cross_scope": len(pr.body.escapes),
        "new_edge_items": len(pr.new_edge),
    }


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
                found = RULES[rule](pr) if rule in RULES else [UNIMPLEMENTED]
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

    def finish(refs: tuple[GitRef, GitRef], config: Config | None, attrs: dict) -> None:
        attrs |= {"pr": number, "head_sha": refs[1].sha}
        attrs["duration_ms"] = int((time.monotonic() - started) * 1000)
        _record(root, refs[0], config, attrs)

    try:
        refs = (GitRef(root, base), GitRef(root, head))
    except ConfigError as error:
        _warn(f"{EVENT} not recorded: the base or head cannot be resolved")
        return fail(error.errors, PROG)
    try:
        pr = load_pr(root, refs, _read_body(body_file), number)
    except ConfigError as error:
        finish(refs, None, {"outcome": "error"})
        return fail(error.errors, PROG)
    failures, counts, errored = _run_rules(pr)
    outcome = "error" if errored else "fail" if failures else "pass"
    attributes = {"outcome": outcome, "failures": counts if outcome == "fail" else None}
    finish(refs, pr.config, attributes | _counts(pr))
    if failures:
        return fail(failures, PROG)
    print(
        f"{PROG}: OK ({len(pr.config.harness['prcheck']['rules'])} rules, "
        f"{len(pr.stats)} changed files)"
    )
    return 0
