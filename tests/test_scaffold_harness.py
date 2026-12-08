"""What enabling the default-off ``harness`` group scaffolds (#2122, slice 2).

ADR-harness §1: enabling ``harness`` scaffolds the managed ``justfile.harness``
and the preserved-class seeds under ``docs/process/`` and ``docs/tracking/``.
Two lines are unconditional and reach every consumer, enabled or not: the
managed root justfile's ``import? 'justfile.harness'`` and the managed
``.gitignore``'s ``.harness/`` line. Seeds are written once and never
overwritten. Disabling the group prunes only the managed ``justfile.harness``
and leaves the seeds in place; a file devkit never wrote at one of the group's
paths (no devkit banner) is neither pruned nor reported.

Refs: #2122
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.test_scaffold_feature_groups import _run, _seeded, _tree_diff
from tests.test_scaffold_harness_skills import SKILLS as HARNESS_SKILLS
from tests.workflow_scaffold import scaffold

MANAGED = ("justfile.harness", ".github/workflows/harness-context.yml")
SEEDS = (
    "AGENTS.md",
    "docs/process/harness.yaml",
    "docs/process/ownership.yaml",
    "docs/process/operating-model.md",
    "docs/tracking/milestones.yaml",
    "docs/tracking/now.yaml",
)
# Seeds that carry no banner (ADR-harness §7): the CLAUDE.md shim is only its
# import line, and harness render owns docs/NOW.md whatever it holds.
BARE_SEEDS = ("CLAUDE.md", "docs/NOW.md")
PLAIN = "DEVKIT_VERSION=1.0.0\n"
ENABLED = "DEVKIT_VERSION=1.0.0\nDEVKIT_FEATURES_ENABLED=harness\n"
IMPORT_LINE = "import? 'justfile.harness'"


def _tree(tmp_path: Path, name: str, manifest: str) -> Path:
    proc = _run(tmp_path, name, manifest)
    assert proc.returncode == 0, proc.stderr
    return tmp_path / name


def _rescaffold(tmp_path: Path, seed: Path, name: str):
    proc = scaffold(tmp_path, seed=seed, name=name, check=False)
    assert proc.returncode == 0, proc.stderr
    return proc


def _harness(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the real ``harness`` CLI of this checkout's vig-utils against root."""
    code = "from vig_utils.harness.cli import main; raise SystemExit(main())"
    return subprocess.run(
        [sys.executable, "-c", code, *args, "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )


def _just(
    justfile: Path, *args: str, **extra_env: str
) -> subprocess.CompletedProcess[str]:
    """Run the real ``just`` (the scaffold helper's stub is only on its own PATH).

    The ``HARNESS_*`` PR context that ci-local exports is cleared unless given.
    """
    venv_bin = Path(sys.executable).parent
    env = {k: v for k, v in os.environ.items() if not k.startswith("HARNESS_")}
    env |= {"PATH": f"{venv_bin}{os.pathsep}{os.environ['PATH']}", **extra_env}
    return subprocess.run(
        ["just", "--justfile", str(justfile), *args],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=justfile.parent,
    )


def _git(root: Path, *args: str) -> None:
    ident = ["-c", "user.name=fixture", "-c", "user.email=fixture@example.com"]
    ident += ["-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    subprocess.run(
        ["git", "-C", str(root), *ident, *args], check=True, capture_output=True
    )


# --- harness disabled (the default) -------------------------------------------


def test_disabled_ships_no_harness_path_but_the_two_unconditional_lines(
    tmp_path: Path,
) -> None:
    tree = _tree(tmp_path, "plain", PLAIN)
    for rel in (*MANAGED, *SEEDS, *BARE_SEEDS):
        assert not (tree / rel).exists(), rel
    assert not (tree / "docs/process").exists()
    assert not (tree / "docs/tracking").exists()
    assert ".harness/" in (tree / ".gitignore").read_text().splitlines()
    assert IMPORT_LINE in (tree / "justfile").read_text().splitlines()


def test_enabling_adds_exactly_the_group_paths(tmp_path: Path) -> None:
    """Enabled minus disabled is the group's paths plus the manifest line.

    The group's paths include the role and pass skill directories (#2123),
    the only skills devkit ships since 2.0.0, so their parent is new too.

    The managed-path list differs too: it names the group's managed file. So a
    disabled consumer sees no harness change beyond the two unconditional lines,
    which both trees carry.
    """
    _tree(tmp_path, "plain", PLAIN)
    enabled = _tree(tmp_path, "enabled", ENABLED)
    assert _tree_diff(tmp_path / "plain", enabled) == sorted(
        [
            ".vig-os",
            ".vig-os.managed",
            "AGENTS.md",
            "CLAUDE.md",
            "docs/NOW.md",
            "docs/process",
            "docs/tracking",
            *MANAGED,
            ".claude/skills",
        ]
    )
    for name in HARNESS_SKILLS:
        assert (enabled / ".claude/skills" / name / "SKILL.md").is_file(), name
    for rel in (*MANAGED, *SEEDS, *BARE_SEEDS):
        assert (enabled / rel).is_file(), rel


# --- harness enabled ------------------------------------------------------------


def test_enabled_seeds_validate_with_the_real_harness_cli(tmp_path: Path) -> None:
    tree = _tree(tmp_path, "enabled", ENABLED)
    _git(tree, "init", "-q")
    for command in ("check", "validate"):
        proc = _harness(tree, command)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "harness check: OK" in _harness(tree, "check").stdout


def test_seeds_carry_the_seeded_banner_and_the_recipes_the_managed_one(
    tmp_path: Path,
) -> None:
    tree = _tree(tmp_path, "enabled", ENABLED)
    for rel in SEEDS:
        assert "Seeded by vigOS devkit" in (tree / rel).read_text().splitlines()[0], rel
    assert (
        (tree / "justfile.harness").read_text().startswith("# Managed by vigOS devkit")
    )


def test_the_context_seeds_are_the_shim_and_a_rendered_now_page(
    tmp_path: Path,
) -> None:
    """The shim is exactly its import line (R7's first-line rule), and the NOW
    seed is what ``harness render`` writes from the seeds, so a fresh consumer's
    ``render --check`` never reports the NOW page as drifted."""
    tree = _committed(_tree(tmp_path, "enabled", ENABLED))
    assert (tree / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    proc = _harness(tree, "render", "--check")
    # The roadmap and matrix are not seeded; only the NOW page must be current.
    assert "docs/NOW.md" not in proc.stdout + proc.stderr
    assert "docs/ROADMAP.md: out of date" in proc.stderr
    assert "{{" not in (tree / "docs/NOW.md").read_text()


def test_a_fresh_consumer_passes_r7_once_it_lists_it(tmp_path: Path) -> None:
    """ADR §7: a fresh consumer whose seeds were all written can list R7 in
    its adoption PR; the root AGENTS.md seed fits its budget and holds no
    generated block."""
    tree = _tree(tmp_path, "enabled", ENABLED)
    harness = tree / "docs/process/harness.yaml"
    seeded = harness.read_text()
    assert "rules: [R1, R2, R3, R4, R6, R9, R10]" in seeded
    harness.write_text(seeded.replace("R6, R9, R10]", "R6, R7, R9, R10]"))
    proc = _harness(_committed(tree), "refcheck", "--base", "HEAD")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "R7: ok" in proc.stdout.splitlines()


def test_an_existing_claude_md_is_never_overwritten(tmp_path: Path) -> None:
    """A consumer's own root CLAUDE.md (not a shim) is theirs: the seed is
    written only when absent, and disabling never prunes it."""
    seed = _seeded(tmp_path, "own", ENABLED)
    (seed / "CLAUDE.md").write_text("# My rules\n")
    _rescaffold(tmp_path, seed, "own-tree")
    tree = tmp_path / "own-tree"
    assert (tree / "CLAUDE.md").read_text() == "# My rules\n"
    assert (tree / "AGENTS.md").is_file()
    (tree / ".vig-os").write_text(PLAIN)
    _rescaffold(tmp_path, tree, "disabled")
    assert (tmp_path / "disabled/CLAUDE.md").read_text() == "# My rules\n"


def test_the_now_source_is_stamped_with_the_scaffold_date(tmp_path: Path) -> None:
    """``updated`` is the UTC date the seed was written, never a stale literal.

    A ``date`` stub on the scaffold's PATH pins "today", so the assertion cannot
    pass by the seed happening to carry the current date.
    """
    stub = tmp_path / "stub-bin"
    stub.mkdir()
    (stub / "date").write_text("#!/usr/bin/env bash\necho 2031-02-03\n")
    (stub / "date").chmod(0o755)
    tree = _tree(tmp_path, "enabled", ENABLED)
    now = (tree / "docs/tracking/now.yaml").read_text()
    assert str(yaml.safe_load(now)["updated"]) == "2031-02-03", now
    assert "{{" not in now


def test_an_unedited_now_source_keeps_its_first_date_across_an_upgrade(
    tmp_path: Path,
) -> None:
    """The seed is written once: an upgrade on a later day never restamps it."""
    stub = tmp_path / "stub-bin"
    stub.mkdir()
    date = stub / "date"
    date.write_text("#!/usr/bin/env bash\necho 2031-02-03\n")
    date.chmod(0o755)
    first = _tree(tmp_path, "first", ENABLED)
    date.write_text("#!/usr/bin/env bash\necho 2032-04-05\n")
    _rescaffold(tmp_path, first, "second")
    now = (tmp_path / "second/docs/tracking/now.yaml").read_text()
    assert now == (first / "docs/tracking/now.yaml").read_text()
    assert str(yaml.safe_load(now)["updated"]) == "2031-02-03", now


# --- upgrades -------------------------------------------------------------------


def test_an_upgrade_never_overwrites_edited_seeds(tmp_path: Path) -> None:
    first = _tree(tmp_path, "first", ENABLED)
    edited = {rel: f"# consumer edit of {rel}\n" for rel in (*SEEDS, *BARE_SEEDS)}
    for rel, text in edited.items():
        (first / rel).write_text(text)
    (first / "justfile.harness").write_text("# stale local edit\n")
    _rescaffold(tmp_path, first, "second")
    second = tmp_path / "second"
    for rel, text in edited.items():
        assert (second / rel).read_text() == text, rel
    # The recipes file is managed: regenerated, local edits lost.
    fresh = _tree(tmp_path, "fresh", ENABLED)
    assert (second / "justfile.harness").read_text() == (
        fresh / "justfile.harness"
    ).read_text()


def test_an_upgrade_restores_a_deleted_seed(tmp_path: Path) -> None:
    """Seeds are written when absent, like every preserved-class file."""
    first = _tree(tmp_path, "first", ENABLED)
    (first / "docs/tracking/now.yaml").unlink()
    _rescaffold(tmp_path, first, "second")
    assert (tmp_path / "second/docs/tracking/now.yaml").is_file()


def test_disabling_prunes_the_recipes_and_keeps_the_seeds(tmp_path: Path) -> None:
    first = _tree(tmp_path, "first", ENABLED)
    (first / ".vig-os").write_text(PLAIN)
    proc = _rescaffold(tmp_path, first, "second")
    second = tmp_path / "second"
    assert not (second / "justfile.harness").exists()
    for rel in (*SEEDS, *BARE_SEEDS):
        assert (second / rel).is_file(), rel
    assert "Pruning justfile.harness for feature 'harness' (not enabled)" in proc.stdout
    assert (
        "Feature 'harness' not enabled: docs/process/harness.yaml left in place"
        in proc.stdout
    )
    assert "disabled feature 'harness'" not in proc.stdout


def test_disabling_previews_the_same_plan(tmp_path: Path) -> None:
    first = _tree(tmp_path, "first", ENABLED)
    (first / ".vig-os").write_text(PLAIN)
    proc = scaffold(tmp_path, seed=first, name="preview", check=False, preview=True)
    assert proc.returncode == 0, proc.stderr
    deletions = proc.stdout.split("DELETED", 1)[-1]
    assert "justfile.harness" in deletions
    assert "Note: docs/process/harness.yaml left in place (preserved)" in proc.stdout


def test_never_enabled_consumer_files_at_group_paths_are_left_alone(
    tmp_path: Path,
) -> None:
    """No devkit banner, so devkit never wrote them: no prune, no notice."""
    seed = _seeded(tmp_path, "own", PLAIN)
    own = {
        "justfile.harness": "# my own harness recipes\n",
        "docs/process/harness.yaml": "contract: 1\nversion: 3.1.0\n",
    }
    for rel, text in own.items():
        (seed / rel).parent.mkdir(parents=True, exist_ok=True)
        (seed / rel).write_text(text)
    proc = _rescaffold(tmp_path, seed, "own-tree")
    for rel, text in own.items():
        assert (tmp_path / "own-tree" / rel).read_text() == text, rel
    for line in proc.stdout.splitlines():
        assert not ("Pruning" in line or "left in place" in line) or (
            "harness" not in line
        ), line
    preview = scaffold(
        tmp_path, seed=seed, name="own-preview", check=False, preview=True
    )
    assert preview.returncode == 0, preview.stderr
    assert "justfile.harness" not in preview.stdout
    assert "docs/process/harness.yaml" not in preview.stdout


# --- the justfile import -----------------------------------------------------------


@pytest.mark.parametrize("enabled", [False, True])
def test_the_root_justfile_loads_with_and_without_the_recipes(
    tmp_path: Path, enabled: bool
) -> None:
    tree = _tree(tmp_path, "tree", ENABLED if enabled else PLAIN)
    proc = _just(tree / "justfile", "--list")
    assert proc.returncode == 0, proc.stderr
    for recipe in (
        "harness-check",
        "roadmap",
        "prcheck",
        "ci-local",
        "land",
        "deliver",
    ):
        assert (recipe in proc.stdout) == enabled, recipe


def test_the_recipes_run_the_real_cli(tmp_path: Path) -> None:
    """``roadmap`` renders the views, then ``harness-check <base>`` passes.

    The recipes run in a repo holding only the scaffolded justfiles, the seeds,
    an ADR index and AGENTS.md (the default ``harness_files`` names it), so the
    result proves the recipe wiring, not the state of the rest of the scaffold.
    """
    if shutil.which("just") is None:
        pytest.fail("just is required on PATH")
    tree = _tree(tmp_path, "tree", ENABLED)
    repo = tmp_path / "repo"
    for rel in ("justfile", *MANAGED, *SEEDS):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tree / rel, repo / rel)
    (repo / ".vig-os").write_text("DEVKIT_VERSION=2.0.0\nDEVKIT_REPO=owner/name\n")
    (repo / "docs/adr").mkdir()
    (repo / "docs/adr/README.md").write_text("# ADR index\n")
    (repo / "AGENTS.md").write_text("# Agents\n")
    roadmap = _just(repo / "justfile", "roadmap")
    assert roadmap.returncode == 0, roadmap.stdout + roadmap.stderr
    assert (repo / "docs/ROADMAP.md").is_file()
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    check = _just(repo / "justfile", "harness-check", "HEAD")
    assert check.returncode == 0, check.stdout + check.stderr
    no_base = _just(repo / "justfile", "harness-check")
    assert no_base.returncode != 0
    assert "--base" in no_base.stdout + no_base.stderr
    # ci-local's PR context: the base comes from HARNESS_BASE, no argument.
    from_env = _just(repo / "justfile", "harness-check", HARNESS_BASE="HEAD")
    assert from_env.returncode == 0, from_env.stdout + from_env.stderr
    # prcheck without a base or PR number fails closed before calling gh.
    for env in ({}, {"HARNESS_BASE": "HEAD"}, {"HARNESS_PR": "7"}):
        prcheck = _just(repo / "justfile", "prcheck", **env)
        assert prcheck.returncode != 0, env
        assert "prcheck: no base or PR number" in prcheck.stderr, env


# --- the managed-path list (#2164) ---------------------------------------------

MANAGED_LIST = ".vig-os.managed"


def _listed(tree: Path) -> list[str]:
    lines = (tree / MANAGED_LIST).read_text().splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def _committed(tree: Path) -> Path:
    """The tree after the MIGRATION.md adoption steps, committed as the base."""
    (tree / "docs/adr").mkdir()
    (tree / "docs/adr/README.md").write_text("# ADR index\n")
    _git(tree, "init", "-q")
    _git(tree, "add", "-A")
    _git(tree, "commit", "-q", "-m", "scaffold")
    return tree


def test_the_list_holds_exactly_the_sorted_managed_files(tmp_path: Path) -> None:
    """Every listed path is a file the scaffold manages; no seed is listed."""
    tree = _tree(tmp_path, "enabled", ENABLED)
    listed = _listed(tree)
    assert listed == sorted(listed, key=lambda path: path.encode())
    assert len(listed) == len(set(listed))
    for rel in listed:
        assert (tree / rel).is_file() and not (tree / rel).is_symlink(), rel
    for rel in (
        "justfile.harness",
        ".claude/skills/harness_lead/SKILL.md",
        ".claude/skills/harness_lead/judge.md",
        "SECURITY.md",
    ):
        assert rel in listed, rel
    for rel in (
        *SEEDS,
        *BARE_SEEDS,
        "README.md",
        "CHANGELOG.md",
        ".vig-os",
        MANAGED_LIST,
    ):
        assert rel not in listed, rel


def test_a_scaffolded_harness_consumer_passes_refcheck(tmp_path: Path) -> None:
    """The ADR §2 default config fails without the list, on managed files only."""
    tree = _committed(_tree(tmp_path, "enabled", ENABLED))
    proc = _harness(tree, "refcheck", "--base", "HEAD")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "note: no .vig-os.managed" not in proc.stdout
    (tree / MANAGED_LIST).unlink()
    _git(tree, "commit", "-q", "-am", "drop the list")
    without = _harness(tree, "refcheck", "--base", "HEAD")
    assert without.returncode == 1
    assert "note: no .vig-os.managed" in without.stdout
    failed = [line for line in without.stderr.splitlines() if ": R" in line]
    assert failed, without.stderr
    managed = _listed(_tree(tmp_path, "again", ENABLED))
    for line in failed:
        path = line.split(": ", 2)[2].split(":", 1)[0]
        assert path in managed, line


def test_a_preserved_seed_is_still_checked(tmp_path: Path) -> None:
    tree = _tree(tmp_path, "enabled", ENABLED)
    seed = tree / "docs/process/operating-model.md"
    seed.write_text(seed.read_text() + "\n[gone](missing.md)\n")
    proc = _harness(_committed(tree), "refcheck", "--base", "HEAD")
    assert proc.returncode == 1
    assert "docs/process/operating-model.md" in proc.stderr
    assert "docs/process/missing.md does not exist" in proc.stderr


def test_an_upgrade_that_removes_a_managed_file_drops_it(tmp_path: Path) -> None:
    first = _tree(tmp_path, "first", ENABLED)
    assert "justfile.harness" in _listed(first)
    (first / ".vig-os").write_text(PLAIN)
    _rescaffold(tmp_path, first, "second")
    second = tmp_path / "second"
    assert not (second / "justfile.harness").exists()
    assert "justfile.harness" not in _listed(second)
    assert _listed(second) == _listed(_tree(tmp_path, "plain", PLAIN))


def test_a_consumer_file_at_a_group_path_is_not_listed(tmp_path: Path) -> None:
    """A never-enabled group's path holding the consumer's own file is theirs."""
    seed = _seeded(tmp_path, "own", PLAIN)
    (seed / "justfile.harness").write_text("# my own harness recipes\n")
    _rescaffold(tmp_path, seed, "own-tree")
    assert "justfile.harness" not in _listed(tmp_path / "own-tree")


# A consumer's own file under a managed directory (#2197): the list comes from
# the template, never from the working tree or the --smoke-test overlay.
CONSUMER_OWNED = (
    ".github/workflows/direnv-smoke.yml",
    ".github/workflows/my-own.yml",
    ".devcontainer/scripts/my-own.sh",
)
SMOKE_OVERLAY = (
    ".github/workflows/direnv-smoke.yml",
    ".github/workflows/repository-dispatch.yml",
)


def _add_consumer_files(tree: Path) -> Path:
    for rel in CONSUMER_OWNED:
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_text("# the consumer's own file\n")
    return tree


def test_a_consumer_file_under_a_managed_dir_is_not_listed_on_a_fresh_scaffold(
    tmp_path: Path,
) -> None:
    seed = _add_consumer_files(_seeded(tmp_path, "fresh", PLAIN))
    _rescaffold(tmp_path, seed, "fresh-tree")
    tree = tmp_path / "fresh-tree"
    listed = _listed(tree)
    for rel in CONSUMER_OWNED:
        assert (tree / rel).is_file(), rel
        assert rel not in listed, rel
    assert listed == _listed(_tree(tmp_path, "plain", PLAIN))


def test_a_consumer_file_under_a_managed_dir_is_not_listed_on_an_upgrade(
    tmp_path: Path,
) -> None:
    first = _add_consumer_files(_tree(tmp_path, "first", PLAIN))
    _rescaffold(tmp_path, first, "upgraded")
    listed = _listed(tmp_path / "upgraded")
    for rel in CONSUMER_OWNED:
        assert rel not in listed, rel
    assert listed == _listed(first)


def test_the_smoke_test_overlay_is_not_listed(tmp_path: Path) -> None:
    """The overlay is the smoke fixture's, not part of the consumer contract."""
    proc = scaffold(
        tmp_path, seed=_seeded(tmp_path, "smoke", PLAIN), name="smoke", smoke_test=True
    )
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "smoke"
    listed = _listed(tree)
    for rel in SMOKE_OVERLAY:
        assert (tree / rel).is_file(), rel
        assert rel not in listed, rel
    assert listed == _listed(_tree(tmp_path, "plain", PLAIN))


def test_scaffold_drift_passes_after_a_smoke_test_upgrade(tmp_path: Path) -> None:
    """The smoke deploy upgrades with --smoke-test; Scaffold Drift re-runs without.

    The drift check re-scaffolds the committed tree with ``--force`` and no
    ``--smoke-test``, then diffs: the re-run must change nothing (#2197).
    """
    first = _add_consumer_files(_tree(tmp_path, "first", PLAIN))
    proc = scaffold(tmp_path, seed=first, name="deployed", smoke_test=True, check=False)
    assert proc.returncode == 0, proc.stderr
    deployed = tmp_path / "deployed"
    _rescaffold(tmp_path, deployed, "drift")
    assert _tree_diff(deployed, tmp_path / "drift") == []


def test_a_preview_writes_no_list(tmp_path: Path) -> None:
    proc = _run(tmp_path, "preview", ENABLED, preview=True)
    assert proc.returncode == 0, proc.stderr
    assert not (tmp_path / "preview" / MANAGED_LIST).exists()


def test_a_re_run_writes_the_same_list(tmp_path: Path) -> None:
    """Scaffold Drift re-scaffolds and diffs: an idempotent run must not drift."""
    first = _tree(tmp_path, "first", ENABLED)
    _rescaffold(tmp_path, first, "second")
    assert (tmp_path / "second" / MANAGED_LIST).read_bytes() == (
        first / MANAGED_LIST
    ).read_bytes()


def test_trunk_lists_no_gitflow_only_workflow(tmp_path: Path) -> None:
    """Copy-excluded paths are not managed, and an upgrade to trunk drops them."""
    gitflow = _tree(tmp_path, "gitflow", PLAIN)
    assert ".github/workflows/sync-main-to-dev.yml" in _listed(gitflow)
    proc = scaffold(tmp_path, seed=gitflow, name="trunk", workflow="trunk", check=False)
    assert proc.returncode == 0, proc.stderr
    listed = _listed(tmp_path / "trunk")
    for rel in (
        ".github/workflows/sync-main-to-dev.yml",
        ".github/workflows/prepare-hotfix.yml",
    ):
        assert rel not in listed, rel


@pytest.mark.parametrize(
    ("mode", "pruned"),
    [
        ("bare", (".devcontainer", "flake.nix", ".envrc")),
        ("devcontainer", ("flake.nix", ".envrc")),
    ],
)
def test_a_mode_pruned_file_is_not_listed(
    tmp_path: Path, mode: str, pruned: tuple[str, ...]
) -> None:
    """A template path absent from the tree after the run is never listed."""
    proc = scaffold(tmp_path, seed=_seeded(tmp_path, mode, PLAIN), name=mode, mode=mode)
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / mode
    listed = _listed(tree)
    for rel in pruned:
        assert not (tree / rel).exists(), rel
        assert not [p for p in listed if p == rel or p.startswith(f"{rel}/")], rel
    for rel in listed:
        assert (tree / rel).is_file() and not (tree / rel).is_symlink(), rel
