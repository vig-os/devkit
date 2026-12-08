"""Retired-scaffold-path pruning on ``--force`` upgrades (#1348).

``install.sh --force`` regenerates the paths the *current* scaffold manages and
prunes what the current mode / workflow model / feature set excludes — but a
path that an OLD devkit shipped and a later devkit RETIRED is managed by
neither, so it survived every upgrade. Observed going 0.3.4 -> 1.6.0
(exo-pet/playground-carlos#9): ``.cursor/``, ``.github/actions/resolve-image/``,
``.github/workflows/renovate-changelog.yml`` and ``.hadolint.yaml`` all rode
along. The workflow file is the sharp one — it coexists with the
``renovate-changelog-build``/``-commit`` pair that replaced it and references a
pruned action, so it breaks at its next trigger rather than at upgrade time.

The fix is a cumulative retired-paths manifest (version -> paths retired in it)
consulted against the consumer's PREVIOUS pin, which the upgrade reads from
``.vig-os`` before rewriting it. Version gating is the safety property: a repo
whose pin already post-dates the retirement never had the path shipped to it, so
an identically named file there is the consumer's own and must not be deleted.

2.0.0 retires the issue-workflow skills and the worktree pipeline (#2123,
ADR-harness §6). Those paths belong to the ``skills`` and ``worktree`` feature
groups, so they are group-guarded: pruned only when the group was active at the
previous pin. A consumer that had the group disabled was never shipped them,
and a same-named file there is its own.

Refs: #1348
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import INIT_WORKSPACE, WORKSPACE, scaffold

if TYPE_CHECKING:
    from pathlib import Path

# Every path the manifest retires, with the version that retired it. Kept here
# as the test's own copy so a silent edit of the shell manifest fails loudly.
RETIRED = {
    ".github/workflows/renovate-changelog.yml": "0.3.5",
    ".cursor": "0.4.0",
    ".hadolint.yaml": "0.4.0",
    ".github/actions/resolve-image": "1.1.0",
    # The per-PR pipeline replaced by release-time synthesis (#1423).
    ".github/workflows/renovate-changelog-build.yml": "1.8.0",
    ".github/workflows/renovate-changelog-commit.yml": "1.8.0",
    # Belong to no feature group: every consumer was shipped them (#2123).
    ".claude/agent-models.toml": "2.0.0",
    ".claude/worktrees.json": "2.0.0",
}

# The retired skills by feature group, again the test's own copy (#2123).
RETIRED_SKILLS = {
    "skills": (
        "branch-naming",
        "ci_check",
        "ci_fix",
        "code_debug",
        "code_execute",
        "code_review",
        "code_tdd",
        "code_verify",
        "design_brainstorm",
        "design_plan",
        "git_commit",
        "inception_architect",
        "inception_explore",
        "inception_plan",
        "inception_scope",
        "issue_claim",
        "issue_create",
        "issue_triage",
        "pr_create",
        "pr_post-merge",
        "pr_solve",
        "solve-and-pr",
        "subagent-delegation",
        "tdd",
    ),
    "worktree": (
        "worktree_ask",
        "worktree_brainstorm",
        "worktree_ci-check",
        "worktree_ci-fix",
        "worktree_execute",
        "worktree_plan",
        "worktree_pr",
        "worktree_solve-and-pr",
        "worktree_verify",
    ),
}
JUSTFILE_WORKTREE = ".devcontainer/justfile.worktree"
# Every group-guarded path with its group.
GROUP_RETIRED = {
    **{
        f".claude/skills/{name}": group
        for group, names in RETIRED_SKILLS.items()
        for name in names
    },
    JUSTFILE_WORKTREE: "worktree",
}
LAST_1X = "1.9.0"
DEVKIT_SKILL = (
    "---\nname: {name}\ndescription: devkit skill\n---\n"
    "<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->\n"
    "\n# {name}\n"
)


def _seed(tmp_path: Path, pin: str | None, *, paths: tuple[str, ...]) -> Path:
    """Build a consumer tree pinned at ``pin`` carrying the given stale paths."""
    seed = tmp_path / "seed"
    seed.mkdir()
    if pin is not None:
        (seed / ".vig-os").write_text(f"DEVKIT_VERSION={pin}\n", encoding="utf-8")
    for rel in paths:
        target = seed / rel
        if target.suffix:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# stale scaffold leftover\n", encoding="utf-8")
        else:
            target.mkdir(parents=True, exist_ok=True)
            (target / "leftover.txt").write_text("stale\n", encoding="utf-8")
    return seed


def test_manifest_declares_every_known_retired_path() -> None:
    """The shell manifest carries each retired path with its retiring version."""
    init = INIT_WORKSPACE.read_text(encoding="utf-8")
    assert "retired_paths()" in init
    for rel, version in RETIRED.items():
        assert f"{version} {rel}" in init, f"missing manifest entry: {version} {rel}"


def test_upgrade_from_an_old_pin_prunes_retired_paths(tmp_path: Path) -> None:
    """A 0.3.4 consumer loses every path retired after its pin."""
    seed = _seed(tmp_path, "0.3.4", paths=tuple(RETIRED))
    proc = scaffold(tmp_path, seed=seed, name="old-pin")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "old-pin"
    for rel in RETIRED:
        assert not (tree / rel).exists(), f"{rel} survived the upgrade"
    # The prune announces itself — a silent deletion is not reviewable.
    assert "#1348" in proc.stdout


def test_legacy_devcontainer_version_pin_is_honored(tmp_path: Path) -> None:
    """The pre-#781 DEVCONTAINER_VERSION key gates the prune just the same.

    Repos still on the legacy key are exactly the oldest ones, i.e. those most
    likely to carry the leftovers, so reading only DEVKIT_VERSION would miss
    the whole population this fix targets.
    """
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text("DEVCONTAINER_VERSION=0.3.4\n", encoding="utf-8")
    (seed / ".hadolint.yaml").write_text("# stale\n", encoding="utf-8")
    proc = scaffold(tmp_path, seed=seed, name="legacy-pin")
    assert proc.returncode == 0, proc.stderr
    assert not (tmp_path / "legacy-pin" / ".hadolint.yaml").exists()


def test_pin_past_the_retirement_keeps_the_path(tmp_path: Path) -> None:
    """A current consumer's identically named files are the consumer's own.

    Version gating is what makes the prune safe: ``.cursor/`` and
    ``.hadolint.yaml`` are generic names a repo pinned past 0.4.0 may own
    outright, and deleting those would be data loss.
    """
    seed = _seed(tmp_path, "1.6.0", paths=(".cursor", ".hadolint.yaml"))
    proc = scaffold(tmp_path, seed=seed, name="new-pin")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "new-pin"
    assert (tree / ".cursor").is_dir()
    assert (tree / ".hadolint.yaml").is_file()


def test_unpinned_workspace_prunes_nothing(tmp_path: Path) -> None:
    """No pin (fresh install, or a manifest-less tree) means no evidence."""
    seed = _seed(tmp_path, None, paths=(".cursor",))
    proc = scaffold(tmp_path, seed=seed, name="no-pin")
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "no-pin" / ".cursor").is_dir()


def test_preview_reports_retired_paths_without_deleting(tmp_path: Path) -> None:
    """--preview lists the prune under DELETIONS and mutates nothing (#886)."""
    seed = _seed(tmp_path, "0.3.4", paths=(".hadolint.yaml",))
    proc = scaffold(tmp_path, seed=seed, name="preview", preview=True)
    assert proc.returncode == 0, proc.stderr
    assert "DELETED" in proc.stdout
    assert ".hadolint.yaml" in proc.stdout
    assert (tmp_path / "preview" / ".hadolint.yaml").is_file()


def test_the_33_skills_are_retired() -> None:
    """ADR-harness §6 names 33 skills; the template ships none of them."""
    assert sum(len(names) for names in RETIRED_SKILLS.values()) == 33
    for rel in [*GROUP_RETIRED, *(p for p, v in RETIRED.items() if v == "2.0.0")]:
        assert not (WORKSPACE / rel).exists(), f"the template still ships {rel}"


def _group_seed(tmp_path: Path, manifest: str, *, edited: bool = False) -> Path:
    """A 1.x consumer holding every group-guarded path and the plain 2.0.0 ones.

    Each skill is devkit's (front matter plus the managed banner) unless
    ``edited``, in which case it is the consumer's own rewrite of the file.
    """
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(f"DEVKIT_VERSION={LAST_1X}\n{manifest}")
    for rel in GROUP_RETIRED:
        name = rel.rsplit("/", 1)[-1]
        if rel == JUSTFILE_WORKTREE:
            target, text = seed / rel, "# worktree recipes\nworktree-start:\n"
        else:
            target = seed / rel / "SKILL.md"
            text = f"# my own {name}\n" if edited else DEVKIT_SKILL.format(name=name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    for rel in (".claude/agent-models.toml", ".claude/worktrees.json"):
        (seed / rel).write_text("# shipped by 1.x\n", encoding="utf-8")
    return seed


def _left(tree: Path) -> set[str]:
    return {rel for rel in GROUP_RETIRED if (tree / rel).exists()}


def test_active_groups_prune_the_retired_skills_and_pipeline(tmp_path: Path) -> None:
    """Both groups active at the 1.x pin: every retired path goes."""
    proc = scaffold(tmp_path, seed=_group_seed(tmp_path, ""), name="active")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "active"
    assert _left(tree) == set()
    assert not (tree / ".claude/agent-models.toml").exists()
    assert not (tree / ".claude/worktrees.json").exists()
    assert "Pruning retired scaffold path .claude/skills/issue_claim" in proc.stdout


def test_disabled_groups_keep_same_named_files(tmp_path: Path) -> None:
    """Groups disabled at the 1.x pin: the files are the consumer's own.

    A plain ``retired_paths()`` entry would delete them, since it asks only
    whether the pin predates the retirement.
    """
    manifest = "DEVKIT_FEATURES_DISABLED=skills,worktree\n"
    proc = scaffold(tmp_path, seed=_group_seed(tmp_path, manifest), name="off")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "off"
    assert _left(tree) == set(GROUP_RETIRED)
    # The plain entries belong to no group: every 1.x consumer got them.
    assert not (tree / ".claude/agent-models.toml").exists()


def test_each_group_is_guarded_on_its_own(tmp_path: Path) -> None:
    """Only ``skills`` disabled: the worktree group's paths still go."""
    manifest = "DEVKIT_FEATURES_DISABLED=skills\n"
    proc = scaffold(tmp_path, seed=_group_seed(tmp_path, manifest), name="half")
    assert proc.returncode == 0, proc.stderr
    kept = {rel for rel, group in GROUP_RETIRED.items() if group == "skills"}
    assert _left(tmp_path / "half") == kept


def test_an_edited_file_in_an_active_group_is_pruned(tmp_path: Path) -> None:
    """Like every retired path (#1348), provenance is the pin, not the content.

    The group was active at the 1.x pin, so devkit shipped these paths there
    and a local edit does not make them the consumer's.
    """
    proc = scaffold(tmp_path, seed=_group_seed(tmp_path, "", edited=True), name="ed")
    assert proc.returncode == 0, proc.stderr
    assert _left(tmp_path / "ed") == set()


def test_a_pin_at_the_retirement_keeps_the_paths(tmp_path: Path) -> None:
    """A 2.0.0 tree was never shipped them: a same-named path is the consumer's."""
    seed = _group_seed(tmp_path, "")
    manifest = (seed / ".vig-os").read_text().replace(LAST_1X, "2.0.0")
    (seed / ".vig-os").write_text(manifest)
    proc = scaffold(tmp_path, seed=seed, name="at")
    assert proc.returncode == 0, proc.stderr
    assert _left(tmp_path / "at") == set(GROUP_RETIRED)


def test_justfile_worktree_is_kept_outside_the_container_modes(tmp_path: Path) -> None:
    """A direnv consumer's own ``.devcontainer/`` is never touched (#738)."""
    proc = scaffold(tmp_path, seed=_group_seed(tmp_path, ""), name="dr", mode="direnv")
    assert proc.returncode == 0, proc.stderr
    assert _left(tmp_path / "dr") == {JUSTFILE_WORKTREE}


def test_preview_lists_exactly_the_guarded_prune(tmp_path: Path) -> None:
    """--preview reports the block's deletions from the same function."""
    active = scaffold(tmp_path, seed=_group_seed(tmp_path, ""), name="pa", preview=True)
    assert active.returncode == 0, active.stderr
    assert all(rel in active.stdout for rel in GROUP_RETIRED)
    assert _left(tmp_path / "pa") == set(GROUP_RETIRED)

    off = tmp_path / "off"
    off.mkdir()
    manifest = "DEVKIT_FEATURES_DISABLED=skills,worktree\n"
    disabled = scaffold(off, seed=_group_seed(off, manifest), name="pd", preview=True)
    assert disabled.returncode == 0, disabled.stderr
    assert not [rel for rel in GROUP_RETIRED if rel in disabled.stdout]


def _tombstone_run(tmp_path: Path, pin: str | None, *, preview: bool = False) -> str:
    manifest = "DEVKIT_FEATURES_DISABLED=skills,worktree\n"
    seed = tmp_path / "seed"
    seed.mkdir()
    version = "" if pin is None else f"DEVKIT_VERSION={pin}\n"
    (seed / ".vig-os").write_text(f"{version}{manifest}")
    proc = scaffold(tmp_path, seed=seed, name="tomb", preview=preview)
    assert proc.returncode == 0, proc.stderr
    assert "'skills' retired in 2.0.0" in proc.stdout
    assert "'worktree' retired in 2.0.0" in proc.stdout
    return proc.stdout


@pytest.mark.parametrize("preview", [False, True], ids=["upgrade", "preview"])
def test_the_retired_group_names_may_be_dropped_from_a_2x_pin(
    tmp_path: Path, preview: bool
) -> None:
    """``skills`` and ``worktree`` are tombstones: valid, and say so.

    From a 2.x pin the keys guard nothing any more, so dropping them is safe.
    """
    out = _tombstone_run(tmp_path, "2.0.0", preview=preview)
    assert "DEVKIT_FEATURES_DISABLED=skills is a no-op you may drop (#2123)" in out
    assert "keep DEVKIT_FEATURES_DISABLED" not in out
    assert "protects" not in out


@pytest.mark.parametrize("preview", [False, True], ids=["upgrade", "preview"])
@pytest.mark.parametrize("pin", [None, "not-a-version"], ids=["no-pin", "malformed"])
def test_the_retired_group_names_without_a_readable_pin(
    tmp_path: Path, pin: str | None, preview: bool
) -> None:
    """Without a readable pin the prune deletes nothing, so the key protects
    nothing either: the notice must not claim it does."""
    out = _tombstone_run(tmp_path, pin, preview=preview)
    assert (
        "DEVKIT_FEATURES_DISABLED=skills is a no-op you may drop: without a "
        "readable devkit pin nothing is pruned (#2123)" in out
    )
    assert "protects" not in out


@pytest.mark.parametrize("preview", [False, True], ids=["upgrade", "preview"])
def test_the_retired_group_names_must_be_kept_from_a_1x_pin(
    tmp_path: Path, preview: bool
) -> None:
    """Below 2.0.0 the key is what keeps the consumer's same-named files.

    Dropping it before the adoption merges would make the next upgrade from
    the 1.x pin prune them, so the notice says to keep it.
    """
    out = _tombstone_run(tmp_path, LAST_1X, preview=preview)
    assert (
        "keep DEVKIT_FEATURES_DISABLED=skills until this upgrade is merged: "
        "it protects your same-named files" in out
    )
    assert "you may drop" not in out


def _with_extras(seed: Path) -> Path:
    """Add a consumer file inside a retired skill dir, and the README devkit
    shipped in ``inception_explore``."""
    (seed / ".claude/skills/tdd/notes.md").write_text("# my notes\n")
    (seed / ".claude/skills/inception_explore/README.md").write_text(
        "<!-- Managed by vigOS devkit — regenerated on upgrade -->\n# Inception\n"
    )
    return seed


def test_a_consumer_file_in_a_retired_skill_dir_survives(tmp_path: Path) -> None:
    """The prune removes only the files devkit shipped (ADR-harness §6).

    ``SKILL.md`` goes; the consumer's own file and so the directory stay, and
    the run names what it left behind.
    """
    seed = _with_extras(_group_seed(tmp_path, ""))
    proc = scaffold(tmp_path, seed=seed, name="extra")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "extra"
    assert not (tree / ".claude/skills/tdd/SKILL.md").exists()
    assert (tree / ".claude/skills/tdd/notes.md").read_text() == "# my notes\n"
    assert ".claude/skills/tdd/notes.md" in proc.stdout
    # Every other retired skill dir held only devkit's files and is gone,
    # the README devkit shipped in inception_explore included.
    assert _left(tree) == {".claude/skills/tdd"}


def test_a_symlinked_retired_skill_dir_is_never_followed(tmp_path: Path) -> None:
    """A skill dir that is a symlink is the consumer's: nothing through it goes."""
    seed = _group_seed(tmp_path, "")
    target = tmp_path / "elsewhere"
    (seed / ".claude/skills/tdd").rename(target)
    (seed / ".claude/skills/tdd").symlink_to(target)
    # Built in place: the helper's seed copy would dereference the link.
    shutil.copytree(seed, tmp_path / "link", symlinks=True)
    proc = scaffold(tmp_path, name="link")
    assert proc.returncode == 0, proc.stderr
    assert (target / "SKILL.md").is_file()
    assert (tmp_path / "link/.claude/skills/tdd").is_symlink()


def test_preview_lists_exactly_the_files_and_dirs_deleted(tmp_path: Path) -> None:
    """--preview names each deleted file, each directory the prune empties,
    and no file of the consumer's."""
    seed = _with_extras(_group_seed(tmp_path, ""))
    proc = scaffold(tmp_path, seed=seed, name="pv", preview=True)
    assert proc.returncode == 0, proc.stderr
    deleted = [
        line.split()[1]
        for line in proc.stdout.splitlines()
        if line.strip().startswith("✗  .claude/skills/")
    ]
    names = [n for names in RETIRED_SKILLS.values() for n in names]
    expected = {f".claude/skills/{n}/SKILL.md" for n in names}
    expected |= {".claude/skills/inception_explore/README.md"}
    expected |= {f".claude/skills/{n}/" for n in names if n != "tdd"}
    assert set(deleted) == expected
    assert ".claude/skills/tdd/notes.md" not in [d.rstrip("/") for d in deleted]
