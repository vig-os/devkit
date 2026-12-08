"""Where harness config is read from: the working tree or one git commit.

A PR is judged by the config of its base (ADR-harness §5), so every reader takes
a source instead of opening files itself. Paths are repository-relative POSIX
paths; ``root`` is the repository root.

Both sources read the same files the same way:

- paths are literal: git pathspec magic (``:/x``, ``*``) is never interpreted;
- a symlink, as the file itself or as a directory on its path, is listed but
  never followed: reading through one is a :class:`ConfigError`, because a link
  is the link text in git and its target on disk;
- an unreadable file is a :class:`ConfigError`, never a traceback;
- :meth:`walk` lists a whole subtree and never descends into ``.git``, which
  git does not track, so a checkout and its commit list the same files.

:meth:`WorkTree.tree` lists what git tracks or would track in the checkout, for
the rules that check content rather than config (refcheck). Unlike
:meth:`WorkTree.walk`, it leaves out ``.gitignore``d files. :meth:`GitRef.tree`
lists a commit's paths and symlinks the same way (``harness context diff``).

:meth:`GitRef.changes` is the diff from a commit to the working tree, for the
rules that compare a change with its base (refcheck R10). :meth:`GitRef.numstat`
is the diff between two commits with line counts, and :meth:`GitRef.merge_base`
the commit a PR forked from (prcheck).
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from vig_utils.harness.errors import ConfigError

_SYMLINK_MODE = "120000"
_GIT_DIR = ".git"


def _decode(path: str, data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ConfigError([f"{path}: not UTF-8: {error}"]) from error


def _symlink(path: str) -> ConfigError:
    return ConfigError([f"{path}: is a symlink; harness reads regular files only"])


def _prefixes(path: str) -> list[str]:
    """``a/b/c`` -> ``["a", "a/b", "a/b/c"]``."""
    parts = path.split("/")
    return ["/".join(parts[: i + 1]) for i in range(len(parts))]


@dataclass(frozen=True)
class Change:
    """One changed path: git's status letter, the base path and the new path.

    ``new`` differs from ``path`` only for a rename (``R``) or a copy (``C``).
    """

    status: str
    path: str
    new: str


def parse_name_status(output: bytes) -> list[Change]:
    """Parse ``git diff --name-status -z``: renames and copies carry two paths."""
    fields = output.decode(errors="surrogateescape").split("\0")
    changes, at = [], 0
    while at < len(fields) and fields[at]:
        status = fields[at][0]
        if status in "RC":
            changes.append(Change(status, fields[at + 1], fields[at + 2]))
            at += 3
        else:
            changes.append(Change(status, fields[at + 1], fields[at + 1]))
            at += 2
    return changes


@dataclass(frozen=True)
class Stat:
    """One changed path with its line counts; ``new`` differs only for a rename.

    ``added`` and ``deleted`` are None only in :func:`parse_numstat`'s result,
    for a file git calls binary; :meth:`GitRef.numstat` always fills them in.
    """

    path: str
    new: str
    added: int | None
    deleted: int | None


_NUMSTAT = re.compile(r"(?:(\d+)\t(\d+)|-\t-)\t(.*)", re.DOTALL)
_HUNK = re.compile(rb"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def parse_numstat(output: bytes) -> list[Stat]:
    """Parse ``git diff --numstat -z``: a rename's two paths follow an empty one.

    git's ``-`` counts (a binary file) read as None; a malformed record is a
    :class:`ConfigError`, never a traceback.
    """
    fields = output.decode(errors="surrogateescape").split("\0")
    stats, at = [], 0
    while at < len(fields) and fields[at]:
        record = fields[at]
        match = _NUMSTAT.fullmatch(record)
        renamed = match is not None and not match[3]
        if match is None or (renamed and not all(fields[at + 1 : at + 3])):
            raise ConfigError([f"malformed numstat record {record!r}"])
        counts = (None, None) if match[1] is None else (int(match[1]), int(match[2]))
        if renamed:
            stats.append(Stat(fields[at + 1], fields[at + 2], *counts))
            at += 3
        else:
            stats.append(Stat(match[3], match[3], *counts))
            at += 1
    return stats


@dataclass(frozen=True)
class Tree:
    """The paths of a checkout. ``paths`` holds files, symlinks and submodules."""

    paths: frozenset[str]
    links: frozenset[str]

    @cached_property
    def _dirs(self) -> frozenset[str]:
        return frozenset(
            prefix for path in self.paths for prefix in _prefixes(path)[:-1]
        )

    def exists(self, path: str) -> bool:
        """Whether ``path`` is a listed path or a directory holding one ("" is the root)."""
        return path in ("", ".") or path in self.paths or path in self._dirs


class WorkTree:
    """Read files from the checkout as it is on disk, committed or not."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def _refuse_symlinks(self, path: str) -> None:
        for prefix in _prefixes(path):
            if (self.root / prefix).is_symlink():
                raise _symlink(prefix)

    def read(self, path: str) -> str | None:
        """Return the file's text, or None when it does not exist."""
        self._refuse_symlinks(path)
        file = self.root / path
        try:
            return _decode(path, file.read_bytes()) if file.is_file() else None
        except OSError as error:
            raise ConfigError([f"{path}: cannot read: {error.strerror}"]) from error

    def tree(self) -> Tree:
        """Every path git tracks or would track (``.gitignore`` applies) on disk.

        Tracked files deleted from disk are left out. Outside a git repository
        this is a :class:`ConfigError`: the file set is never guessed from disk.
        """
        command = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]
        try:
            result = subprocess.run(
                ["git", "--literal-pathspecs", "-C", str(self.root), *command],
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise ConfigError([f"cannot run git: {error}"]) from error
        if result.returncode:
            message = " ".join(result.stderr.decode(errors="replace").split())
            raise ConfigError([f"cannot list the files of {self.root}: {message}"])
        names = result.stdout.decode(errors="surrogateescape").split("\0")
        paths = {name.rstrip("/") for name in names if name}
        paths = {p for p in paths if (self.root / p).exists(follow_symlinks=False)}
        links = {path for path in paths if (self.root / path).is_symlink()}
        return Tree(frozenset(paths), frozenset(links))

    def list_files(self, directory: str) -> list[str]:
        """Return the files and symlinks directly inside ``directory``, sorted."""
        self._refuse_symlinks(directory)
        folder = self.root / directory
        try:
            if not folder.is_dir():
                return []
            return sorted(
                f"{directory}/{p.name}"
                for p in folder.iterdir()
                if p.is_symlink() or p.is_file()
            )
        except OSError as error:
            raise ConfigError(
                [f"{directory}: cannot list: {error.strerror}"]
            ) from error

    def walk(self, directory: str = "") -> list[str]:
        """Return every file and symlink below ``directory`` (``""``: the root), sorted.

        A symlink, to a file or a directory, is listed and never descended into.
        """
        if directory:
            self._refuse_symlinks(directory)
        top = self.root / directory
        if not top.is_dir():
            return []

        def refuse(error: OSError) -> None:
            raise ConfigError([f"{directory or '.'}: cannot list: {error.strerror}"])

        found = []
        for folder, dirs, files in top.walk(on_error=refuse):
            dirs[:] = [name for name in dirs if name != _GIT_DIR]
            relative = folder.relative_to(self.root).as_posix()
            prefix = "" if relative == "." else f"{relative}/"
            found += [prefix + name for name in files if name != _GIT_DIR]
        return sorted(found)


class GitRef:
    """Read files from one commit; the ref is resolved once, at construction."""

    def __init__(self, root: Path | str, ref: str) -> None:
        self.root = Path(root)
        result = self._git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if result.returncode:
            raise ConfigError([f"cannot resolve git ref {ref!r} in {self.root}"])
        self.sha = result.stdout.decode().strip()

    def _git(self, *args: str) -> subprocess.CompletedProcess[bytes]:
        try:
            return subprocess.run(
                ["git", "--literal-pathspecs", "-C", str(self.root), *args],
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise ConfigError([f"cannot run git: {error}"]) from error

    def _tree(
        self, *pathspecs: str, recursive: bool = False
    ) -> list[tuple[str, str, str, str]]:
        """List (mode, type, object, path) entries of ``ls-tree`` for pathspecs."""
        flags = ("-z", "--full-tree", *(("-r",) if recursive else ()))
        result = self._git("ls-tree", *flags, self.sha, "--", *pathspecs)
        if result.returncode:
            message = result.stderr.decode(errors="replace").strip()
            spelled = " ".join(pathspecs)
            raise ConfigError([f"git ls-tree {spelled} at {self.sha}: {message}"])
        entries = []
        for record in result.stdout.decode(errors="surrogateescape").split("\0"):
            if record:
                meta, path = record.split("\t", 1)
                mode, kind, obj = meta.split()
                entries.append((mode, kind, obj, path))
        return entries

    def changes(self) -> list[Change]:
        """The tracked paths that differ between the commit and the working tree.

        Renames are detected (``-M``); paths come NUL-separated, so spaces,
        Unicode and newlines in names survive. A diff git cannot produce is a
        :class:`ConfigError`, never an empty change set.
        """
        flags = ("--name-status", "-z", "-M", "--no-ext-diff", "--no-textconv")
        result = self._git("diff", *flags, self.sha, "--")
        if result.returncode:
            message = " ".join(result.stderr.decode(errors="replace").split())
            raise ConfigError(
                [f"cannot diff the working tree against {self.sha}: {message}"]
            )
        return parse_name_status(result.stdout)

    def numstat(self, head: GitRef) -> list[Stat]:
        """The paths that differ from this commit to ``head``, with line counts.

        Renames are detected (``-M``) and paths come NUL-separated, as for
        :meth:`changes`. A file git calls binary (``-`` counts) is counted as
        text from its ``--text`` patch, so it never reads as zero lines. A diff
        git cannot produce is a :class:`ConfigError`.
        """
        flags = ("--numstat", "-z", "-M", "--no-ext-diff", "--no-textconv")
        output = self._diff(head, flags)
        return [
            self._text_counts(head, stat) if stat.added is None else stat
            for stat in parse_numstat(output)
        ]

    def _diff(self, head: GitRef, flags: tuple[str, ...], paths: tuple = ()) -> bytes:
        """``git diff <flags> <this> <head> -- <paths>``; a failure is a ConfigError."""
        result = self._git("diff", *flags, self.sha, head.sha, "--", *paths)
        if result.returncode:
            message = " ".join(result.stderr.decode(errors="replace").split())
            raise ConfigError([f"cannot diff {self.sha} against {head.sha}: {message}"])
        return result.stdout

    def _text_counts(self, head: GitRef, stat: Stat) -> Stat:
        """Count a binary-looking file's lines from the hunk headers of its text patch."""
        flags = ("--text", "-U0", "-M", "--no-color", "--no-ext-diff", "--no-textconv")
        patch = self._diff(head, flags, tuple(dict.fromkeys((stat.path, stat.new))))
        added = deleted = 0
        for line in patch.split(b"\n"):
            if hunk := _HUNK.match(line):
                deleted += int(hunk[1] or 1)
                added += int(hunk[2] or 1)
        return Stat(stat.path, stat.new, added, deleted)

    def merge_base(self, head: GitRef) -> GitRef:
        """The best common ancestor of this commit and ``head``; none is a ConfigError."""
        result = self._git("merge-base", self.sha, head.sha)
        if result.returncode:
            raise ConfigError([f"{self.sha} and {head.sha} have no merge base"])
        return GitRef(self.root, result.stdout.decode().strip())

    @staticmethod
    def _refuse_symlinks(entries: list[tuple[str, str, str, str]], path: str) -> None:
        links = {name for mode, _, _, name in entries if mode == _SYMLINK_MODE}
        for prefix in _prefixes(path):
            if prefix in links:
                raise _symlink(prefix)

    def read(self, path: str) -> str | None:
        """Return the file's text at the commit, or None when it is not a file there."""
        entries = self._tree(*_prefixes(path))
        self._refuse_symlinks(entries, path)
        blobs = [
            obj for _, kind, obj, name in entries if kind == "blob" and name == path
        ]
        if not blobs:
            return None
        result = self._git("cat-file", "blob", blobs[0])
        if result.returncode:
            raise ConfigError([f"{path}: cannot read blob at {self.sha}"])
        return _decode(path, result.stdout)

    def tree(self) -> Tree:
        """Every file, symlink and submodule at the commit, like :meth:`WorkTree.tree`."""
        entries = self._tree(recursive=True)
        paths = {path for _, kind, _, path in entries if kind in ("blob", "commit")}
        links = {path for mode, _, _, path in entries if mode == _SYMLINK_MODE}
        return Tree(frozenset(paths), frozenset(links))

    def list_files(self, directory: str) -> list[str]:
        """Return the files and symlinks directly inside ``directory``, sorted."""
        entries = self._tree(*_prefixes(directory))
        self._refuse_symlinks(entries, directory)
        return sorted(
            path for _, kind, _, path in self._tree(f"{directory}/") if kind == "blob"
        )

    def walk(self, directory: str = "") -> list[str]:
        """Return every file and symlink below ``directory`` (``""``: the root), sorted."""
        if directory:
            self._refuse_symlinks(self._tree(*_prefixes(directory)), directory)
        spec = (f"{directory}/",) if directory else ()
        return sorted(
            path
            for _, kind, _, path in self._tree(*spec, recursive=True)
            if kind == "blob"
        )
