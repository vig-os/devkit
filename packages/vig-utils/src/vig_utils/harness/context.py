"""The context layout of ADR-harness §7: what is auto-loaded, and refcheck R7.

**Context directories** are the root, every directory a live (proposed or
accepted) ADR's ``Scope`` glob or an ``ownership.yaml`` ``area_paths`` glob
roots at, and ``context.extra_dirs``. A glob roots at its directory prefix
before the first segment holding ``*`` (``src/core/**`` and ``src/core/*.py``
root at ``src/core``); a glob without ``*`` names one file and roots at its
directory. The **auto-loaded** files are the ``AGENTS.md`` and ``CLAUDE.md``
of every context directory that has them. The root pair is the root's;
**nested files** are all the others.

**R7** checks, with the context directories and ``context.*`` read from the
config (at ``--base`` when given) and the files from the working tree:

1. every context directory has an ``AGENTS.md`` and a ``CLAUDE.md``. A missing
   ``AGENTS.md`` fails with the ``harness context template <dir>`` command that
   prints one; no tool writes it. **The import rule:** the first non-blank line
   of every auto-loaded ``CLAUDE.md`` is ``@AGENTS.md`` (surrounding whitespace
   aside). Other content may follow; a ``CLAUDE.md`` without the import fails
   with the migration step. A symlinked context file fails and is not read;
2. **budgets:** the lines a directory loads, its ``AGENTS.md``, its
   ``CLAUDE.md`` (the import line aside) and every file they import, each
   once, stay within ``context.root_max_lines`` at the root and
   ``context.nested_max_lines`` elsewhere;
3. **generated blocks** are line pairs ``<!-- harness:<name>:begin -->`` and
   ``<!-- harness:<name>:end -->`` (``<name>`` is ``[a-z][a-z0-9-]*``), the
   family :mod:`.views` uses. Markers are matched on raw, stripped lines,
   code fences included, so a fence cannot hide one. Any marker in the root
   pair fails; in a nested file, an unpaired, misordered or nested marker
   fails;
4. **volatile files:** no auto-loaded file imports (``@path``,
   :func:`.markdown.imports`) or embeds (image syntax ``![..](target)``,
   resolved like a link) a path matching a ``context.volatile`` glob, compared
   case-insensitively (fail closed: a case-insensitive file system loads
   ``docs/now.md`` as ``docs/NOW.md``). Imports
   resolve against the importing file's directory; ``@~/…``, absolute paths and
   paths that leave the repository are outside it and ignored. Imports are
   followed through every imported file in the repository, each once, since
   an imported file is loaded too; a plain link is never followed and is
   allowed. An import or embed of a symlink, or through a symlinked
   directory, fails and is not followed, so NOW cannot be loaded under another
   name;
5. **bytes:** when ``context.path_max_bytes`` is set, for each context
   directory, the bytes loaded by it and by every context directory that is
   its ancestor (the root included), their imports counted and every file
   once, stay within it.

Known limit: a context directory is read from glob text, so a glob with
``*`` in its first segment (``*.md``, ``**/x``) roots at the root, which is a
context directory anyway.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from vig_utils.harness import markdown
from vig_utils.harness.globs import match_any

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterator

    from vig_utils.harness.config import Adr, Config
    from vig_utils.harness.source import Tree

ROOT = ""
AGENTS, CLAUDE = "AGENTS.md", "CLAUDE.md"
SHIM = f"@{AGENTS}"
MARKER = re.compile(r"<!-- harness:([a-z][a-z0-9-]*):(begin|end) -->")
GOVERNING = "governing-adrs"
_FIRST = f"first line is {SHIM}"
_ITSELF = {"imports": "import the file itself", "embeds": "embed the file itself"}
_MIGRATION = (
    f"the first non-blank line must be {SHIM}; move the content into {AGENTS} "
    "and leave the shim, or add the import line"
)


def directory(path: str) -> str:
    """A repository-relative directory, normalised; ``""`` is the root."""
    normal = posixpath.normpath(path.strip("/") or ".")
    return ROOT if normal == "." else normal


def shown(folder: str) -> str:
    """How a directory is written in messages and commands: the root is ``.``."""
    return folder or "."


def glob_root(glob: str) -> str:
    """The directory a glob roots at: its prefix before the first ``*`` segment."""
    parts = glob.split("/")
    for at, part in enumerate(parts):
        if "*" in part:
            return "/".join(parts[:at])
    return posixpath.dirname(glob)


def context_dirs(config: Config) -> list[str]:
    """The root, the roots of live ADR scopes and area paths, and extra_dirs."""
    globs = [glob for adr in config.adrs if adr.live for glob in adr.scope]
    globs += [glob for paths in config.ownership.area_paths.values() for glob in paths]
    extra = config.harness["context"]["extra_dirs"]
    return sorted({ROOT, *map(glob_root, globs), *map(directory, extra)})


def pair(folder: str) -> tuple[str, str]:
    """The ``AGENTS.md`` and ``CLAUDE.md`` paths of a context directory."""
    return tuple(posixpath.join(folder, name) for name in (AGENTS, CLAUDE))


def auto_loaded(config: Config, paths: Collection[str]) -> list[str]:
    """The auto-loaded files among ``paths``, in context-directory order."""
    return [p for d in context_dirs(config) for p in pair(d) if p in paths]


def measured(
    config: Config, tree: Tree, read: Callable[[str], str | None]
) -> list[str]:
    """The measured set of ``tree``: the auto-loaded files, every file their
    ``@`` imports reach (:meth:`Layout.follow`, so a symlink, a path through a
    symlinked directory or one outside the repository is not followed), and
    every ``context.prefix_files`` path, present or not (a deleted one changed
    too). A symlinked auto-loaded file stays in the set, so reading it fails
    closed."""
    found = auto_loaded(config, tree.paths)
    layout = Layout(config, tree, read)
    found += [path for path in layout.follow(layout.files)[0] if path not in found]
    extra = config.harness["context"]["prefix_files"]
    return [*found, *(path for path in extra if path not in found)]


def governing(config: Config, folder: str) -> list[Adr]:
    """The live ADRs with a ``Scope`` glob rooting at ``folder``, by number."""
    return sorted(
        (
            adr
            for adr in config.adrs
            if adr.live and any(glob_root(glob) == folder for glob in adr.scope)
        ),
        key=lambda adr: adr.number,
    )


@dataclass
class Layout:
    """What R7 reads: the base config, the working tree and its file reader."""

    config: Config
    tree: Tree
    read: Callable[[str], str | None]

    def __post_init__(self) -> None:
        self.dirs = context_dirs(self.config)
        self.settings = self.config.harness["context"]
        loaded = auto_loaded(self.config, self.tree.paths)
        self.files = [path for path in loaded if path not in self.tree.links]
        self.root = pair(ROOT)
        self._texts: dict[str, str] = {}

    def text(self, path: str) -> str:
        """A file's text (cached); ``""`` when it is not a file."""
        if path not in self._texts:
            self._texts[path] = self.read(path) or ""
        return self._texts[path]

    def follow(self, start: list[str]) -> tuple[list[str], list[str]]:
        """The files loaded from ``start``, which come first, then every file its
        ``@`` imports reach, each once; and guard 4's failures on the way.

        An import or embed of a symlink, or through a symlinked directory,
        fails and is not followed. Only imported files in the repository are
        followed; an embed is checked, never followed.
        """
        globs = [glob.lower() for glob in self.settings["volatile"]]
        failures, loaded = [], list(start)
        for path in loaded:
            for line, verb, target in _references(path, self.text(path)):
                where = f"{path}:{line}: {verb} {target}"
                if match_any(target.lower(), globs):
                    failures.append(f"{where}, which is in context.volatile")
                elif _linked(self.tree, target):
                    failures.append(f"{where}, which is a symlink; {_ITSELF[verb]}")
                elif verb == "imports" and target in self.tree.paths - set(loaded):
                    loaded.append(target)
        return loaded, failures

    def reach(self, folder: str) -> list[str]:
        """A context directory's regular pair files plus the files they import."""
        return self.follow([p for p in pair(folder) if p in self.files])[0]

    def shim_line(self, path: str) -> tuple[int, bool]:
        """The 1-based first non-blank line of a CLAUDE.md, and whether it imports."""
        for at, line in enumerate(markdown.source_lines(self.text(path)), 1):
            if line.strip():
                return at, line.strip() == SHIM
        return 1, False


