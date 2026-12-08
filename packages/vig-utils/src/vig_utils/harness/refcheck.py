"""``harness refcheck``: the reference rules R1–R10 (ADR-harness §5).

A rule runs iff it is listed in ``refcheck.rules``; an unlisted rule prints
``Rn: disabled``. A listed rule this devkit does not implement yet (R7, the
context guards of #2124) fails, so a rule never silently passes.
Implemented so far:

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
  else listed;
- **R6** (needs ``--base``): every item key and alias on the base still
  resolves in the working tree, as a key or an alias. Renaming a key means
  keeping the old one in ``aliases``;
- **R8**: in every checked Markdown file, an inline code span whose whole
  content is ``<refcheck.settings.ref_prefix><key>`` names a key of the TOML
  file ``refcheck.settings.file``: ``key`` is a dot-separated path of bare
  TOML keys (``A-Za-z0-9_-``) through nested tables, and may name a table.
  Quoted keys are unsupported and fail. A shown default is the text
  `` (default `VALUE`)`` right after the span in the same paragraph; ``VALUE``
  is parsed as a TOML value and must equal the file's value, type included
  (``1`` is neither ``true`` nor ``1.0``). A ``VALUE`` that does not parse, or
  text starting `` (default`` that is not written that way, fails. The body of
  an ADR whose status is ``accepted`` in the config (on the base, with
  ``--base``) is frozen and skipped; its header lines are checked. Any text
  starting `` (default`` right after a reference (a line break reads as one
  space) must be that exact form, so prose such as ``(default behaviour)``
  fails rather than going unchecked. The settings file is read from the working
  tree, not the base, like every file refcheck checks. A missing or
  invalid settings file fails closed;
- **R9**: every ADR (a file in ``adr.dir`` matching ``adr.name_pattern``) has a
  ``- Scope:`` header line holding ``—`` or backticked globs, and an
  ``- Areas:`` line holding ``—`` or area names. Whether the areas are in the
  vocabulary is ``harness check``'s;
- **R10** (needs ``--base``): an ADR whose status is ``accepted`` on the base is
  frozen. Against the base it may change only in its title and its
  ``Status``, ``Scope`` and ``Areas`` header lines (any other, or a repeated,
  header bullet is frozen like the body), by one supersession note directly
  under the title (``> Superseded by <adr.ref_prefix><number>``, optionally
  followed by a link, with ``Status: superseded by <number>``), and by
  sections appended under ``adr.amendment_heading``: every appended heading at
  that heading's level or above is the amendment heading exactly, or it
  followed by ``:``, whitespace or the end of the line. Its status may only
  stay ``accepted`` or become ``superseded by <number>``, because an ADR
  un-accepted in one PR could be rewritten in the next; ``superseded by N``
  needs the note naming N added in the same change, and ADR N in the working
  tree. Deleting or renaming it fails. Every other changed
  body line fails, reported with its line in the working tree (trailing blank
  lines are ignored). The changed files come from ``git diff --name-status -z
  -M`` against the base, so renames are reported as renames.

**Telemetry.** Every run appends one ``harness.refcheck`` event (ADR-harness
§3) with :func:`vig_utils.harness.emit.emit`: ``outcome`` (``error`` when the
config or a listed rule's inputs cannot be read, else ``fail`` or ``pass``),
``failures`` (rule id to count, on ``fail`` only), ``rules_enabled``,
``files_checked`` and ``duration_ms``. When the config cannot be read,
``rules_enabled`` is empty. It is stamped with
:meth:`~vig_utils.harness.emit.Stamp.from_config` from the source the config
came from, so with ``--base`` a change never stamps its own harness version. A
record that cannot be stamped or written is a warning and never changes the
exit code.

The checked Markdown files are those matching ``refcheck.markdown.include`` and
no ``exclude`` glob (:mod:`.globs`), less the files devkit manages: the paths
listed in ``.vig-os.managed``, which the scaffold rewrites on every run (one
path per line, ``#`` lines are comments; ADR-harness §5). The files a consumer
does not own are checked in devkit, where they are source. Without that list, as
in devkit's own repo or a consumer not yet re-scaffolded, every Markdown file is
checked and the run says so once. Like the config, the list is read at
``--base`` when one is given (else from the working tree), so a change never
exempts its own files: a path it adds to the list is still checked. A symlinked
or unreadable list fails closed. :mod:`.markdown` says what counts as a
reference or a link. A code fence or HTML block that is never closed fails R1
and R2 for its file, because everything after it would otherwise go unchecked. A
symlinked Markdown file is not read; its target is checked under its own path.

**Base-ref invariant.** With ``--base <ref>``, the config (which rules run and
their inputs) is read at that ref, never from the change under test; the files
checked, the items included, are the working tree's, judged by those rules. So a
change that adds a vocabulary name and uses it fails until the config change has
landed. Without ``--base`` the config is the working tree's, and R6 and R10,
which compare with the base, fail. A diff git cannot produce fails R10 closed.
The file set is what git tracks or would track (``.gitignore`` applies), so file
names with spaces or Unicode and renamed files are seen as they are in the
checkout. Any config, item or file that cannot be read fails closed.
"""

