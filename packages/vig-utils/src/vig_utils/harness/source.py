"""Where harness config is read from: the working tree or one git commit.

A PR is judged by the config of its base (ADR-harness §5), so every reader takes
a source instead of opening files itself. Paths are repository-relative POSIX
paths; ``root`` is the repository root.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from vig_utils.harness.errors import ConfigError


def _decode(path: str, data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ConfigError([f"{path}: not UTF-8: {error}"]) from error


class WorkTree:
    """Read files from the checkout as it is on disk, committed or not."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def read(self, path: str) -> str | None:
        """Return the file's text, or None when it does not exist."""
        file = self.root / path
        return _decode(path, file.read_bytes()) if file.is_file() else None

    def list_files(self, directory: str) -> list[str]:
        """Return the files directly inside ``directory``, sorted."""
        folder = self.root / directory
        if not folder.is_dir():
            return []
        return sorted(f"{directory}/{p.name}" for p in folder.iterdir() if p.is_file())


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
                ["git", "-C", str(self.root), *args], capture_output=True, check=False
            )
        except OSError as error:
            raise ConfigError([f"cannot run git: {error}"]) from error

    def _tree(self, pathspec: str) -> list[tuple[str, str, str]]:
        """List (type, object, path) entries of ``ls-tree`` for one pathspec."""
        result = self._git("ls-tree", "-z", "--full-tree", self.sha, "--", pathspec)
        if result.returncode:
            message = result.stderr.decode(errors="replace").strip()
            raise ConfigError([f"git ls-tree {pathspec} at {self.sha}: {message}"])
        entries = []
        for record in result.stdout.decode(errors="surrogateescape").split("\0"):
            if record:
                meta, path = record.split("\t", 1)
                _, kind, obj = meta.split()
                entries.append((kind, obj, path))
        return entries

    def read(self, path: str) -> str | None:
        """Return the file's text at the commit, or None when it is not a file there."""
        blobs = [
            obj
            for kind, obj, name in self._tree(path)
            if kind == "blob" and name == path
        ]
        if not blobs:
            return None
        result = self._git("cat-file", "blob", blobs[0])
        if result.returncode:
            raise ConfigError([f"{path}: cannot read blob at {self.sha}"])
        return _decode(path, result.stdout)

    def list_files(self, directory: str) -> list[str]:
        """Return the files directly inside ``directory`` at the commit, sorted."""
        return sorted(
            path for kind, _, path in self._tree(f"{directory}/") if kind == "blob"
        )
