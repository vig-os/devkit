"""Where harness config is read from: the working tree or one git commit.

A PR is judged by the config of its base (ADR-harness §5), so every reader takes
a source instead of opening files itself. Paths are repository-relative POSIX
paths; ``root`` is the repository root.

Both sources read the same files the same way:

- paths are literal: git pathspec magic (``:/x``, ``*``) is never interpreted;
- a symlink, as the file itself or as a directory on its path, is listed but
  never followed: reading through one is a :class:`ConfigError`, because a link
  is the link text in git and its target on disk;
- an unreadable file is a :class:`ConfigError`, never a traceback.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from vig_utils.harness.errors import ConfigError

_SYMLINK_MODE = "120000"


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

    def _tree(self, *pathspecs: str) -> list[tuple[str, str, str, str]]:
        """List (mode, type, object, path) entries of ``ls-tree`` for pathspecs."""
        result = self._git("ls-tree", "-z", "--full-tree", self.sha, "--", *pathspecs)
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

    def list_files(self, directory: str) -> list[str]:
        """Return the files and symlinks directly inside ``directory``, sorted."""
        entries = self._tree(*_prefixes(directory))
        self._refuse_symlinks(entries, directory)
        return sorted(
            path for _, kind, _, path in self._tree(f"{directory}/") if kind == "blob"
        )
