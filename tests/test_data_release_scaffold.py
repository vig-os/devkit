"""Scaffold-time tests for the data release lane (#1754).

The lane is opt-IN via DEVKIT_DATA_RELEASE=true, independent of
DEVKIT_FEATURES_DISABLED. Its three workflows are a parallel feature group
(``data-release``) and ship only when the opt-in is set.

Assertions pinned here:

- the resolve-toolchain allowlist recognises the four new keys
- a default .vig-os (opt-in off) does NOT ship the lane workflows
- DEVKIT_DATA_RELEASE=true ships all three; the mirror is preserved on upgrade
- data-release opt-in is independent of DEVKIT_FEATURES_DISABLED=release
- scaffold-time validation: empty / colliding prefix refuses loudly;
  missing version source refuses loudly

Refs: #1754
"""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import (
    INIT_WORKSPACE,
    RESOLVE_ACTION,
    WORKSPACE,
    exec_resolve_toolchain,
    load_workflow,
    scaffold,
    scaffold_tree,
)

if TYPE_CHECKING:
    from pathlib import Path

DATA_WORKFLOWS = (
    ".github/workflows/data-release.yml",
    ".github/workflows/data-release-reconcile.yml",
    ".github/workflows/data-release-mirror.yml",
)


def _vig_os(
    *,
    data_release: str | None = None,
    data_prefix: str | None = None,
    data_source: str | None = None,
    data_pubkey: str | None = None,
    tag_prefix: str | None = None,
    features_disabled: str | None = None,
    mode: str = "both",
    version: str = "1.19.2",
) -> str:
    lines = [f"DEVKIT_VERSION={version}", f"DEVKIT_MODE={mode}"]
    if tag_prefix is not None:
        lines.append(f"DEVKIT_TAG_PREFIX={tag_prefix}")
    if features_disabled is not None:
        lines.append(f"DEVKIT_FEATURES_DISABLED={features_disabled}")
    if data_release is not None:
        lines.append(f"DEVKIT_DATA_RELEASE={data_release}")
    if data_prefix is not None:
        lines.append(f"DEVKIT_DATA_TAG_PREFIX={data_prefix}")
    if data_source is not None:
        lines.append(f"DEVKIT_DATA_VERSION_SOURCE={data_source}")
    if data_pubkey is not None:
        lines.append(f"DEVKIT_DATA_PUBKEY={data_pubkey}")
    return "\n".join(lines) + "\n"


# ── Allowlist in resolve-toolchain ──────────────────────────────────────────


@pytest.mark.parametrize(
    "key",
    [
        "DEVKIT_DATA_TAG_PREFIX",
        "DEVKIT_DATA_VERSION_SOURCE",
        "DEVKIT_DATA_PUBKEY",
    ],
)
def test_resolve_toolchain_allowlist_recognises_key(key: str) -> None:
    """The action's `case $line in` allowlist and `case $key in` both include the key."""
    text = RESOLVE_ACTION.read_text(encoding="utf-8")
    assert f"{key}=*" in text, f"resolve-toolchain allowlist missing {key}=*"
    assert f"{key})" in text, f"resolve-toolchain key dispatch missing {key})"


def test_resolve_toolchain_declares_data_outputs() -> None:
    """outputs: declares data-tag-prefix / data-version-source / data-pubkey."""
    action = load_workflow(RESOLVE_ACTION)
    out = action.get("outputs") or {}
    for name in ("data-tag-prefix", "data-version-source", "data-pubkey"):
        assert name in out, f"outputs: missing {name}"


def test_resolve_toolchain_defaults_match_adr(tmp_path: Path) -> None:
    """A minimal manifest emits the ADR defaults for the data keys."""
    proc, outputs = exec_resolve_toolchain(
        tmp_path, "DEVKIT_VERSION=1.19.2\nDEVKIT_MODE=both\n"
    )
    assert proc.returncode == 0, proc.stderr
    assert outputs.get("data-tag-prefix") == "data-"
    assert outputs.get("data-pubkey") == "docs/security/data-signing-key.pub"
    assert outputs.get("data-version-source") == ""


def test_resolve_toolchain_echoes_data_source_when_set(tmp_path: Path) -> None:
    proc, outputs = exec_resolve_toolchain(
        tmp_path,
        _vig_os(
            data_release="true",
            data_source="data/catalog.json#/data_version",
            data_prefix="data-",
        ),
    )
    assert proc.returncode == 0, proc.stderr
    assert outputs.get("data-version-source") == "data/catalog.json#/data_version"