def missing_files(layout: Layout) -> list[str]:
    """Guard 1 and the import rule."""
    failures = []
    for folder in layout.dirs:
        agents, claude = pair(folder)
        if agents not in layout.tree.paths:
            failures.append(
                f"{shown(folder)}: no {AGENTS}; print a template with "
                f"`harness context template {shown(folder)}`"
            )
        if claude not in layout.tree.paths:
            failures.append(f"{shown(folder)}: no {CLAUDE}; write one whose {_FIRST}")
    for path in layout.tree.links & set(auto_loaded(layout.config, layout.tree.paths)):
        whose = f" whose {_FIRST}" if path.endswith(CLAUDE) else ""
        failures.append(f"{path}: is a symlink; write a regular file{whose}")
    for path in layout.files:
        if path.endswith(CLAUDE) and not (found := layout.shim_line(path))[1]:
            failures.append(f"{path}:{found[0]}: {_MIGRATION}")
    return failures


def budgets(layout: Layout) -> list[str]:
    """Guard 2: the lines a directory loads (its pair and their imports), less
    the ``CLAUDE.md`` import line."""
    failures = []
    for folder in layout.dirs:
        claude = pair(folder)[1]
        reached = layout.reach(folder)
        lines = sum(len(markdown.source_lines(layout.text(p))) for p in reached)
        lines -= layout.shim_line(claude)[1] if claude in layout.files else 0
        key = "root_max_lines" if folder == ROOT else "nested_max_lines"
        cap = layout.settings[key]
        if lines > cap:
            failures.append(
                f"{shown(folder)}: {AGENTS}, {CLAUDE} and their imports hold "
                f"{lines} lines, "
                f"above context.{key} {cap}"
            )
    return failures


