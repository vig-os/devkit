"""The scaffold feature-group registry and ``DEVKIT_FEATURES_ENABLED`` (#2122).

ADR-harness §1 gives every scaffold feature group a default. The nine existing
groups are default-on: active unless named in ``DEVKIT_FEATURES_DISABLED``
(#1284). ``harness`` is the first default-off group: active only when named in
the new ``DEVKIT_FEATURES_ENABLED`` key. Each name has exactly one meaningful
key, so naming a group in the other key aborts the scaffold instead of
silently doing nothing, and so does an unknown name.

``harness`` is registered here with no paths yet (later slices of #2122 add
them), so enabling it must not change the tree beyond the manifest line that
records it. Both keys round-trip through ``--force``: together with the
registry defaults they are the effective feature set the next upgrade reads
back as "what was active at the previous pin" (ADR-harness §6).

Refs: #2122
"""

from __future__ import annotations

import filecmp
import re
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import INIT_WORKSPACE, scaffold

if TYPE_CHECKING:
    from pathlib import Path

DEFAULT_ON = (
    "release",
    "renovate",
    "sync-issues",
    "scanning",
    "gh-templates",
    "skills",
    "worktree",
    "devkit-upgrade",
    "actionlint",
)


def _seeded(tmp_path: Path, name: str, manifest: str) -> Path:
    """A consumer tree whose only file is a ``.vig-os`` with ``manifest``."""
    seed = tmp_path / f"seed-{name}"
    seed.mkdir()
    (seed / ".vig-os").write_text(manifest, encoding="utf-8")
    return seed


def _run(tmp_path: Path, name: str, manifest: str, *, preview: bool = False):
    return scaffold(
        tmp_path,
        seed=_seeded(tmp_path, name, manifest),
        name=name,
        check=False,
        preview=preview,
    )


def _manifest_lines(tree: Path, key: str) -> list[str]:
    lines = (tree / ".vig-os").read_text(encoding="utf-8").splitlines()
    return [ln for ln in lines if ln.startswith(f"{key}=")]


def _tree_diff(a: Path, b: Path) -> list[str]:
    """Relative paths that differ between two trees (presence or content)."""
    diffs: list[str] = []

    def walk(cmp: filecmp.dircmp[str], rel: str) -> None:
        for name in cmp.left_only + cmp.right_only + cmp.diff_files:
            diffs.append(f"{rel}{name}")
        for name, sub in cmp.subdirs.items():
            if name == ".git":
                continue
            walk(sub, f"{rel}{name}/")

    walk(filecmp.dircmp(a, b, ignore=[]), "")
    return sorted(diffs)


def test_enabling_harness_scaffolds_and_changes_only_the_manifest(
    tmp_path: Path,
) -> None:
    """``harness`` is registered (accepted) and ships no paths yet."""
    plain = _run(tmp_path, "plain", "DEVKIT_VERSION=1.0.0\n")
    assert plain.returncode == 0, plain.stderr
    enabled = _run(
        tmp_path, "enabled", "DEVKIT_VERSION=1.0.0\nDEVKIT_FEATURES_ENABLED=harness\n"
    )
    assert enabled.returncode == 0, enabled.stderr
    assert _tree_diff(tmp_path / "plain", tmp_path / "enabled") == [".vig-os"]
    assert _manifest_lines(tmp_path / "enabled", "DEVKIT_FEATURES_ENABLED") == [
        "DEVKIT_FEATURES_ENABLED=harness"
    ]


def test_neither_key_keeps_both_keys_bare(tmp_path: Path) -> None:
    """No key set: the manifest records the empty defaults, nothing else."""
    proc = _run(tmp_path, "neither", "DEVKIT_VERSION=1.0.0\n")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "neither"
    assert _manifest_lines(tree, "DEVKIT_FEATURES_ENABLED") == [
        "DEVKIT_FEATURES_ENABLED="
    ]
    assert _manifest_lines(tree, "DEVKIT_FEATURES_DISABLED") == [
        "DEVKIT_FEATURES_DISABLED="
    ]
    assert "DEVKIT_FEATURES_ENABLED" not in proc.stdout + proc.stderr


def test_manifest_records_the_effective_set_across_upgrades(tmp_path: Path) -> None:
    """Both keys are written back and survive a second ``--force``."""
    first = _run(
        tmp_path,
        "first",
        "DEVKIT_VERSION=1.0.0\n"
        "DEVKIT_FEATURES_DISABLED=renovate, scanning\n"
        "DEVKIT_FEATURES_ENABLED= harness \n",
    )
    assert first.returncode == 0, first.stderr
    second = scaffold(tmp_path, seed=tmp_path / "first", name="second", check=False)
    assert second.returncode == 0, second.stderr
    tree = tmp_path / "second"
    assert _manifest_lines(tree, "DEVKIT_FEATURES_DISABLED") == [
        "DEVKIT_FEATURES_DISABLED=renovate, scanning"
    ]
    assert _manifest_lines(tree, "DEVKIT_FEATURES_ENABLED") == [
        "DEVKIT_FEATURES_ENABLED=harness"
    ]
    assert not (tree / "renovate.json").exists()