# ── .vig-os template contains the four keys ─────────────────────────────────


def test_vig_os_template_declares_all_four_keys() -> None:
    template = (WORKSPACE / ".vig-os").read_text(encoding="utf-8")
    for key in (
        "DEVKIT_DATA_RELEASE=",
        "DEVKIT_DATA_TAG_PREFIX=",
        "DEVKIT_DATA_VERSION_SOURCE=",
        "DEVKIT_DATA_PUBKEY=",
    ):
        assert key in template, f".vig-os template missing {key}"


# ── Opt-in off: no data workflows are shipped ────────────────────────────────


def test_scaffold_off_by_default_ships_no_data_workflows(tmp_path: Path) -> None:
    """Default .vig-os (DEVKIT_DATA_RELEASE empty) ships no data-release files."""
    tree = scaffold_tree(tmp_path)
    for rel in DATA_WORKFLOWS:
        assert not (tree / rel).exists(), (
            f"{rel} shipped although DEVKIT_DATA_RELEASE is off"
        )


# ── Opt-in on: all three workflows ship ──────────────────────────────────────


def _seed_on(tmp_path: Path) -> Path:
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(
        _vig_os(
            data_release="true",
            data_source="data/catalog.json#/data_version",
        ),
        encoding="utf-8",
    )
    return seed


def test_scaffold_opt_in_ships_all_three_workflows(tmp_path: Path) -> None:
    seed = _seed_on(tmp_path)
    proc = scaffold(tmp_path, seed=seed, name="on")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "on"
    for rel in DATA_WORKFLOWS:
        assert (tree / rel).is_file(), f"{rel} did not ship"


def test_scaffold_opt_in_writes_back_the_opt_in(tmp_path: Path) -> None:
    """A round-trip --force upgrade preserves DEVKIT_DATA_RELEASE=true."""
    seed = _seed_on(tmp_path)
    proc = scaffold(tmp_path, seed=seed, name="roundtrip")
    assert proc.returncode == 0, proc.stderr
    manifest = (tmp_path / "roundtrip" / ".vig-os").read_text(encoding="utf-8")
    assert "DEVKIT_DATA_RELEASE=true" in manifest


def test_scaffold_opt_in_independent_of_features_disabled_release(
    tmp_path: Path,
) -> None:
    """DEVKIT_FEATURES_DISABLED=release does not strip data-release (ADR §1)."""
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(
        _vig_os(
            data_release="true",
            data_source="data/catalog.json#/data_version",
            features_disabled="release",
        ),
        encoding="utf-8",
    )
    proc = scaffold(tmp_path, seed=seed, name="split")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "split"
    # Code release train pruned ...
    assert not (tree / ".github/workflows/release.yml").exists()
    # ... but the data lane survives.
    for rel in DATA_WORKFLOWS:
        assert (tree / rel).is_file(), (
            f"{rel} pruned by FEATURES_DISABLED=release — data-release is its "
            "own feature group (ADR §1)"
        )


def test_mirror_file_is_preserved_on_upgrade(tmp_path: Path) -> None:
    """The mirror seam is preserved when a consumer has customised it."""
    seed = _seed_on(tmp_path)
    proc = scaffold(tmp_path, seed=seed, name="first")
    assert proc.returncode == 0, proc.stderr
    tree = tmp_path / "first"
    mirror = tree / ".github/workflows/data-release-mirror.yml"
    assert mirror.is_file()
    custom = "# CONSUMER-CUSTOMISED MIRROR\n"
    mirror.write_text(custom, encoding="utf-8")

    # Re-run against the same tree in-place (upgrade).
    stub = tmp_path / "stub-bin"
    stub.mkdir(exist_ok=True)
    just_stub = stub / "just"
    just_stub.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    just_stub.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",
        "TEMPLATE_DIR": str(WORKSPACE),
        "WORKSPACE_DIR": str(tree),
        "SHORT_NAME": "testproj",
        "GITHUB_REPOSITORY": "test/repo",
    }
    args = [
        "bash",
        str(INIT_WORKSPACE),
        "--force",
        "--no-prompts",
        "--mode",
        "both",
    ]
    proc2 = subprocess.run(args, env=env, capture_output=True, text=True, check=False)
    assert proc2.returncode == 0, proc2.stderr
    assert mirror.read_text(encoding="utf-8") == custom, (
        "data-release-mirror.yml must be in PRESERVE_FILES (seeded, never regenerated)"
    )