from __future__ import annotations

import posixpath
import re
import sys
import time
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import TYPE_CHECKING
from urllib.parse import unquote

from vig_utils.harness import markdown
from vig_utils.harness.check import fail
from vig_utils.harness.config import (
    HEADER_KEYS,
    load_config,
    parse_adr,
    split_adr,
)
from vig_utils.harness.emit import record
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.globs import match, match_any
from vig_utils.harness.source import GitRef, WorkTree
from vig_utils.harness.tracking import load_tracking

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from vig_utils.harness.config import AdrText, Config, Source
    from vig_utils.harness.source import Tree
    from vig_utils.harness.tracking import Tracking

PROG = "harness refcheck"
RULE_IDS = tuple(f"R{n}" for n in range(1, 11))
TEST_METHOD = "test"
_EXTERNAL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//")
_MARKDOWN_SUFFIXES = (".md", ".markdown")
_STATUS = re.compile(r"proposed|accepted|rejected|superseded by (\S+)")
_SUPERSEDED = re.compile(r"superseded by (\S+)")
_ACCEPTED = "accepted"
_NEEDS_BASE = "compares against the base; run harness refcheck with --base <ref>"
_SCOPE = re.compile(r"—|`[^`]+`(?:[,\s]+`[^`]+`)*")
_AREAS = re.compile(r"—|`?[^\s,`]+`?(?:[,\s]+`?[^\s,`]+`?)*")
_ATX = re.compile(r"(#{1,6})\s")
_BARE_PATH = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*")
_DEFAULT = re.compile(r" \(default\b")
_MISSING = object()
EVENT = "harness.refcheck"
MANAGED_LIST = ".vig-os.managed"
_NO_MANAGED_LIST = (
    f"note: no {MANAGED_LIST}, so every Markdown file is checked,"
    " devkit-managed ones included"
)
# After the ADR reference, a note may carry one link, bare or in parentheses.
_NOTE_LINK = r"(?:\s+\(?\[[^\]]*\]\([^)\s]+\)\)?)?"