def test_preview_reports_the_enabled_set(tmp_path: Path) -> None:
    """``--preview`` names the opted-in groups, like the disabled set."""
    proc = _run(
        tmp_path,
        "preview",
        "DEVKIT_VERSION=1.0.0\nDEVKIT_FEATURES_ENABLED=harness\n",
        preview=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Enabled features (DEVKIT_FEATURES_ENABLED): harness" in proc.stdout


def test_unknown_enabled_name_aborts(tmp_path: Path) -> None:
    proc = _run(tmp_path, "unknown", "DEVKIT_FEATURES_ENABLED=harness,bogus\n")
    assert proc.returncode != 0
    assert "Invalid DEVKIT_FEATURES_ENABLED" in proc.stderr
    assert "bogus" in proc.stderr
    assert "expected a comma-separated subset of: harness" in proc.stderr
    assert not (tmp_path / "unknown" / ".github").exists()


def test_unknown_disabled_name_still_lists_the_default_on_groups(
    tmp_path: Path,
) -> None:
    """The #1284 message is unchanged: it names exactly the opt-out groups."""
    proc = _run(tmp_path, "unknown-off", "DEVKIT_FEATURES_DISABLED=bogus\n")
    assert proc.returncode != 0
    assert (
        "expected a comma-separated subset of: " + ", ".join(DEFAULT_ON)
    ) in proc.stderr


@pytest.mark.parametrize("group", DEFAULT_ON)
def test_default_on_group_in_enabled_aborts(tmp_path: Path, group: str) -> None:
    """A default-on group is already active: ENABLED is the wrong key."""
    proc = _run(tmp_path, f"on-{group}", f"DEVKIT_FEATURES_ENABLED={group}\n")
    assert proc.returncode != 0
    assert (
        f"'{group}' in DEVKIT_FEATURES_ENABLED is a default-on feature group"
    ) in proc.stderr
    assert "DEVKIT_FEATURES_DISABLED" in proc.stderr


def test_default_off_group_in_disabled_aborts(tmp_path: Path) -> None:
    """``harness`` is already inactive: DISABLED is the wrong key."""
    proc = _run(tmp_path, "off-harness", "DEVKIT_FEATURES_DISABLED=harness\n")
    assert proc.returncode != 0
    assert (
        "'harness' in DEVKIT_FEATURES_DISABLED is a default-off feature group"
    ) in proc.stderr
    assert "DEVKIT_FEATURES_ENABLED" in proc.stderr


@pytest.mark.parametrize("group", ["harness", "release"])
def test_group_in_both_keys_aborts(tmp_path: Path, group: str) -> None:
    """Listed in both keys: one of them is the wrong key, so it aborts."""
    proc = _run(
        tmp_path,
        f"both-{group}",
        f"DEVKIT_FEATURES_DISABLED={group}\nDEVKIT_FEATURES_ENABLED={group}\n",
    )
    assert proc.returncode != 0
    assert f"'{group}' in DEVKIT_FEATURES_" in proc.stderr
    assert not (tmp_path / f"both-{group}" / ".github").exists()


def _registry() -> dict[str, str]:
    init = INIT_WORKSPACE.read_text(encoding="utf-8")
    line = re.search(r"^FEATURE_GROUPS=\((.*)\)$", init, re.MULTILINE)
    assert line, "init-workspace.sh must carry one FEATURE_GROUPS=(...) line"
    return dict(entry.split(":") for entry in line.group(1).split())


def test_registry_defaults() -> None:
    """The nine existing groups are default-on; ``harness`` is default-off."""
    assert _registry() == {**dict.fromkeys(DEFAULT_ON, "on"), "harness": "off"}


def test_every_hook_row_group_is_registered() -> None:
    """A typo in an ``inserted_hook_blocks`` group would never be active.

    ``insert_missing_hook_blocks`` skips a row whose group is not active, and an
    unregistered name is never active, so a misspelt group would silently stop
    the hook from ever being inserted.
    """
    init = INIT_WORKSPACE.read_text(encoding="utf-8")
    body = init.split("inserted_hook_blocks() {", 1)[1].split("\n}\n", 1)[0]
    rows = re.findall(r"^\s*printf '%s\\n' '([^']*)'", body, re.MULTILINE)
    assert rows, "no inserted_hook_blocks rows found"
    groups = [row.split()[2] for row in rows if len(row.split()) == 3]
    assert groups, "expected at least one grouped hook row"
    registry = _registry()
    for group in groups:
        assert group in registry, f"hook row names unregistered group {group!r}"
