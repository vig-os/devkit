"""``Stamp.from_config``: the resource values the harness computes itself (ADR-harness §3).

The ``files_hash`` oracle below is the ruling's formula written out directly:
``sha256`` over ``path\\0content\\0`` of every matched file, sorted by path.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from harness_fixtures import HARNESS, MINIMAL, OWNERSHIP, git, write_repo
from vig_utils.harness.emit import Stamp
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.source import GitRef, WorkTree

if TYPE_CHECKING:
    from pathlib import Path

MANIFEST = (
    "# vig-os devkit configuration\nDEVKIT_VERSION=2.0.0\nDEVKIT_REPO=owner/name\n"
)
AGENTS = "# Agents\n"


def consumer(root: Path, harness_extra: str = "", **files: str | None) -> Path:
    """The minimal config plus the manifest and AGENTS.md that the default globs need."""
    files = {".vig-os": MANIFEST, "AGENTS.md": AGENTS, **files}
    return write_repo(root, harness_extra, **files)


def expected_hash(root: Path, paths: list[str]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.encode() + b"\0" + (root / path).read_bytes() + b"\0")
    return f"sha256:{digest.hexdigest()}"


def committed(root: Path) -> GitRef:
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return GitRef(root, "HEAD")


def test_the_stamp_comes_from_the_manifest_harness_yaml_and_harness_files(
    tmp_path: Path,
):
    root = consumer(tmp_path, "version: 1.4.0\n", harness="contract: '1.0'\n")
    stamp = Stamp.from_config(WorkTree(root))
    assert stamp == Stamp(
        repo="owner/name",
        harness_version="1.4.0",
        files_hash=expected_hash(root, ["AGENTS.md", HARNESS, OWNERSHIP]),
        contract="1.0",
        devkit_version="2.0.0",
    )


def test_a_git_ref_gives_the_same_stamp_as_its_checkout(tmp_path: Path):
    """Kills: a hash that depends on the host (mtimes, absolute paths, .git)."""
    root = consumer(tmp_path, "harness_files: ['**']\n")
    ref = committed(root)
    on_disk = Stamp.from_config(WorkTree(root))
    assert Stamp.from_config(ref) == on_disk
    tracked = git(root, "ls-files").splitlines()
    assert on_disk.files_hash == expected_hash(root, tracked)


def test_the_stamp_reads_the_ref_not_the_working_tree(tmp_path: Path):
    root = consumer(tmp_path)
    ref = committed(root)
    before = Stamp.from_config(ref)
    (root / "AGENTS.md").write_text("# Agents, edited\n")
    (root / ".vig-os").write_text(MANIFEST.replace("2.0.0", "2.1.0"))
    assert Stamp.from_config(ref) == before
    assert Stamp.from_config(WorkTree(root)).files_hash != before.files_hash
    assert Stamp.from_config(WorkTree(root)).devkit_version == "2.1.0"


@pytest.mark.parametrize(
    ("change", "path"),
    [("content", "AGENTS.md"), ("rename", "docs/process/notes.md")],
)
def test_the_hash_covers_both_paths_and_content(tmp_path: Path, change, path):
    root = consumer(tmp_path, **{path: "same text\n"})
    before = Stamp.from_config(WorkTree(root)).files_hash
    if change == "content":
        (root / path).write_text("other text\n")
    else:
        (root / path).rename(root / "docs/process/renamed.md")
    assert Stamp.from_config(WorkTree(root)).files_hash != before


def test_star_stays_in_one_segment_and_double_star_crosses_them(tmp_path: Path):
    root = consumer(tmp_path, "harness_files: ['docs/**/*.yaml']\n")
    nested = [p for p in MINIMAL if p.endswith(".yaml")]
    assert Stamp.from_config(WorkTree(root)).files_hash == expected_hash(root, nested)
    flat = consumer(tmp_path, "harness_files: ['docs/*']\n")
    with pytest.raises(ConfigError, match=r"harness_files: 'docs/\*' matches no file"):
        Stamp.from_config(WorkTree(flat))


@pytest.mark.parametrize("glob", ["MISSING.md", "docs/process/*.toml", "nowhere/**"])
def test_a_glob_that_matches_nothing_fails_closed(tmp_path: Path, glob: str):
    root = consumer(tmp_path, f"harness_files: ['docs/process/*', '{glob}']\n")
    for source in (WorkTree(root), committed(root)):
        with pytest.raises(ConfigError, match=r"harness_files: .* matches no file"):
            Stamp.from_config(source)


def test_a_symlink_among_the_matches_fails_closed(tmp_path: Path):
    root = consumer(tmp_path)
    (root / "docs/process/link.md").symlink_to("../../AGENTS.md")
    for source in (WorkTree(root), committed(root)):
        with pytest.raises(ConfigError, match="docs/process/link.md: is a symlink"):
            Stamp.from_config(source)


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        (None, r"\.vig-os: not found"),
        ("DEVKIT_VERSION=2.0.0\n", "DEVKIT_REPO is missing"),
        ("DEVKIT_VERSION=2.0.0\nDEVKIT_REPO=\n", "DEVKIT_REPO is missing"),
        ("DEVKIT_REPO=owner/name\n", "DEVKIT_VERSION is missing"),
        (MANIFEST + "DEVKIT_REPO=other/name\n", "DEVKIT_REPO is set twice"),
        (MANIFEST.replace("owner/name", "not a slug"), "DEVKIT_REPO is malformed"),
        (MANIFEST.replace("owner/name", "/etc/passwd"), "DEVKIT_REPO is malformed"),
        (MANIFEST.replace("2.0.0", "latest"), "DEVKIT_VERSION is malformed"),
        (MANIFEST.replace("2.0.0", "'2.0.0"), "DEVKIT_VERSION is malformed"),
    ],
)
def test_a_missing_or_malformed_manifest_value_fails_closed(
    tmp_path: Path, manifest: str | None, message: str
):
    root = consumer(tmp_path, **{".vig-os": manifest})
    with pytest.raises(ConfigError, match=message):
        Stamp.from_config(WorkTree(root))


def test_manifest_comments_and_quotes_are_read_as_the_scaffold_writes_them(
    tmp_path: Path,
):
    manifest = 'DEVKIT_VERSION="2.0.0"  # pinned\nDEVKIT_REPO=owner/name\n'
    root = consumer(tmp_path, **{".vig-os": manifest})
    assert Stamp.from_config(WorkTree(root)).devkit_version == "2.0.0"


def test_an_invalid_harness_yaml_fails_closed(tmp_path: Path):
    root = consumer(tmp_path, harness="contract: 1\nversion: not-semver\n")
    with pytest.raises(ConfigError, match="harness.yaml"):
        Stamp.from_config(WorkTree(root))