@dataclass
class Context:
    """What every rule reads: the base config and the working tree's content."""

    config: Config
    source: WorkTree
    tree: Tree
    tracking: Tracking
    base: GitRef | None = None
    managed: frozenset[str] | None = None
    _texts: dict[str, str | None] = field(default_factory=dict)

    @property
    def refcheck(self) -> dict:
        return self.config.harness["refcheck"]

    def markdown_files(self) -> list[str]:
        """The checked Markdown files, sorted; symlinks and managed files are not read."""
        globs = self.refcheck["markdown"]
        return sorted(
            path
            for path in self.tree.paths - self.tree.links - (self.managed or set())
            if match_any(path, globs["include"])
            and not match_any(path, globs["exclude"])
        )

    def base_source(self) -> GitRef:
        """The ``--base`` commit; a rule that compares with it fails without one."""
        if self.base is None:
            raise ConfigError([_NEEDS_BASE])
        return self.base

    def adr_files(self) -> list[str]:
        """The Markdown files directly in ``adr.dir`` but ``adr.index``, sorted."""
        settings = self.config.harness["adr"]
        return sorted(
            path
            for path in self.tree.paths - self.tree.links
            if posixpath.dirname(path) == settings["dir"]
            and path.lower().endswith(_MARKDOWN_SUFFIXES)
            and path != settings["index"]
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
    parsed = []
    for path in ctx.adr_files():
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


def r6_keys(ctx: Context) -> list[str]:
    """R6: every key and alias of the base's items still resolves."""
    base = load_tracking(ctx.base_source(), ctx.config)
    return [
        f"{item.path}: {kind} {name} on the base no longer resolves"
        for item in base.items
        for kind, names in (("key", (item.key,)), ("alias", item.aliases))
        for name in names
        if ctx.tracking.resolve(name) is None
    ]


def r9_scope_and_areas(ctx: Context) -> list[str]:
    """R9: every ADR has a ``Scope`` of backticked globs and an ``Areas`` line."""
    pattern = re.compile(ctx.config.harness["adr"]["name_pattern"])
    forms = (("Scope", _SCOPE, "backticked globs"), ("Areas", _AREAS, "area names"))
    failures = []
    for path in ctx.adr_files():
        if pattern.fullmatch(posixpath.basename(path)) is None:
            continue
        header = split_adr(ctx.text(path) or "").header
        for key, form, what in forms:
            value = header.get(key, (0, None))[1]
            if value is None:
                failures.append(f"{path}: header has no {key} line")
            elif not value:
                failures.append(f"{path}: {key} is empty; write — for none")
            elif not form.fullmatch(value):
                failures.append(f"{path}: {key} must be — or {what}, not {value!r}")
    return failures


def _status_change(
    path: str, prefix: str, numbers: set[str], old: AdrText, new: AdrText
) -> list[str]:
    """An accepted ADR stays accepted or becomes superseded; else the freeze lapses.

    ``superseded by N`` needs a supersession note added in the same change (its
    number is :func:`_note_change`'s check) and ADR N among ``numbers``, the
    ADRs at the head.
    """
    line, status = new.header.get("Status", (0, ""))
    if status == _ACCEPTED:
        return []
    superseded = _SUPERSEDED.fullmatch(status)
    if superseded and (old.note is not None or new.note is None):
        return [
            f"{path}:{line + 1}: Status: {status} needs a '> Superseded by "
            f"{prefix}{superseded[1]}' note added under the title"
        ]
    if superseded and superseded[1] not in numbers:
        return [f"{path}:{line + 1}: {status}, which is not an ADR at the head"]
    if superseded:
        return []
    return [
        f"{path}:{line + 1}: an accepted ADR's status may only become superseded "
        f"by <number>, not {status!r}"
    ]


def _note_change(path: str, prefix: str, old: AdrText, new: AdrText) -> list[str]:
    """A supersession note may be added once, with the matching status."""
    old_note = None if old.note is None else old.lines[old.note].rstrip()
    new_note = None if new.note is None else new.lines[new.note].rstrip()
    if new_note == old_note:
        return []
    if old_note is not None:
        return [f"{path}:2: the supersession note of a frozen ADR may not change"]
    found = re.fullmatch(
        rf"> Superseded by {re.escape(prefix)}(\S+?){_NOTE_LINK}", new_note
    )
    if found is None:
        return [
            f"{path}:2: a supersession note reads '> Superseded by {prefix}<number>', "
            "optionally followed by a link"
        ]
    if new.header.get("Status", (0, ""))[1] != f"superseded by {found[1]}":
        return [f"{path}:2: a supersession note needs Status: superseded by {found[1]}"]
    return []


def _is_amendment(line: str, heading: str) -> bool:
    """``line`` is the heading, alone or followed by ``:`` or whitespace."""
    return re.fullmatch(rf"{re.escape(heading)}(?:[:\s].*)?", line) is not None


def _header_change(path: str, old: AdrText, new: AdrText) -> list[str]:
    """Header bullets other than the first of each known key are frozen too.

    An unknown key may only stay as it was on the base; a known key given a
    second time always fails, even when the base repeated it too. Anything else
    is a body change.
    """
    kept = Counter(
        old.lines[at].rstrip() for at, key in old.bullets if key not in HEADER_KEYS
    )
    failures, seen = [], set()
    for at, key in new.bullets:
        text = new.lines[at].rstrip()
        if key in HEADER_KEYS and key not in seen:
            seen.add(key)
        elif key not in HEADER_KEYS and kept[text] > 0:
            kept[text] -= 1
        else:
            failures.append(f"{path}:{at + 1}: changed in a frozen accepted ADR")
    return failures + [
        f"{path}: header line {text!r} removed from a frozen accepted ADR"
        for text in kept.elements()
    ]


def _appended(path: str, heading: str, tail: list[str], offset: int) -> list[str]:
    """Text appended to a frozen body: sections under ``adr.amendment_heading`` only.

    ``offset`` is the 0-based line of ``tail[0]`` in the file. Every heading at
    the amendment heading's level or above must start with it, so a second
    section cannot ride in behind a first amendment.
    """
    level = len(found[1]) if (found := _ATX.match(heading)) else 6
    first = next(n for n, line in enumerate(tail) if line.strip())
    found_headings = markdown.headings("\n".join(tail))
    if not _is_amendment(tail[first], heading) or (first + 1, level) not in {
        (line, min(depth, level)) for line, depth in found_headings
    }:
        return [
            f"{path}:{offset + first + 1}: appended text must start with a "
            f"{heading!r} heading"
        ]
    return [
        f"{path}:{offset + line}: section appended to a frozen ADR is not under a "
        f"{heading!r} heading"
        for line, depth in found_headings
        if depth <= level and not _is_amendment(tail[line - 1], heading)
    ]


def _trimmed(lines: tuple[str, ...]) -> list[str]:
    """``lines`` without trailing blank lines, which change no content."""
    kept = list(lines)
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def _body_change(path: str, heading: str, old: AdrText, new: AdrText) -> list[str]:
    """Every body line that differs from the base, except an appended amendment."""
    before, after = _trimmed(old.lines[old.body :]), _trimmed(new.lines[new.body :])
    failures = []
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "insert" and i1 == len(before):
            failures += _appended(path, heading, after[j1:j2], new.body + j1)
        elif tag == "delete":
            count = f"{i2 - i1} line{'s' if i2 - i1 > 1 else ''}"
            failures.append(
                f"{path}:{new.body + j1 + 1}: {count} of the frozen body removed here"
            )
        else:
            failures += [
                f"{path}:{new.body + j + 1}: changed in a frozen accepted ADR"
                for j in range(j1, j2)
            ]
    return failures


def _adr_numbers(ctx: Context) -> set[str]:
    """The numbers of the ADR files in the working tree."""
    pattern = re.compile(ctx.config.harness["adr"]["name_pattern"])
    found = (pattern.fullmatch(posixpath.basename(p)) for p in ctx.adr_files())
    return {match[1] for match in found if match}


def _self_supersession(ctx: Context, path: str, new: AdrText) -> list[str]:
    """``superseded by <its own number>`` would unfreeze the ADR by naming itself."""
    pattern = re.compile(ctx.config.harness["adr"]["name_pattern"])
    own = pattern.fullmatch(posixpath.basename(path))
    line, status = new.header.get("Status", (0, ""))
    superseded = _SUPERSEDED.fullmatch(status)
    if own and superseded and superseded[1] == own[1]:
        return [f"{path}:{line + 1}: an ADR cannot be superseded by itself ({own[1]})"]
    return []


def _frozen_edits(ctx: Context, path: str, old_text: str, new_text: str) -> list[str]:
    settings = ctx.config.harness["adr"]
    prefix = settings["ref_prefix"]
    old, new = split_adr(old_text), split_adr(new_text)
    return (
        (
            _self_supersession(ctx, path, new)
            or _status_change(path, prefix, _adr_numbers(ctx), old, new)
        )
        + _note_change(path, prefix, old, new)
        + _header_change(path, old, new)
        + _body_change(path, settings["amendment_heading"], old, new)
    )


def r10_frozen(ctx: Context) -> list[str]:
    """R10: ADRs accepted on the base change only as ADR-harness §5 allows."""
    base = ctx.base_source()
    frozen = {adr.path for adr in ctx.config.adrs if adr.status == _ACCEPTED}
    failures = []
    for change in base.changes():
        if change.path not in frozen:
            continue
        if change.status == "D":
            failures.append(f"{change.path}: a frozen accepted ADR was deleted")
        elif change.status == "R":
            failures.append(
                f"{change.path}: a frozen accepted ADR was renamed to {change.new}"
            )
        else:
            old_text = base.read(change.path) or ""
            new_text = ctx.text(change.path) or ""
            failures += _frozen_edits(ctx, change.path, old_text, new_text)
    return failures


def _settings(ctx: Context) -> tuple[str, dict]:
    """The settings file's path and parsed TOML; missing or invalid fails closed."""
    path = ctx.refcheck["settings"]["file"]
    text = ctx.text(path)
    if text is None:
        raise ConfigError([f"{path}: not found"])
    try:
        return path, tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError([f"{path}: invalid TOML: {error}"]) from error


def _lookup(data: dict, key: str) -> object:
    """The value at a dotted key path through nested tables, else ``_MISSING``."""
    node: object = data
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return _MISSING
        node = node[part]
    return node


def _same(a: object, b: object) -> bool:
    """TOML equality: the type counts too, so ``1`` is not ``true`` or ``1.0``."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(map(_same, a, b, strict=True))
    return a == b


def _shown_default(span: markdown.CodeSpan) -> tuple[str | None, bool]:
    """The ``VALUE`` of `` (default `VALUE`)`` right after ``span``, and whether
    the text there starts like a default but is not written that way."""
    after = span.after
    if not after or after[0][0] != "text" or not _DEFAULT.match(after[0][1]):
        return None, False
    kinds = [kind for kind, _ in after]
    if (
        kinds == ["text", "code_inline", "text"]
        and after[0][1] == " (default "
        and after[2][1].startswith(")")
    ):
        return after[1][1], False
    return None, True


def _settings_failure(span: markdown.CodeSpan, prefix: str, file: str, data: dict):
    """What is wrong with one ``<prefix><key>`` span, or None."""
    ref, key = span.content, span.content[len(prefix) :]
    if '"' in key or "'" in key:
        return f"{ref}: quoted keys are unsupported"
    if not _BARE_PATH.fullmatch(key):
        return f"{ref} is not a dotted path of bare TOML keys"
    value = _lookup(data, key)
    if value is _MISSING:
        return f"{ref} resolves to no key of {file}"
    shown, malformed = _shown_default(span)
    if malformed:
        return f"{ref}: write a shown default as (default `VALUE`)"
    if shown is None:
        return None
    try:
        parsed = tomllib.loads(f"v = {shown}")["v"]
    except tomllib.TOMLDecodeError:
        return f"{ref} default `{shown}` is not a TOML value"
    if not _same(parsed, value):
        return f"{ref} shows default {shown}, but {file} has {value!r}"
    return None


def r8_settings(ctx: Context) -> list[str]:
    """R8: settings references resolve and their shown defaults are current.

    The body of an ADR accepted in the config (on the base, with ``--base``) is
    frozen and skipped; its header lines are still checked.
    """
    file, data = _settings(ctx)
    prefix = ctx.refcheck["settings"]["ref_prefix"]
    frozen = {adr.path for adr in ctx.config.adrs if adr.status == _ACCEPTED}
    failures = []
    for path in ctx.markdown_files():
        text = ctx.text(path) or ""
        if path in frozen:
            adr = split_adr(text)
            text = "\n".join(adr.lines[: adr.body]) + "\n"
        failures += _unterminated(path, text)
        for span in markdown.code_spans(text):
            if span.content.startswith(prefix):
                failure = _settings_failure(span, prefix, file, data)
                if failure:
                    failures.append(f"{path}:{span.line}: {failure}")
    return failures


RULES: dict[str, Callable[[Context], list[str]]] = {
    "R1": r1_references,
    "R2": r2_links,
    "R3": r3_item_paths,
    "R4": r4_adrs,
    "R5": r5_probe_index,
    "R6": r6_keys,
    "R8": r8_settings,
    "R9": r9_scope_and_areas,
    "R10": r10_frozen,
}


def load_context(root: Path, ref: GitRef | None) -> Context:
    """Config from ``ref`` (else the working tree); content from the working tree."""
    head = WorkTree(root)
    config = load_config(ref or head)
    for warning in config.warnings:
        _warn(warning)
    tracking = load_tracking(head, config)
    managed = managed_paths(ref or head)
    return Context(config, head, head.tree(), tracking, ref, managed)


def managed_paths(source: Source) -> frozenset[str] | None:
    """The paths in :data:`MANAGED_LIST` at ``source``, or None without a list."""
    text = source.read(MANAGED_LIST)
    if text is None:
        return None
    lines = re.split(r"\r\n?|\n", text)
    return frozenset(line for line in lines if line and not line.startswith("#"))


def _warn(message: str) -> None:
    print(f"{PROG}: warning: {message}", file=sys.stderr)


def _run_rule(rule: str, ctx: Context) -> tuple[list[str], bool]:
    """The rule's failures, and whether it could not read its inputs."""
    check = RULES.get(rule)
    if check is None:
        return ["listed but not implemented yet"], False
    try:
        return check(ctx), False
    except ConfigError as error:
        return error.errors, True


def _record(root: Path, source: Source | None, attributes: dict) -> None:
    """Emit the ``harness.refcheck`` event from the config's source (:func:`.emit.record`)."""
    if source is None:
        _warn(f"{EVENT} not recorded: the base cannot be read")
        return
    record(root, EVENT, source, attributes, warn=_warn)


def run_refcheck(root: Path, base: str | None) -> int:
    """Run every listed rule; exit 0 when all pass, 1 on any failure or bad input.

    Every run records one ``harness.refcheck`` event (ADR-harness §3):
    ``outcome`` is ``error`` when the config or a rule's inputs cannot be read,
    else ``fail`` or ``pass``.
    """
    started, ref = time.monotonic(), None

    def elapsed() -> int:
        return int((time.monotonic() - started) * 1000)

    try:
        ref = GitRef(root, base) if base else None
        ctx = load_context(root, ref)
    except ConfigError as error:
        source = ref if base else WorkTree(root)
        attributes = {"outcome": "error", "rules_enabled": [], "duration_ms": elapsed()}
        _record(root, source, attributes)
        return fail(error.errors, PROG)
    listed, failures, counts, errored = ctx.refcheck["rules"], [], {}, False
    for rule in RULE_IDS:
        found, broken = _run_rule(rule, ctx) if rule in listed else ([], False)
        errored |= broken
        state = "disabled" if rule not in listed else "failed" if found else "ok"
        print(f"{rule}: {state}")
        failures += [f"{rule}: {message}" for message in found]
        if found:
            counts[rule] = len(found)
    if ctx.managed is None:
        print(f"{PROG}: {_NO_MANAGED_LIST}")
    outcome = "error" if errored else "fail" if failures else "pass"
    attributes = {
        "outcome": outcome,
        "failures": counts if outcome == "fail" else None,
        "rules_enabled": [rule for rule in RULE_IDS if rule in listed],
        "files_checked": len(ctx.markdown_files()),
        "duration_ms": elapsed(),
    }
    _record(root, ref or ctx.source, attributes)
    if failures:
        return fail(failures, PROG)
    print(
        f"{PROG}: OK ({len(listed)} rules, {len(ctx.markdown_files())} Markdown files)"
    )
    return 0
