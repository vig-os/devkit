"""Config sources: the working tree and a git ref read the same files the same way."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from harness_fixtures import git
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.source import GitRef, Stat, WorkTree, parse_numstat

if TYPE_CHECKING:
    from pathlib import Path


def committed(root: Path) -> GitRef:
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return GitRef(root, "HEAD")


def test_an_unreadable_file_is_a_config_error_not_a_crash(tmp_path: Path):
    """Kills: an OSError (permissions, EISDIR races) escaping as a traceback."""
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "x.yaml").write_text("a: 1\n")
    (folder / "x.yaml").chmod(0)
    try:
        with pytest.raises(ConfigError, match=r"docs/x\.yaml: cannot read"):
            WorkTree(tmp_path).read("docs/x.yaml")
    finally:
        (folder / "x.yaml").chmod(0o644)


def test_pathspec_magic_is_read_literally_at_a_ref(tmp_path: Path):
    """Kills: ``:/x`` read as "x from the top" at a ref but as ``:/x`` on disk."""
    (tmp_path / ":").mkdir()
    (tmp_path / ":/x").write_text("literal\n")
    (tmp_path / "x").write_text("top\n")
    (tmp_path / "a*").mkdir()
    (tmp_path / "a*/f").write_text("star\n")
    (tmp_path / "ab").mkdir()
    (tmp_path / "ab/f").write_text("glob\n")
    ref, tree = committed(tmp_path), WorkTree(tmp_path)
    assert ref.read(":/x") == tree.read(":/x") == "literal\n"
    assert ref.list_files("a*") == tree.list_files("a*") == ["a*/f"]


def test_symlinks_are_refused_alike_on_disk_and_at_a_ref(tmp_path: Path):
    """Kills: a symlink read as its target on disk but as the link text at a ref."""
    docs = tmp_path / "docs"
    (docs / "folder").mkdir(parents=True)
    (docs / "real.yaml").write_text("a: 1\n")
    (docs / "folder/f.yaml").write_text("b: 2\n")
    (docs / "link.yaml").symlink_to("real.yaml")
    (docs / "linked").symlink_to("folder")
    ref, tree = committed(tmp_path), WorkTree(tmp_path)
    for source in (tree, ref):
        assert source.list_files("docs") == [
            "docs/link.yaml",
            "docs/linked",
            "docs/real.yaml",
        ]
        for path in ("docs/link.yaml", "docs/linked/f.yaml"):
            with pytest.raises(
                ConfigError, match=r"docs/link(ed|\.yaml): is a symlink"
            ):
                source.read(path)
        with pytest.raises(ConfigError, match="docs/linked: is a symlink"):
            source.list_files("docs/linked")


def test_a_ref_lists_its_tree_like_the_checkout(tmp_path: Path):
    """Kills: a commit's file set or symlinks differing from the checkout's, so a
    measured set derived at a ref follows a link the working tree refuses."""
    (tmp_path / "docs/deep").mkdir(parents=True)
    (tmp_path / "docs/deep/a.md").write_text("a\n")
    (tmp_path / "docs/real.md").write_text("r\n")
    (tmp_path / "docs/link.md").symlink_to("real.md")
    (tmp_path / "linked").symlink_to("docs")
    ref = committed(tmp_path)
    assert ref.tree() == WorkTree(tmp_path).tree()
    assert ref.tree().links == {"docs/link.md", "linked"}
    assert ref.tree().paths == {
        "docs/deep/a.md",
        "docs/link.md",
        "docs/real.md",
        "linked",
    }


def test_numstat_parses_plain_changes_renames_and_binary_records():
    """Kills: a rename's two paths misread, counts swapped, or ``-`` read as 0."""
    output = b"3\t1\ta b.py\x00" + b"0\t0\t\x00old.py\x00n\xc3\xbc.py\x00"
    output += b"-\t-\tlogo.png\x00-\t-\t\x00a.bin\x00b.bin\x00"
    assert parse_numstat(output) == [
        Stat("a b.py", "a b.py", 3, 1),
        Stat("old.py", "nü.py", 0, 0),
        Stat("logo.png", "logo.png", None, None),
        Stat("a.bin", "b.bin", None, None),
    ]


def test_numstat_counts_a_binary_looking_file_as_text(tmp_path: Path):
    """Kills: a NUL byte making a changed file count zero lines."""
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "b.dat").write_bytes(b"\x00\nx\ny\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "a")
    (tmp_path / "b.dat").write_bytes(b"\x00\nx\nz\n")
    git(tmp_path, "mv", "b.dat", "c.dat")
    git(tmp_path, "commit", "-q", "-am", "b")
    base, head = GitRef(tmp_path, "HEAD~1"), GitRef(tmp_path, "HEAD")
    assert base.numstat(head) == [Stat("b.dat", "c.dat", 1, 1)]


@pytest.mark.parametrize(
    ("output", "message"),
    [
        (b"x\t1\ta.py\x00", "malformed numstat record 'x\\t1\\ta.py'"),
        (b"nonsense\x00", "malformed numstat record 'nonsense'"),
        (b"1\t2\t\x00old.py\x00", "malformed numstat record '1\\t2\\t'"),
    ],
)
def test_numstat_without_line_counts_or_malformed_is_a_config_error(output, message):
    """Kills: a binary or garbled record read as zero lines, or a ValueError crash."""
    with pytest.raises(ConfigError) as caught:
        parse_numstat(output)
    assert caught.value.errors == [message]