def _markers(text: str) -> Iterator[tuple[int, str, str]]:
    """Every generated-block marker line as (1-based line, name, begin|end)."""
    for at, line in enumerate(markdown.source_lines(text), 1):
        if found := MARKER.fullmatch(line.strip()):
            yield at, found[1], found[2]


def _block_failures(path: str, text: str) -> list[str]:
    """A nested file's markers pair up, in order, one block at a time."""
    failures, open_block = [], None
    for at, name, side in _markers(text):
        where = f"{path}:{at}: harness:{name}:{side}"
        if open_block is None and side == "begin":
            open_block = (at, name)
        elif open_block is None:
            failures.append(f"{where} without a begin")
        elif side == "end" and name == open_block[1]:
            open_block = None
        else:
            failures.append(f"{where} inside harness:{open_block[1]}")
    if open_block is not None:
        at, name = open_block
        failures.append(f"{path}:{at}: harness:{name}:begin is never ended")
    return failures


def generated_blocks(layout: Layout) -> list[str]:
    """Guard 3: generated blocks only in nested files, and well formed there."""
    failures = []
    for path in layout.files:
        text = layout.text(path)
        if path in layout.root:
            failures += [
                f"{path}:{at}: a generated block marker; generated blocks belong "
                "in nested files only"
                for at, _, _ in _markers(text)
            ]
        else:
            failures += _block_failures(path, text)
    return failures


def import_target(origin: str, written: str) -> str | None:
    """The repository path an ``@`` import names, or None outside the repository."""
    if written.startswith(("~", "/")):
        return None
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(origin), written))
    return None if joined == ".." or joined.startswith("../") else joined


def _references(path: str, text: str) -> Iterator[tuple[int, str, str]]:
    """(line, verb, target) for each import and embed of a repository path."""
    for link in markdown.imports(text):
        if (target := import_target(path, link.target)) is not None:
            yield link.line, "imports", target
    for link in markdown.links(text, ("image",)):
        found = markdown.resolve(path, link.target)
        if found is not None and found.path:
            yield link.line, "embeds", found.path


def _linked(tree: Tree, path: str) -> bool:
    """Whether ``path``, or a directory on it, is a symlink in the tree."""
    parts = path.split("/")
    return any("/".join(parts[:n]) in tree.links for n in range(1, len(parts) + 1))


def volatile(layout: Layout) -> list[str]:
    """Guard 4: no import or embed of a volatile file or a symlink, imports followed."""
    return layout.follow(layout.files)[1]


def path_bytes(layout: Layout) -> list[str]:
    """Guard 5: auto-loaded bytes along each root-to-directory path."""
    cap = layout.settings["path_max_bytes"]
    if cap is None:
        return []
    reached = {folder: layout.reach(folder) for folder in layout.dirs}
    failures = []
    for folder in layout.dirs:
        loaded = {
            path
            for up in layout.dirs
            if up in (ROOT, folder) or folder.startswith(f"{up}/")
            for path in reached[up]
        }
        total = sum(len(layout.text(path).encode()) for path in loaded)
        if total > cap:
            failures.append(
                f"{shown(folder)}: {total} auto-loaded bytes from the root, above "
                f"context.path_max_bytes {cap}"
            )
    return failures


GUARDS = (missing_files, budgets, generated_blocks, volatile, path_bytes)


def check(config: Config, tree: Tree, read: Callable[[str], str | None]) -> list[str]:
    """R7: every guard's failures, in guard order."""
    layout = Layout(config, tree, read)
    return [failure for guard in GUARDS for failure in guard(layout)]


def template(folder: str) -> str:
    """The ``AGENTS.md`` template ``harness context template <dir>`` prints.

    A nested template holds the governing-ADRs block; the root's holds none,
    since R7 keeps generated blocks out of the root pair.
    """
    folder = directory(folder)
    if folder == ROOT:
        return (
            "# Agents\n\nRules for every agent in this repository. This file is "
            "auto-loaded:\nkeep it short, stable and free of volatile state.\n\n"
            "## Folder map\n\n- `docs/`: documentation\n\n## Always-rules\n\n"
            "- Rule.\n\n## Principles\n\n- Principle.\n"
        )
    begin, end = (f"<!-- harness:{GOVERNING}:{side} -->" for side in ("begin", "end"))
    return (
        f"# {folder}\n\nRules for agents working in `{folder}/`, beyond the root "
        "AGENTS.md. This\nfile is auto-loaded: keep it short, and batch its "
        "edits.\n\n## Rules\n\n- Rule.\n\n## Governing ADRs\n\n"
        f"{begin}\n{end}\n"
    )
