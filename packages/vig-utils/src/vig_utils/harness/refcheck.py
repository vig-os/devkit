"""``harness refcheck``: the reference rules R1–R10 (ADR-harness §5).

A rule runs iff it is listed in ``refcheck.rules``; an unlisted rule prints
``Rn: disabled``. A listed rule this devkit does not implement yet fails, so a
rule never silently passes. Implemented so far:

- **R1**: every ``[[key]]`` in a checked Markdown file resolves to an item key or
  alias;
- **R2**: every relative link in a checked Markdown file resolves to a path,
  and its ``#anchor`` to a heading or HTML id when the target is Markdown.
  Links with a scheme (``https:``, ``mailto:``) or ``//`` are external and not
  checked; a leading ``/`` is the repository root; a ``?query`` is dropped and
  the target is percent-decoded. Anchors into non-Markdown files (``#L3``) are
  not checked;
- **R3**: every item ``source`` path, and every ``ref`` of a ``test`` verify
  entry, exists (as a file or a directory). That each source lies under a
  ``refcheck.source_roots`` root is checked when the items load;
- **R4**: every Markdown file in ``adr.dir`` but ``adr.index`` matches
  ``adr.name_pattern``; ADR numbers are unique; every ``Status`` is
  ``proposed``, ``accepted``, ``rejected`` or ``superseded by <number>`` of an
  existing ADR; and ``adr.index`` has exactly one row per ADR. A row is a line
  holding a link that resolves to the ADR's file;
- **R5**: the links of ``probe_index.file`` resolve to exactly the files that
  match ``probe_index.glob`` (the index itself aside): none unlisted, nothing
  else listed.

The checked Markdown files are those matching ``refcheck.markdown.include`` and
no ``exclude`` glob (:mod:`.globs`); :mod:`.markdown` says what counts as a
reference or a link. A code fence or HTML block that is never closed fails R1
and R2 for its file, because everything after it would otherwise go unchecked. A symlinked Markdown file is not read; its target is
checked under its own path.

**Base-ref invariant.** With ``--base <ref>``, the config (which rules run and
their inputs) is read at that ref, never from the change under test; the files
checked, the items included, are the working tree's, judged by those rules. So
a change that adds a vocabulary name and uses it fails until the config change
has landed. Without ``--base`` the config is the working tree's. The file set
is what git tracks or would track (``.gitignore`` applies), so file names with
spaces or Unicode and renamed files are seen as they are in the checkout. Any
config, item or file that cannot be read fails closed.
"""

from __future__ import annotations

import posixpath
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import unquote

from vig_utils.harness import markdown
from vig_utils.harness.check import fail
from vig_utils.harness.config import load_config, parse_adr
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.globs import match, match_any
from vig_utils.harness.source import GitRef, WorkTree
from vig_utils.harness.tracking import load_tracking

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from vig_utils.harness.config import Config
    from vig_utils.harness.source import Tree
    from vig_utils.harness.tracking import Tracking

PROG = "harness refcheck"
RULE_IDS = tuple(f"R{n}" for n in range(1, 11))
TEST_METHOD = "test"
_EXTERNAL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//")
_MARKDOWN_SUFFIXES = (".md", ".markdown")
_STATUS = re.compile(r"proposed|accepted|rejected|superseded by (\S+)")


@dataclass
class Context:
    """What every rule reads: the base config and the working tree's content."""

    config: Config
    source: WorkTree
    tree: Tree
    tracking: Tracking
    _texts: dict[str, str | None] = field(default_factory=dict)

    @property
    def refcheck(self) -> dict:
        return self.config.harness["refcheck"]

    def markdown_files(self) -> list[str]:
        """The checked Markdown files, sorted; symlinks are not read."""
        globs = self.refcheck["markdown"]
        return sorted(
            path
            for path in self.tree.paths - self.tree.links
            if match_any(path, globs["include"])
            and not match_any(path, globs["exclude"])
        )

    def text(self, path: str) -> str | None:
        """The file's text (cached), or None when it is not a file."""
        if path not in self._texts:
            self._texts[path] = self.source.read(path)
        return self._texts[path]