# ── Scaffold-time validation ────────────────────────────────────────────────


def test_explicit_empty_data_prefix_is_refused(tmp_path: Path) -> None:
    """An explicit ``DEVKIT_DATA_TAG_PREFIX=`` (empty) is refused (J3).

    An empty prefix would route every unprefixed tag through the data lane's
    classifier. The `empty` and `unset` cases were conflated before: the
    scaffold now rejects explicit emptiness and asks the consumer to delete
    the key for the default `data-`.
    """
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(
        _vig_os(
            data_release="true",
            data_prefix="",
            data_source="data/catalog.json#/data_version",
        ),
        encoding="utf-8",
    )
    proc = scaffold(tmp_path, seed=seed, name="empty-prefix", check=False)
    assert proc.returncode != 0, "explicit DEVKIT_DATA_TAG_PREFIX= must be refused (J3)"
    assert "DEVKIT_DATA_TAG_PREFIX" in proc.stderr


def test_data_prefix_collision_with_code_prefix_is_refused(tmp_path: Path) -> None:
    """DEVKIT_DATA_TAG_PREFIX must not equal DEVKIT_TAG_PREFIX (ADR §1)."""
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(
        _vig_os(
            data_release="true",
            tag_prefix="v",
            data_prefix="v",
            data_source="data/catalog.json#/data_version",
        ),
        encoding="utf-8",
    )
    proc = scaffold(tmp_path, seed=seed, name="collision", check=False)
    assert proc.returncode != 0, (
        "a shared prefix would route data tags through the code train"
    )
    assert "DEVKIT_DATA_TAG_PREFIX" in proc.stderr


def test_data_prefix_as_prefix_of_code_prefix_is_refused(tmp_path: Path) -> None:
    """Prefix-of-prefix is refused (J3): code `v` + data `v2` collide.

    A code tag ``v2026.12.0`` starts with BOTH `v` and `v2`, so the data
    lane's substring classifier would match it; symmetrically, code ``v``
    is a prefix of data ``v2`` so the code-publish guard misclassifies it.
    """
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(
        _vig_os(
            data_release="true",
            tag_prefix="v",
            data_prefix="v2",
            data_source="data/catalog.json#/data_version",
        ),
        encoding="utf-8",
    )
    proc = scaffold(tmp_path, seed=seed, name="prefix-of-prefix", check=False)
    assert proc.returncode != 0, (
        "data prefix that shares a string prefix with the code prefix must "
        "be refused (J3 prefix-of-prefix)"
    )
    assert "prefix" in proc.stderr.lower()


def test_missing_data_version_source_is_refused(tmp_path: Path) -> None:
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(
        _vig_os(data_release="true"),
        encoding="utf-8",
    )
    proc = scaffold(tmp_path, seed=seed, name="missing-source", check=False)
    assert proc.returncode != 0
    assert "DEVKIT_DATA_VERSION_SOURCE" in proc.stderr


def test_invalid_data_release_value_is_refused(tmp_path: Path) -> None:
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / ".vig-os").write_text(
        _vig_os(data_release="maybe"),
        encoding="utf-8",
    )
    proc = scaffold(tmp_path, seed=seed, name="bad-flag", check=False)
    assert proc.returncode != 0
    assert "DEVKIT_DATA_RELEASE" in proc.stderr


# ── just recipes ────────────────────────────────────────────────────────────


def test_devkit_data_release_block_shipped_when_on(tmp_path: Path) -> None:
    seed = _seed_on(tmp_path)
    proc = scaffold(tmp_path, seed=seed, name="recipes-on")
    assert proc.returncode == 0, proc.stderr
    jg = (tmp_path / "recipes-on" / ".devcontainer" / "justfile.gh").read_text(
        encoding="utf-8"
    )
    assert "# >>> devkit:data-release" in jg
    assert "data-bump" in jg
    assert "data-release-status" in jg
    assert "data-pack" in jg


def test_devkit_data_release_block_excised_when_off(tmp_path: Path) -> None:
    tree = scaffold_tree(tmp_path, name="recipes-off")
    jg = (tree / ".devcontainer" / "justfile.gh").read_text(encoding="utf-8")
    assert "# >>> devkit:data-release" not in jg, (
        "the data-release recipe block must be excised when the lane is off"
    )