@dataclass(frozen=True)
class Target:
    """A resolved link: ``path`` ("" is the root) or ``error``, plus its fragment."""

    path: str | None
    fragment: str
    error: str | None = None


def resolve(origin: str, written: str) -> Target | None:
    """Resolve a link written in ``origin``; None for an external link."""
    if written.startswith("<") and written.endswith(">"):
        written = written[1:-1]
    if _EXTERNAL.match(written):
        return None
    target, _, fragment = written.partition("#")
    target, fragment = unquote(target.split("?", 1)[0]), unquote(fragment)
    if not target:
        return Target(origin, fragment)
    base = "" if target.startswith("/") else posixpath.dirname(origin)
    joined = posixpath.normpath(posixpath.join(base, target.lstrip("/")))
    if joined == ".." or joined.startswith("../"):
        return Target(None, fragment, f"link target {target} leaves the repository")
    return Target("" if joined == "." else joined, fragment)


def _resolved(origin: str, text: str) -> Iterator[tuple[markdown.Link, Target]]:
    """Every non-external link of ``text`` with its resolution."""
    for link in markdown.links(text):
        target = resolve(origin, link.target)
        if target is not None:
            yield link, target


def _link_failure(ctx: Context, target: Target) -> str | None:
    if target.error:
        return target.error
    if not ctx.tree.exists(target.path):
        return f"link target {target.path} does not exist"
    checkable = (
        target.fragment
        and target.path.lower().endswith(_MARKDOWN_SUFFIXES)
        and target.path in ctx.tree.paths
    )
    if not checkable:
        return None
    if target.path in ctx.tree.links:
        return f"anchor #{target.fragment} points into a symlink, not followed"
    if target.fragment not in markdown.anchors(ctx.text(target.path) or ""):
        return f"anchor #{target.fragment} is not in {target.path}"
    return None


def _unterminated(path: str, text: str) -> list[str]:
    """A never-closed fence or HTML block hides the rest of the file: a failure."""
    found = markdown.unterminated_block(text)
    if found is None:
        return []
    line, what = found
    return [
        f"{path}:{line}: {what} is never closed; the rest of the file is not checked"
    ]


def r1_references(ctx: Context) -> list[str]:
    """R1: every ``[[name]]`` resolves to an item key or alias."""
    failures = []
    for path in ctx.markdown_files():
        text = ctx.text(path) or ""
        failures += _unterminated(path, text)
        failures += [
            f"{path}:{line}: [[{name}]] resolves to no key or alias"
            for line, name in markdown.references(text)
            if ctx.tracking.resolve(name) is None
        ]
    return failures


def r2_links(ctx: Context) -> list[str]:
    """R2: relative links and their anchors resolve."""
    failures = []
    for path in ctx.markdown_files():
        text = ctx.text(path) or ""
        failures += _unterminated(path, text)
        for link, target in _resolved(path, text):
            failure = _link_failure(ctx, target)
            if failure:
                failures.append(f"{path}:{link.line}: {failure}")
    return failures


def r3_item_paths(ctx: Context) -> list[str]:
    """R3: item sources and ``test`` verify refs exist."""
    failures = []
    for item in ctx.tracking.items:
        where = f"{item.path}: {item.key}"
        failures += [
            f"{where}: source {path} does not exist"
            for path in item.source
            if not ctx.tree.exists(path)
        ]
        failures += [
            f"{where}: test ref {verify.ref} does not exist"
            for verify in item.verify
            if verify.method == TEST_METHOD and not ctx.tree.exists(verify.ref)
        ]
    return failures


def _index_rows(ctx: Context, index: str, adrs: list[str]) -> list[str]:
    text = ctx.text(index)
    if text is None:
        return [f"{index}: index not found"]
    rows = Counter(
        path
        for _, path in {
            (link.line, target.path)
            for link, target in _resolved(index, text)
            if target.path in adrs
        }
    )
    return [
        f"{index}: {path} has {rows[path]} index rows, not one"
        for path in adrs
        if rows[path] != 1
    ]


def r4_adrs(ctx: Context) -> list[str]:
    """R4: ADR file names, unique numbers, status values and one index row each."""
    settings = ctx.config.harness["adr"]
    pattern = re.compile(settings["name_pattern"])
    failures, adrs, first = [], [], {}
    in_dir = sorted(
        path
        for path in ctx.tree.paths - ctx.tree.links
        if posixpath.dirname(path) == settings["dir"]
        and path.lower().endswith(_MARKDOWN_SUFFIXES)
        and path != settings["index"]
    )
    parsed = []
    for path in in_dir:
        found = pattern.fullmatch(posixpath.basename(path))
        if found is None:
            failures.append(f"{path}: file name does not match adr.name_pattern")
            continue
        adrs.append(path)
        parsed.append(parse_adr(path, ctx.text(path) or "", found[1]))
        if found[1] in first:
            failures.append(
                f"{path}: number {found[1]} is also used by {first[found[1]]}"
            )
        first.setdefault(found[1], path)
    for adr in parsed:
        status = _STATUS.fullmatch(adr.status)
        if status is None:
            failures.append(
                f"{adr.path}: status {adr.status!r} is not proposed, accepted, "
                "rejected or superseded by <number>"
            )
        elif status[1] is not None and status[1] not in first:
            failures.append(
                f"{adr.path}: superseded by {status[1]}, which is not an ADR"
            )
    return failures + _index_rows(ctx, settings["index"], adrs)


def r5_probe_index(ctx: Context) -> list[str]:
    """R5: the probe index lists every probe file and nothing else."""
    probe_index = ctx.refcheck["probe_index"]
    index, glob = probe_index["file"], probe_index["glob"]
    text = ctx.text(index)
    if text is None:
        return [f"{index}: index not found"]
    listed = set()
    for link, target in _resolved(index, text):
        if not (target.path == index and target.fragment):
            listed.add(target.path or link.target)
    probes = {path for path in ctx.tree.paths if match(path, glob) and path != index}
    return [
        f"{index}: {path} matches {glob} but is not listed"
        for path in sorted(probes - listed)
    ] + [
        f"{index}: lists {path}, which is not a {glob} file"
        for path in sorted(listed - probes)
    ]


RULES: dict[str, Callable[[Context], list[str]]] = {
    "R1": r1_references,
    "R2": r2_links,
    "R3": r3_item_paths,
    "R4": r4_adrs,
    "R5": r5_probe_index,
}


def load_context(root: Path, base: str | None) -> Context:
    """Config from ``base`` (else the working tree); content from the working tree."""
    head = WorkTree(root)
    config = load_config(GitRef(root, base) if base else head)
    for warning in config.warnings:
        print(f"{PROG}: warning: {warning}", file=sys.stderr)
    return Context(config, head, head.tree(), load_tracking(head, config))


def _run_rule(rule: str, ctx: Context) -> list[str]:
    check = RULES.get(rule)
    if check is None:
        return ["listed but not implemented yet"]
    try:
        return check(ctx)
    except ConfigError as error:
        return error.errors


def run_refcheck(root: Path, base: str | None) -> int:
    """Run every listed rule; exit 0 when all pass, 1 on any failure or bad input."""
    try:
        ctx = load_context(root, base)
    except ConfigError as error:
        return fail(error.errors, PROG)
    listed, failures = ctx.refcheck["rules"], []
    for rule in RULE_IDS:
        found = _run_rule(rule, ctx) if rule in listed else []
        state = "disabled" if rule not in listed else "failed" if found else "ok"
        print(f"{rule}: {state}")
        failures += [f"{rule}: {message}" for message in found]
    if failures:
        return fail(failures, PROG)
    print(
        f"{PROG}: OK ({len(listed)} rules, {len(ctx.markdown_files())} Markdown files)"
    )
    return 0
