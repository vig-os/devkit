"""Reconciling a preserved ``.pre-commit-config.yaml`` on upgrade (#1654).

A preserved hook config (#878) keeps the consumer's ``exclude:`` patterns and,
by the same token, blocks every kind of template evolution. Two divergences
result, and neither self-heals:

**Case 1 — a retired block that breaks.** The pre-#1170 ``pymarkdown`` hook is
``language: python``, so ``prek`` builds its venv on its own base interpreter
while the flake toolchain's ``pymarkdownlnt`` targets
``default_language_version``. The C-extension import then fails and breaks
``just precommit``, markdown commits **and** the ``devkit-upgrade.yml`` commit
step — which runs in the project shell with the hooks live, so those repos never
reach a PR where #1652's warning could be read. The fold replaces the block, and
gates on a **byte-identical** match against the historical template text: that
is the only evidence that the bytes being overwritten are devkit's own output
and not the consumer's.

**Case 2 — a hook the consumer never received.** ``actionlint`` (#1660) reaches
new scaffolds only; existing repos lint their workflows with nothing. Absence is
ambiguous, so the insert mirrors ``retired_prune_paths()`` (#1348): insert only
when ``PREVIOUS_PIN`` predates the release that started shipping the hook — the
tree was generated before the hook existed, so its absence cannot be a decision.
A repo at or past that release has seen the hook and is left alone, which also
makes a hand-deletion durable (the #1651 defect). ``DEVKIT_FEATURES_DISABLED``
is the declarative opt-out and is honoured before anything is written.

Refs: #1654
"""

from __future__ import annotations

import difflib
import os
import subprocess
from typing import TYPE_CHECKING

import pytest

from tests.workflow_scaffold import INIT_WORKSPACE, WORKSPACE, scaffold

if TYPE_CHECKING:
    from pathlib import Path

# The `jackdewinter/pymarkdown` block byte-for-byte as the template shipped it
# from 0.3.0 through 1.3.x — the shape every realistically-pinned consumer
# received, and the only one the fold accepts.
RETIRED_PYMARKDOWN_BLOCK = r"""  - repo: https://github.com/jackdewinter/pymarkdown
    rev: f93643d339dfee2a1022e7b05e8b5a281bfac553  # v0.9.23
    hooks:
      - id: pymarkdown
        name: pymarkdown
        args: ["-c", ".pymarkdown", "fix"]
        exclude: ^(README\.md|CONTRIBUTE\.md|TESTING\.md)
"""

# The release that first ships the `actionlint` hook to consumers (#1660).
ACTIONLINT_SINCE = "1.16.0"

# The release that first ships the composite-action shellcheck hook (#1704,
# scaffolded by #1718) to consumers. `dev` carries two `feat` commits since
# 1.16.0 and no breaking change, so the next train is 1.17.0 by construction.
COMPOSITE_SINCE = "1.17.0"

# That hook belongs to no feature group, so its row in `inserted_hook_blocks()`
# is two fields wide — `read -r ver hook feat` leaves `feat` empty and the
# opt-out gate never fires.
COMPOSITE_HOOK = "shellcheck-composite-actions"

# A consumer config with the consumer's own global exclude, their own
# `shellcheck` exception, a hand-written comment, and the retired block.
_CONSUMER_HEAD = r"""# SENTINEL-1654 consumer hook config
exclude: ^docs/generated/

default_language_version:
  python: python3.14

repos:
  - repo: local
    hooks:
      - id: shellcheck
        name: shellcheck
        entry: shellcheck
        language: system
        types: [shell]
        args: ["-x"]
        exclude: (^|/)\.envrc$|^vendor/

  # Markdown Linting (excludes auto-generated docs)
"""

_CONSUMER_TAIL = r"""
  - repo: local
    hooks:
      - id: typos
        name: typos (source typo checker)
        entry: typos --force-exclude
        language: system
        stages: [pre-commit]
"""


def _seed(
    tmp_path: Path,
    *,
    block: str = RETIRED_PYMARKDOWN_BLOCK,
    manifest: str | None = None,
    name: str = "seed",
) -> Path:
    """A consumer tree whose preserved hook config carries ``block``."""
    seed = tmp_path / name
    seed.mkdir()
    (seed / ".pre-commit-config.yaml").write_text(
        _CONSUMER_HEAD + block + _CONSUMER_TAIL, encoding="utf-8"
    )
    if manifest is not None:
        (seed / ".vig-os").write_text(manifest, encoding="utf-8")
    return seed


def _upgrade(
    tmp_path: Path, seed: Path, *, name: str, preview: bool = False
) -> subprocess.CompletedProcess[str]:
    proc = scaffold(tmp_path, seed=seed, name=name, check=False, preview=preview)
    assert proc.returncode == 0, proc.stderr
    return proc


def _config(tmp_path: Path, name: str) -> str:
    return (tmp_path / name / ".pre-commit-config.yaml").read_text(encoding="utf-8")


def _line_diff(before: str, after: str) -> tuple[list[str], list[str]]:
    """The non-blank lines added and removed between two revisions of a file."""
    diff = list(difflib.ndiff(before.splitlines(), after.splitlines()))
    added = [line[2:] for line in diff if line.startswith("+ ") and line[2:].strip()]
    removed = [line[2:] for line in diff if line.startswith("- ") and line[2:].strip()]
    return added, removed


def _template_config() -> str:
    return (WORKSPACE / ".pre-commit-config.yaml").read_text(encoding="utf-8")


def _template_span(start_marker: str, end_marker: str) -> str:
    """Template text from the line carrying ``start_marker`` through ``end_marker``.

    Whole lines, inclusive, byte-exact — what a consumer copy of a block has to
    match. Stronger than "every added line appears somewhere in the template": it
    pins contiguity and order too, so a block that lost a line in the middle (or
    its prose comment at the top) fails.
    """
    text = _template_config()
    start = text.rindex("\n", 0, text.index(start_marker)) + 1
    end = text.index("\n", text.index(end_marker, start)) + 1
    return text[start:end]


def _hook_order(text: str) -> list[str]:
    """The hook ids of a config, in file order."""
    return [
        line.split("- id:", 1)[1].strip()
        for line in text.splitlines()
        if line.strip().startswith("- id:")
    ]


# ── the tables are the knowledge; pin them structurally ───────────────────────


def test_the_retired_block_table_carries_the_verbatim_historical_text() -> None:
    """The fold's evidence is the exact bytes, so the script must carry them.

    A silent edit of the heredoc (a re-indent, a "tidied" ``rev:``) would stop
    the fold matching the very repos it exists for, with no test failing.
    """
    init = INIT_WORKSPACE.read_text(encoding="utf-8")
    assert "retired_hook_blocks()" in init
    assert RETIRED_PYMARKDOWN_BLOCK in init


def test_the_insert_table_declares_the_release_that_first_ships_each_hook() -> None:
    """Case 2's version gate reads a ``<version> <hook> <feature>`` manifest."""
    init = INIT_WORKSPACE.read_text(encoding="utf-8")
    assert "inserted_hook_blocks()" in init
    actionlint_row = f"{ACTIONLINT_SINCE} actionlint actionlint"
    assert actionlint_row in init
    # The quotes pin the composite row at TWO fields: no feature group, so the
    # third field is absent rather than empty-and-present.
    composite_row = f"'{COMPOSITE_SINCE} {COMPOSITE_HOOK}'"
    assert composite_row in init
    # Row order is position, not delivery: since #1725 the composite row is
    # delivered whichever predecessor the file carries, but meeting the actionlint
    # row first is what makes a tree missing BOTH end up template-faithful — the
    # composite block anchors on what that row just inserted instead of on
    # `shellcheck`, one entry earlier.
    assert init.index(actionlint_row) < init.index(composite_row)


# ── Case 1: fold a retired block ──────────────────────────────────────────────


def test_a_byte_exact_retired_block_is_folded(tmp_path: Path) -> None:
    """The pre-#1170 block becomes the template's ``language: system`` hook."""
    proc = _upgrade(tmp_path, _seed(tmp_path), name="fold")
    text = _config(tmp_path, "fold")

    assert "jackdewinter" not in text
    assert "entry: pymarkdown" in text
    assert "language: system" in text
    assert "types: [markdown]" in text
    # The fold announces itself on the machine channel #1652 opened.
    assert "preserved-hook-fold: pymarkdown-pre-1170 in .pre-commit-config.yaml" in (
        proc.stdout
    )
    # ... and stops claiming the consumer must hand-fold what was just folded.
    assert "preserved-hook-drift:" not in proc.stdout


def test_the_fold_touches_nothing_but_the_retired_block(tmp_path: Path) -> None:
    """Their global exclude, their hook exceptions, their comments all survive."""
    _upgrade(tmp_path, _seed(tmp_path), name="surgical")
    text = _config(tmp_path, "surgical")

    assert "# SENTINEL-1654 consumer hook config" in text
    assert "exclude: ^docs/generated/" in text
    assert r"exclude: (^|/)\.envrc$|^vendor/" in text
    assert "# Markdown Linting (excludes auto-generated docs)" in text
    # Ordering is preserved: the replacement lands where the retired block was.
    assert _hook_order(text) == ["shellcheck", "pymarkdown", "typos"]


def test_the_folded_block_carries_the_template_comment(tmp_path: Path) -> None:
    """The fold reads the same block the insert writes, comment included (#1725).

    ``template_hook_block`` is shared, so teaching the structural extraction to
    carry the prose above an entry reaches Case 1 too: the replacement arrives with
    the template's rationale, which is the point — the consumer is being handed a
    hook whose form changed under them. Their OWN comment above the retired block
    is theirs and survives, so the two comment blocks stack. Pinned rather than
    tolerated: this shape is what a consumer reviews in their adoption PR, and a
    later change to either half should have to say so here.
    """
    _upgrade(tmp_path, _seed(tmp_path), name="fold-rationale")
    text = _config(tmp_path, "fold-rationale")

    # The template's prose-plus-entry, byte-exact and contiguous.
    assert (
        _template_span(
            "# Markdown linting (pymarkdown from the flake", "exclude: ^(README"
        )
        in text
    )
    # Directly under the consumer's own comment, which the fold never touched.
    assert (
        "  # Markdown Linting (excludes auto-generated docs)\n"
        "  # Markdown linting (pymarkdown from the flake toolchain"
    ) in text


def test_a_customized_retired_block_is_never_rewritten(tmp_path: Path) -> None:
    """One edited byte and the fold declines — the #1652 warning stands.

    Observed in the field: a consumer added their own vendored-doc paths to the
    block's ``exclude:``. Folding it would have deleted that exception list, so
    "provably devkit's own output" has to mean every byte.
    """
    customized = RETIRED_PYMARKDOWN_BLOCK.replace(
        r"exclude: ^(README\.md|CONTRIBUTE\.md|TESTING\.md)",
        r"exclude: ^(README\.md|CONTRIBUTE\.md|TESTING\.md|docs/vendor/.*\.md)",
    )
    proc = _upgrade(tmp_path, _seed(tmp_path, block=customized), name="custom")
    text = _config(tmp_path, "custom")

    assert "jackdewinter" in text
    assert r"docs/vendor/.*\.md" in text
    assert "preserved-hook-fold:" not in proc.stdout
    assert "preserved-hook-drift: pymarkdown-pre-1170" in proc.stdout


def test_a_renovate_bumped_rev_falls_through_to_the_warning(tmp_path: Path) -> None:
    """Deliberate under-folding: no heuristic decides whose bytes those are."""
    bumped = RETIRED_PYMARKDOWN_BLOCK.replace(
        "rev: f93643d339dfee2a1022e7b05e8b5a281bfac553  # v0.9.23",
        "rev: 8f8c2f2b0a6b4b0d9d3f6a1a0c4e2d7b9e5a1c3d  # v0.9.29",
    )
    proc = _upgrade(tmp_path, _seed(tmp_path, block=bumped), name="bumped")

    assert "jackdewinter" in _config(tmp_path, "bumped")
    assert "preserved-hook-fold:" not in proc.stdout
    assert "preserved-hook-drift: pymarkdown-pre-1170" in proc.stdout


def test_the_fold_is_idempotent(tmp_path: Path) -> None:
    """A second upgrade finds nothing to fold and says nothing."""
    seed = _seed(tmp_path)
    _upgrade(tmp_path, seed, name="twice")
    first = _config(tmp_path, "twice")
    again = scaffold(tmp_path, name="twice", check=False)
    assert again.returncode == 0, again.stderr

    assert _config(tmp_path, "twice") == first
    assert "preserved-hook-fold:" not in again.stdout


def test_the_fold_marker_rides_stdout_and_the_prose_is_reviewable(
    tmp_path: Path,
) -> None:
    """``devkit-upgrade.yml`` greps the tee'd stdout, so the marker must be there."""
    proc = _upgrade(tmp_path, _seed(tmp_path), name="channel")

    assert "preserved-hook-fold:" in proc.stdout
    assert "preserved-hook-fold:" not in proc.stderr


# ── Case 2: insert a hook the consumer never received ─────────────────────────


def _insert_seed(tmp_path: Path, manifest: str, name: str = "seed") -> Path:
    """A consumer tree with neither inserted hook and no retired block."""
    seed = tmp_path / name
    seed.mkdir()
    (seed / ".pre-commit-config.yaml").write_text(
        _CONSUMER_HEAD.replace(
            "  # Markdown Linting (excludes auto-generated docs)\n", ""
        )
        + _CONSUMER_TAIL.lstrip("\n"),
        encoding="utf-8",
    )
    (seed / ".vig-os").write_text(manifest, encoding="utf-8")
    return seed


def test_a_pin_predating_the_release_receives_the_hook(tmp_path: Path) -> None:
    """The tree was generated before the hook existed: absence is not a choice."""
    seed = _insert_seed(tmp_path, "DEVKIT_VERSION=1.15.1\n")
    proc = _upgrade(tmp_path, seed, name="insert")
    text = _config(tmp_path, "insert")

    assert "- id: actionlint" in text
    assert "entry: actionlint" in text
    assert "preserved-hook-insert: actionlint in .pre-commit-config.yaml" in proc.stdout


def test_the_hook_lands_at_its_template_position(tmp_path: Path) -> None:
    """After its template neighbour, never appended — hook order is observable.

    A pre-1.16.0 tree lacks BOTH inserted hooks and receives them in one pass,
    in template order: the composite block anchors on ``actionlint``, which this
    same pass inserts a row earlier. That is the ordering the table's row
    sequence protects.
    """
    seed = _insert_seed(tmp_path, "DEVKIT_VERSION=1.15.1\n")
    _upgrade(tmp_path, seed, name="position")

    assert _hook_order(_config(tmp_path, "position")) == [
        "shellcheck",
        "actionlint",
        COMPOSITE_HOOK,
        "typos",
    ]


def test_the_inserted_block_keeps_its_opt_out_sentinels(tmp_path: Path) -> None:
    """Without them a later ``DEVKIT_FEATURES_DISABLED=actionlint`` cannot excise.

    ``render_actionlint_optout`` (#1660) deletes the sentinel range; a block
    inserted without sentinels would silently outlive the opt-out.
    """
    seed = _insert_seed(tmp_path, "DEVKIT_VERSION=1.15.1\n")
    _upgrade(tmp_path, seed, name="sentinels")
    text = _config(tmp_path, "sentinels")

    assert "# >>> devkit:actionlint" in text
    assert "# <<< devkit:actionlint" in text


def test_the_insert_touches_nothing_else(tmp_path: Path) -> None:
    """The consumer's excludes and comments survive the insert too."""
    seed = _insert_seed(tmp_path, "DEVKIT_VERSION=1.15.1\n")
    _upgrade(tmp_path, seed, name="insert-surgical")
    text = _config(tmp_path, "insert-surgical")

    assert "# SENTINEL-1654 consumer hook config" in text
    assert "exclude: ^docs/generated/" in text
    assert r"exclude: (^|/)\.envrc$|^vendor/" in text


def test_a_pin_at_the_release_is_left_alone(tmp_path: Path) -> None:
    """The repo has seen the hook, so its absence is a decision — durable.

    Per row: the same tree is below the composite release and receives THAT hook
    (anchored on ``shellcheck``, the nearest predecessor it carries — #1725), so
    the durability claim is about the actionlint row alone.
    """
    seed = _insert_seed(tmp_path, f"DEVKIT_VERSION={ACTIONLINT_SINCE}\n")
    proc = _upgrade(tmp_path, seed, name="seen")

    assert "- id: actionlint" not in _config(tmp_path, "seen")
    assert "preserved-hook-insert: actionlint" not in proc.stdout


def test_no_pin_means_no_evidence_and_no_insert(tmp_path: Path) -> None:
    """Mirrors ``retired_prune_paths()``: no provenance, no write."""
    seed = tmp_path / "nopin"
    seed.mkdir()
    (seed / ".pre-commit-config.yaml").write_text(
        _CONSUMER_HEAD.replace(
            "  # Markdown Linting (excludes auto-generated docs)\n", ""
        )
        + _CONSUMER_TAIL.lstrip("\n"),
        encoding="utf-8",
    )
    proc = _upgrade(tmp_path, seed, name="nopin-ws")

    assert "- id: actionlint" not in _config(tmp_path, "nopin-ws")
    assert "preserved-hook-insert:" not in proc.stdout


def test_the_feature_opt_out_is_honoured(tmp_path: Path) -> None:
    """``DEVKIT_FEATURES_DISABLED`` is the durable "no" the insert must obey.

    Scoped to the hook that carries the group: the opt-out speaks for
    ``actionlint``'s own block and for nothing that merely sits after it (#1725).
    """
    seed = _insert_seed(
        tmp_path, "DEVKIT_VERSION=1.15.1\nDEVKIT_FEATURES_DISABLED=actionlint\n"
    )
    proc = _upgrade(tmp_path, seed, name="optout")

    assert "- id: actionlint" not in _config(tmp_path, "optout")
    assert "preserved-hook-insert: actionlint" not in proc.stdout


def test_an_existing_hook_is_never_duplicated(tmp_path: Path) -> None:
    """Also what makes an rc -> final upgrade a no-op."""
    seed = _insert_seed(tmp_path, "DEVKIT_VERSION=1.15.1\n", name="dup-seed")
    config = seed / ".pre-commit-config.yaml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + "\n  - repo: local\n    hooks:\n      - id: actionlint\n"
        + "        name: my own actionlint\n        entry: actionlint\n"
        + "        language: system\n        pass_filenames: false\n",
        encoding="utf-8",
    )
    proc = _upgrade(tmp_path, seed, name="dup")
    text = _config(tmp_path, "dup")

    assert text.count("- id: actionlint") == 1
    assert "name: my own actionlint" in text
    assert "preserved-hook-insert: actionlint" not in proc.stdout


def test_a_missing_anchor_skips_the_insert_rather_than_guessing(
    tmp_path: Path,
) -> None:
    """A file carrying NOT ONE template predecessor has no defensible position.

    The fallback (#1725) walks every hook the template places before the new one,
    so the warning is reached only when the consumer's file has none of them —
    here a config whose single hook (``typos``) the template places *after* both
    inserted hooks. Nothing is written, and the #878 template diff is the
    fallback the warning points at.
    """
    seed = tmp_path / "anchorless"
    seed.mkdir()
    (seed / ".pre-commit-config.yaml").write_text(
        "# SENTINEL-1654 anchorless config\nrepos:\n" + _CONSUMER_TAIL.lstrip("\n"),
        encoding="utf-8",
    )
    (seed / ".vig-os").write_text("DEVKIT_VERSION=1.15.1\n", encoding="utf-8")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    proc = _upgrade(tmp_path, seed, name="anchorless-ws")

    assert _config(tmp_path, "anchorless-ws") == before
    assert "- id: actionlint" not in _config(tmp_path, "anchorless-ws")
    assert f"- id: {COMPOSITE_HOOK}" not in _config(tmp_path, "anchorless-ws")
    assert "preserved-hook-insert:" not in proc.stdout
    assert "anchor" in proc.stderr


def test_a_disabled_anchor_does_not_block_the_hook_after_it(tmp_path: Path) -> None:
    """One hook's opt-out may not withhold an unrelated later one (#1725).

    A consumer pinned below the composite release with ``actionlint`` disabled
    carries no actionlint block, so the single-anchor design skipped the composite
    insert — with a warning, on every upgrade, forever — while a FRESH scaffold
    with the same opt-out does ship the composite hook (it sits outside the
    sentinels the excision takes). The walk falls back through the template's
    predecessors to the first one the file carries, ``shellcheck``, and the
    composite block lands after that entry.
    """
    seed = _insert_seed(
        tmp_path,
        f"DEVKIT_VERSION={ACTIONLINT_SINCE}\nDEVKIT_FEATURES_DISABLED=actionlint\n",
    )
    proc = _upgrade(tmp_path, seed, name="fallback")
    text = _config(tmp_path, "fallback")

    assert _hook_order(text) == ["shellcheck", COMPOSITE_HOOK, "typos"]
    assert "- id: actionlint" not in text
    assert (
        f"preserved-hook-insert: {COMPOSITE_HOOK} in .pre-commit-config.yaml"
        in proc.stdout
    )
    # The skip read as a defect; a satisfied fallback has nothing to report.
    assert "anchor" not in proc.stderr


# ── Case 2, second row: the composite-action shellcheck hook (#1717) ──────────
# The 1.16.0 shape: the consumer took #1660's actionlint block and never saw the
# composite one, which #1718 added to the template afterwards.


def _composite_seed(tmp_path: Path, manifest: str, name: str = "seed") -> Path:
    """A 1.16.0-shape consumer: ``actionlint`` landed, the composite hook never did."""
    lines = _template_config().splitlines(keepends=True)
    start = next(i for i, ln in enumerate(lines) if "# >>> devkit:actionlint" in ln)
    end = next(i for i, ln in enumerate(lines) if "# <<< devkit:actionlint" in ln)

    seed = tmp_path / name
    seed.mkdir()
    (seed / ".pre-commit-config.yaml").write_text(
        _CONSUMER_HEAD.replace(
            "  # Markdown Linting (excludes auto-generated docs)\n", ""
        )
        + "".join(lines[start : end + 1])
        + "\n"
        + _CONSUMER_TAIL.lstrip("\n"),
        encoding="utf-8",
    )
    (seed / ".vig-os").write_text(manifest, encoding="utf-8")
    return seed


def test_a_pin_predating_the_composite_release_receives_the_hook(
    tmp_path: Path,
) -> None:
    """A 1.16.0 tree lints workflows and leaves composite actions unlinted."""
    seed = _composite_seed(tmp_path, f"DEVKIT_VERSION={ACTIONLINT_SINCE}\n")
    proc = _upgrade(tmp_path, seed, name="composite")
    text = _config(tmp_path, "composite")

    assert f"- id: {COMPOSITE_HOOK}" in text
    assert f"entry: uv run {COMPOSITE_HOOK}" in text
    assert (
        f"preserved-hook-insert: {COMPOSITE_HOOK} in .pre-commit-config.yaml"
        in proc.stdout
    )
    # Its template position is right after the actionlint block the tree already
    # carries — never appended.
    assert _hook_order(text) == ["shellcheck", "actionlint", COMPOSITE_HOOK, "typos"]
    # The actionlint hook they already have is seen, so that row stays quiet.
    assert "preserved-hook-insert: actionlint" not in proc.stdout


def test_the_inserted_block_carries_the_template_comment_above_it(
    tmp_path: Path,
) -> None:
    """The rationale is part of the block, not decoration around it (#1725).

    An un-sentinelled entry was extracted from its ``- repo:`` line down, so the
    prose above it — why the hook exists, and what it deliberately does NOT cover
    — stayed behind in the template and every consumer copy read as an unexplained
    ``uv run`` invocation. ``actionlint`` keeps its own comment only because the
    opt-out sentinels happen to bracket it, which is a coincidence of that hook
    being feature-gated, not a property of the extraction.
    """
    seed = _composite_seed(tmp_path, f"DEVKIT_VERSION={ACTIONLINT_SINCE}\n")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    _upgrade(tmp_path, seed, name="composite-rationale")

    text = _config(tmp_path, "composite-rationale")
    block = _template_span("# Composite-action shell linting", "pass_filenames: true")

    # Prose and entry together, byte-exact and contiguous, in the consumer's file.
    assert block in text
    added, removed = _line_diff(before, text)
    assert removed == []
    assert all(line in _template_config() for line in added)


def test_a_sentinelled_block_still_starts_at_its_opening_sentinel(
    tmp_path: Path,
) -> None:
    """The comment sweep may not change what a sentinel range already covers.

    ``actionlint``'s range is its sentinels, comment included, and it must stay
    exactly that: the opening ``# >>> devkit:actionlint`` line has to be the first
    line written or ``render_actionlint_optout`` cannot excise the copy.
    """
    seed = _insert_seed(tmp_path, "DEVKIT_VERSION=1.15.1\n")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    _upgrade(tmp_path, seed, name="sentinel-start")
    text = _config(tmp_path, "sentinel-start")

    assert _template_span("# >>> devkit:actionlint", "# <<< devkit:actionlint") in text
    # The consumer's own `shellcheck` block sits above it in the template and is
    # not dragged in: the sweep stops at the blank line and the sentinel alike.
    assert text.count("- id: shellcheck\n") == 1
    added, removed = _line_diff(before, text)
    assert removed == []


def test_the_walk_stops_at_the_nearest_present_predecessor(tmp_path: Path) -> None:
    """``actionlint`` is present, so the #1725 fallback is never reached.

    And the anchor's range is its SENTINEL range: a structural one would end at
    the hook's last key, putting the insert *between* the actionlint entry and
    its ``# <<< devkit:actionlint`` line — inside the range
    ``render_actionlint_optout`` deletes, so a later opt-out would silently take
    the composite hook with it.
    """
    seed = _composite_seed(tmp_path, f"DEVKIT_VERSION={ACTIONLINT_SINCE}\n")
    _upgrade(tmp_path, seed, name="nearest")
    lines = _config(tmp_path, "nearest").splitlines()

    closing = next(i for i, ln in enumerate(lines) if "# <<< devkit:actionlint" in ln)
    inserted = next(
        i for i, ln in enumerate(lines) if ln.strip() == f"- id: {COMPOSITE_HOOK}"
    )
    assert closing < inserted


def test_the_composite_insert_touches_nothing_else(tmp_path: Path) -> None:
    """Nothing of theirs is removed, and every added line is the template's own."""
    seed = _composite_seed(tmp_path, f"DEVKIT_VERSION={ACTIONLINT_SINCE}\n")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    _upgrade(tmp_path, seed, name="composite-surgical")

    added, removed = _line_diff(before, _config(tmp_path, "composite-surgical"))
    assert removed == []
    assert f"      - id: {COMPOSITE_HOOK}" in added
    template = _template_config()
    assert all(line in template for line in added)


def test_a_pin_at_the_composite_release_is_left_alone(tmp_path: Path) -> None:
    """The repo has seen the hook, so its absence is a decision — durable (#1651)."""
    seed = _composite_seed(tmp_path, f"DEVKIT_VERSION={COMPOSITE_SINCE}\n")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    proc = _upgrade(tmp_path, seed, name="composite-seen")

    assert _config(tmp_path, "composite-seen") == before
    assert "preserved-hook-insert:" not in proc.stdout


def test_a_pin_past_the_composite_release_is_left_alone(tmp_path: Path) -> None:
    """A patch release on top of it has seen the hook too."""
    seed = _composite_seed(tmp_path, "DEVKIT_VERSION=1.17.1\n")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    proc = _upgrade(tmp_path, seed, name="composite-past")

    assert _config(tmp_path, "composite-past") == before
    assert "preserved-hook-insert:" not in proc.stdout


def test_an_existing_composite_hook_is_never_duplicated(tmp_path: Path) -> None:
    """A consumer's own copy of the hook is theirs; the insert stands down."""
    seed = _composite_seed(
        tmp_path, f"DEVKIT_VERSION={ACTIONLINT_SINCE}\n", name="dup-composite-seed"
    )
    config = seed / ".pre-commit-config.yaml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + f"\n  - repo: local\n    hooks:\n      - id: {COMPOSITE_HOOK}\n"
        + f"        name: my own {COMPOSITE_HOOK}\n        entry: my-composite-lint\n"
        + "        language: system\n        pass_filenames: true\n",
        encoding="utf-8",
    )
    proc = _upgrade(tmp_path, seed, name="dup-composite")
    text = _config(tmp_path, "dup-composite")

    assert text.count(f"- id: {COMPOSITE_HOOK}") == 1
    assert f"name: my own {COMPOSITE_HOOK}" in text
    assert "preserved-hook-insert:" not in proc.stdout


# ── a sentinel id is matched exactly, never by prefix (#1727) ────────────────
# `hook_block_range`'s sentinel branch located a pair with
# `index($0, "# >>> devkit:" id)` — a PREFIX match, so a sentinel whose id
# EXTENDS another id answered the shorter id's lookup. The two feature excisions
# (`render_actionlint_optout` #1660, `render_release_optout` #1656) carried the
# same defect in unanchored `grep`/`sed` patterns.
#
# Nothing in the template trips it, which is precisely why it needs tests: the
# next hook someone sentinel-wraps would silently land the anchor walk (#1725) on
# the wrong range, or hand a feature's excision a block that is not the feature's.

# A consumer who bracketed the composite hook themselves. Its id EXTENDS
# `shellcheck` — the hook the template places before `actionlint`, and the
# nearest anchor the insert's walk finds in these fixtures.
_SENTINELLED_COMPOSITE = f"""  # >>> devkit:{COMPOSITE_HOOK} — bracketed by the consumer
  - repo: local
    hooks:
      - id: {COMPOSITE_HOOK}
        name: shellcheck (composite actions)
        entry: uv run {COMPOSITE_HOOK}
        language: system
        pass_filenames: true
  # <<< devkit:{COMPOSITE_HOOK}
"""

# A comment-only pair whose id extends the actionlint feature's own.
_SENTINELLED_ACTIONLINT_NOTE = """  # >>> devkit:actionlint-extra — the consumer's own bracketed note
  # Their prose, in a pair devkit does not own.
  # <<< devkit:actionlint-extra
"""


def _shell_function(name: str) -> str:
    """One shell function of ``init-workspace.sh``, verbatim.

    The script is a straight-line program rather than a library, so a direct test
    of one function lifts it out instead of sourcing the file — the same harness
    idea as the workflow suites' executed-``run:`` tests. Reading the real text is
    the point: a hand-copied awk here would stay green while the script broke.
    """
    text = INIT_WORKSPACE.read_text(encoding="utf-8")
    if f"\n{name}() {{\n" not in text:
        text = (INIT_WORKSPACE.parent / "preserved-hooks.sh").read_text(
            encoding="utf-8"
        )
    start = text.index(f"\n{name}() {{\n") + 1
    end = text.index("\n}\n", start) + len("\n}\n")
    return text[start:end]


def _prefix_hazard_config() -> str:
    """A consumer config carrying both a plain ``shellcheck`` and the long pair."""
    return (
        _CONSUMER_HEAD.replace(
            "  # Markdown Linting (excludes auto-generated docs)\n", ""
        )
        + _SENTINELLED_COMPOSITE
        + _CONSUMER_TAIL.lstrip("\n")
    )


def _hook_block_range(tmp_path: Path, config: str, hook: str) -> str:
    """The lines ``hook_block_range`` returns for ``hook``, or ``""``."""
    probe = tmp_path / "probe.pre-commit-config.yaml"
    probe.write_text(config, encoding="utf-8")
    proc = subprocess.run(
        [
            "bash",
            "-c",
            _shell_function("hook_block_range") + '\nhook_block_range "$1" "$2"\n',
            "probe",
            str(probe),
            hook,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    start, end = (int(n) for n in proc.stdout.split())
    return "\n".join(config.splitlines()[start - 1 : end])


def test_a_prefix_extended_sentinel_does_not_answer_the_shorter_lookup(
    tmp_path: Path,
) -> None:
    """A lookup for ``shellcheck`` must reach ITS entry, sentinels or not.

    The bracketed ``shellcheck-composite-actions`` block satisfied
    ``index($0, "# >>> devkit:shellcheck")``, so the sentinel branch returned that
    range and the structural branch — the only one that can find the consumer's
    own ungrouped ``shellcheck`` entry — was never reached.
    """
    block = _hook_block_range(tmp_path, _prefix_hazard_config(), "shellcheck")

    assert _hook_order(block) == ["shellcheck"]
    # Neither half of a pair that is not this hook's: half a pair in a copy would
    # read as a feature range running to EOF.
    assert "devkit:" not in block


def test_the_extending_id_still_resolves_to_its_own_sentinel_range(
    tmp_path: Path,
) -> None:
    """Exactness cuts one way only: the long id keeps its own pair."""
    block = _hook_block_range(tmp_path, _prefix_hazard_config(), COMPOSITE_HOOK)

    assert block.splitlines()[0].strip().startswith(f"# >>> devkit:{COMPOSITE_HOOK}")
    assert block.splitlines()[-1].strip() == f"# <<< devkit:{COMPOSITE_HOOK}"
    assert _hook_order(block) == [COMPOSITE_HOOK]


def test_the_anchor_walk_ignores_a_prefix_extended_sentinel(tmp_path: Path) -> None:
    """What the prefix match costs an upgrade: the insert lands in the wrong place.

    A pre-1.16.0 tree receives ``actionlint`` after its nearest present
    predecessor, ``shellcheck``. With the prefix match that hook's range was the
    bracketed composite block further down the file, so the new block was spliced
    in after it — past a hook the template places *after* actionlint.
    """
    seed = tmp_path / "prefix-seed"
    seed.mkdir()
    (seed / ".pre-commit-config.yaml").write_text(
        _prefix_hazard_config(), encoding="utf-8"
    )
    (seed / ".vig-os").write_text("DEVKIT_VERSION=1.15.1\n", encoding="utf-8")
    proc = _upgrade(tmp_path, seed, name="prefix")
    text = _config(tmp_path, "prefix")

    assert _hook_order(text) == ["shellcheck", "actionlint", COMPOSITE_HOOK, "typos"]
    assert "preserved-hook-insert: actionlint in .pre-commit-config.yaml" in proc.stdout


def test_the_actionlint_excision_takes_only_its_own_pair(tmp_path: Path) -> None:
    """``render_actionlint_optout`` deletes the feature's range and no other.

    Its ``grep``/``sed`` matched ``# >>> devkit:actionlint`` anywhere in a line, so
    a consumer's ``# >>> devkit:actionlint-extra`` pair opened the range too — and
    the opt-out silently took their prose with the hook.
    """
    seed = _composite_seed(
        tmp_path,
        f"DEVKIT_VERSION={COMPOSITE_SINCE}\nDEVKIT_FEATURES_DISABLED=actionlint\n",
    )
    config = seed / ".pre-commit-config.yaml"
    config.write_text(
        config.read_text(encoding="utf-8").replace(
            "  # >>> devkit:actionlint",
            _SENTINELLED_ACTIONLINT_NOTE + "  # >>> devkit:actionlint",
            1,
        ),
        encoding="utf-8",
    )
    _upgrade(tmp_path, seed, name="actionlint-decoy")
    text = _config(tmp_path, "actionlint-decoy")

    assert "- id: actionlint" not in text
    assert "# >>> devkit:actionlint —" not in text
    assert "# >>> devkit:actionlint-extra" in text
    assert "# <<< devkit:actionlint-extra" in text
    assert "Their prose, in a pair devkit does not own." in text


def _render_release_optout(tmp_path: Path, justfile_gh: str) -> str:
    """``render_release_optout`` run for real against a fixture ``justfile.gh``.

    ``feature_active`` is the one collaborator it needs (the release group
    inactive, every other group active); everything else it
    reads is ``WORKSPACE_DIR``.
    """
    ws = tmp_path / "release-ws"
    (ws / ".devcontainer").mkdir(parents=True)
    target = ws / ".devcontainer" / "justfile.gh"
    target.write_text(justfile_gh, encoding="utf-8")
    proc = subprocess.run(
        [
            "bash",
            "-c",
            'feature_active() { [[ "$1" != release ]]; }\n'
            + _shell_function("render_release_optout")
            + "\nrender_release_optout\n",
        ],
        env={**os.environ, "WORKSPACE_DIR": str(ws)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return target.read_text(encoding="utf-8")


def test_the_release_excision_takes_only_its_own_pair(tmp_path: Path) -> None:
    """Same defect, same fix, in the ``justfile.gh`` group (#1656).

    ``# >>> devkit:release-notes`` is a pair whose id merely extends ``release``;
    the unanchored ``sed`` range opened on it and deleted a recipe the feature
    group does not own.
    """
    after = _render_release_optout(
        tmp_path,
        "help:\n"
        "    @just --list\n"
        "\n"
        "# >>> devkit:release-notes — a pair whose id extends the group's\n"
        "notes:\n"
        "    @echo notes\n"
        "# <<< devkit:release-notes\n"
        "\n"
        "# >>> devkit:release — excised when the release feature is disabled\n"
        "prepare-release:\n"
        "    @echo release\n"
        "# <<< devkit:release\n",
    )

    assert "prepare-release:" not in after
    assert "# >>> devkit:release —" not in after
    assert "# >>> devkit:release-notes" in after
    assert "notes:\n    @echo notes" in after


def test_a_rewrite_keeps_the_file_mode(tmp_path: Path) -> None:
    """The consumer's file comes back as it went in, bits included.

    Writing through a temp file and renaming it over the target — what
    ``sed -i`` does — would hand the consumer ``mktemp``'s 0600 and silently
    de-group-read a tracked file.
    """
    seed = _seed(tmp_path)
    (seed / ".pre-commit-config.yaml").chmod(0o644)
    _upgrade(tmp_path, seed, name="mode")

    config = tmp_path / "mode" / ".pre-commit-config.yaml"
    assert "jackdewinter" not in config.read_text(encoding="utf-8")
    assert config.stat().st_mode & 0o777 == 0o644


# ── the preview may never be silent about a mutation ──────────────────────────


def test_preview_reports_the_planned_fold_and_writes_nothing(tmp_path: Path) -> None:
    """#886's report covers a rewrite of a consumer-owned file too."""
    seed = _seed(tmp_path)
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    proc = _upgrade(tmp_path, seed, name="preview-fold", preview=True)

    assert "pymarkdown-pre-1170" in proc.stdout
    assert "REPLACED" in proc.stdout
    # A preview that told the consumer to hand-fold what the run repairs would
    # be lying in the other direction.
    assert "preserved-hook-drift:" not in proc.stdout
    assert "preserved-hook-fold:" not in proc.stdout
    assert _config(tmp_path, "preview-fold") == before


def test_preview_reports_the_planned_insert(tmp_path: Path) -> None:
    """Same contract for the hook the consumer never received."""
    seed = _insert_seed(tmp_path, "DEVKIT_VERSION=1.15.1\n")
    proc = _upgrade(tmp_path, seed, name="preview-insert", preview=True)

    assert "actionlint" in proc.stdout
    assert "INSERTED" in proc.stdout
    assert "- id: actionlint" not in _config(tmp_path, "preview-insert")


def test_preview_reports_the_planned_composite_insert(tmp_path: Path) -> None:
    """The plan line names the release the row claims, so a stale row is visible."""
    seed = _composite_seed(tmp_path, f"DEVKIT_VERSION={ACTIONLINT_SINCE}\n")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    proc = _upgrade(tmp_path, seed, name="preview-composite", preview=True)

    assert COMPOSITE_HOOK in proc.stdout
    assert "INSERTED" in proc.stdout
    assert f"shipped since {COMPOSITE_SINCE}" in proc.stdout
    assert _config(tmp_path, "preview-composite") == before


# ── the stock scaffold stays byte-identical ───────────────────────────────────


def test_a_stock_upgrade_reconciles_nothing(tmp_path: Path) -> None:
    """The template already ships both hooks, so a stock repo must stay silent."""
    first = scaffold(tmp_path, name="stock", check=False)
    assert first.returncode == 0, first.stderr
    again = scaffold(tmp_path, name="stock", check=False)
    assert again.returncode == 0, again.stderr

    assert "preserved-hook-fold:" not in again.stdout
    assert "preserved-hook-insert:" not in again.stdout


# ── Case 1, relocated: the retired no-commit-to-branch guard (#1760) ──────────
# The branch-name rule moved into vig-utils' validate-branch-name; the old
# guard was pre-commit-hooks' no-commit-to-branch with a regex rendered from the
# knobs. Its block sits INSIDE the pre-commit-hooks repo, while the new hook is a
# `repo: local` block, so the fold deletes the old entry and inserts the
# template's block at its template position instead of splicing in place.
#
# The pattern line differs per consumer — init-workspace.sh rendered the branch
# types, the issue-less set and the workflow model into it — so the fold
# compares both sides with exactly those render slots normalised away. Every
# other byte must still match the historical template text below.

# Verbatim, per shape the template shipped: 0.3.0 -> 1.7.x, 1.8.0 -> 1.17.x
# (#1433 added the renovate clause), and the #1767 comment on dev.
_BRANCH_GUARD_PATTERN_030 = (
    r'          - "^(?!main$)(?!dev$)(?!^(chore)/[a-z0-9]+(-[a-z0-9]+)*$)'
    r"(?!^(feature|bugfix|hotfix|release|docs|test|refactor)/[0-9]+-[a-z0-9]+"
    r'(-[a-z0-9]+)*$)(?!^worktree/[0-9]+$).+$"'
)
_BRANCH_GUARD_PATTERN_180 = (
    r'          - "^(?!main$)(?!dev$)(?!^(chore)/[a-z0-9]+(-[a-z0-9]+)*$)'
    r"(?!^(feature|bugfix|hotfix|release|docs|test|refactor)/[0-9]+-[a-z0-9]+"
    r'(-[a-z0-9]+)*$)(?!^renovate/.+$)(?!^worktree/[0-9]+$).+$"'
)
_BRANCH_GUARD_ENTRY = """\
      - id: no-commit-to-branch
        name: branch-name (enforce <type>/<issue>-<summary>)
        args:
          - --branch
          - __none__  # override default so main/dev are not protected
          - --pattern
"""
RETIRED_BRANCH_GUARD_BLOCKS = {
    "0.3.0": """\
      # Enforce topic branch naming:
      # - chore/<short_summary> (no issue required)
      # - <type>/<issue_number>-<short_summary> (for feature, bugfix, etc.)
      # - worktree/<issue_number> (autonomous worktree branches)
      # Allows main, dev, and branches matching the convention.
"""
    + _BRANCH_GUARD_ENTRY
    + _BRANCH_GUARD_PATTERN_030
    + "\n",
    "1.8.0": """\
      # Enforce topic branch naming:
      # - chore/<short_summary> (no issue required)
      # - <type>/<issue_number>-<short_summary> (for feature, bugfix, etc.)
      # - worktree/<issue_number> (autonomous worktree branches)
      # - renovate/* (Renovate's branch namespace; maintainer fix-up commits)
      # Allows main, dev, and branches matching the convention.
"""
    + _BRANCH_GUARD_ENTRY
    + _BRANCH_GUARD_PATTERN_180
    + "\n",
    "1767": """\
      # Enforce topic branch naming:
      # - chore/<short_summary> (no issue required; likewise every other
      #   Refs-optional commit type from DEVKIT_REFS_OPTIONAL_TYPES, #1767)
      # - <type>/<issue_number>-<short_summary> (for feature, bugfix, etc.)
      # - worktree/<issue_number> (autonomous worktree branches)
      # - renovate/* (Renovate's branch namespace; maintainer fix-up commits)
      # Allows main, dev, and branches matching the convention.
"""
    + _BRANCH_GUARD_ENTRY
    + _BRANCH_GUARD_PATTERN_180
    + "\n",
}
BRANCH_GUARD_DRIFT_ID = "no-commit-to-branch-pre-1760"

_GUARD_HEAD = """\
# SENTINEL-1760 consumer hook config
exclude: ^docs/generated/

repos:
  # The consumer's own note above the remote block.
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: cef0300fd0fc4d2a87a85fa2093c6b283ea36f4b  # v5.0.0
    hooks:
"""
_GUARD_TAIL = """\
      - id: check-added-large-files
      - id: trailing-whitespace

  - repo: local
    hooks:
      - id: typos
        name: typos (source typo checker)
        entry: typos --force-exclude
        language: system
        stages: [pre-commit]
"""


def _render_retired_guard(
    block: str,
    *,
    types: str = "feature,bugfix,hotfix,release,docs,test,refactor",
    issueless: str = "chore",
    workflow: str = "gitflow",
) -> str:
    """What the pre-#1760 init-workspace.sh renders made of ``block``."""
    out = block.replace(
        "(?!^(feature|bugfix|hotfix|release|docs|test|refactor)/[0-9]",
        f"(?!^({types.replace(',', '|')})/[0-9]",
    ).replace("(?!^(chore)/[a-z0-9]", f"(?!^({issueless.replace(',', '|')})/[a-z0-9]")
    if workflow == "trunk":
        out = (
            out.replace("(?!dev$)", "")
            .replace("# Allows main, dev, and", "# Allows main and")
            .replace("main/dev are not protected", "main is not protected")
        )
    return out


def _guard_seed(tmp_path: Path, block: str, manifest: str, name: str = "seed") -> Path:
    seed = tmp_path / name
    seed.mkdir()
    (seed / ".pre-commit-config.yaml").write_text(
        _GUARD_HEAD + block + _GUARD_TAIL, encoding="utf-8"
    )
    (seed / ".vig-os").write_text(manifest, encoding="utf-8")
    return seed


def _branch_hook_args(text: str) -> list[str]:
    """The ``- --flag=value`` args of the validate-branch-name block."""
    lines = text.splitlines()
    start = lines.index("      - id: validate-branch-name")
    args: list[str] = []
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if stripped.startswith(("- id:", "- repo:")):
            break
        if stripped.startswith("- --"):
            args.append(stripped[2:])
    return args


def test_the_retired_guard_table_carries_every_historical_shape() -> None:
    init = INIT_WORKSPACE.read_text(encoding="utf-8")
    for variant, block in RETIRED_BRANCH_GUARD_BLOCKS.items():
        assert block in init, f"retired no-commit-to-branch shape {variant} missing"
    assert f"{BRANCH_GUARD_DRIFT_ID}|validate-branch-name|" in init


_GUARD_RENDERS = [
    ({}, "", ["feature,bugfix,hotfix,release,docs,test,refactor", "chore", "gitflow"]),
    (
        {"workflow": "trunk"},
        "DEVKIT_WORKFLOW=trunk\n",
        ["feature,bugfix,hotfix,release,docs,test,refactor", "chore", "trunk"],
    ),
    (
        {"types": "feature,bugfix,record"},
        "DEVKIT_BRANCH_TYPES=feature,bugfix,record\n",
        ["feature,bugfix,record", "chore", "gitflow"],
    ),
    (
        {"issueless": "chore,docs", "types": "feature,record", "workflow": "trunk"},
        "DEVKIT_REFS_OPTIONAL_TYPES=chore,docs\n"
        "DEVKIT_BRANCH_TYPES=feature,record\n"
        "DEVKIT_WORKFLOW=trunk\n",
        ["feature,record", "chore,docs", "trunk"],
    ),
]


@pytest.mark.parametrize("variant", sorted(RETIRED_BRANCH_GUARD_BLOCKS))
@pytest.mark.parametrize(
    ("render", "manifest", "expected"),
    _GUARD_RENDERS,
    ids=["stock", "trunk", "types", "all-knobs-trunk"],
)
def test_every_rendered_guard_is_folded_into_the_validator(
    tmp_path: Path,
    variant: str,
    render: dict[str, str],
    manifest: str,
    expected: list[str],
) -> None:
    block = _render_retired_guard(RETIRED_BRANCH_GUARD_BLOCKS[variant], **render)
    seed = _guard_seed(tmp_path, block, "DEVKIT_VERSION=1.17.0\n" + manifest)
    proc = _upgrade(tmp_path, seed, name="guard")
    text = _config(tmp_path, "guard")

    assert "no-commit-to-branch" not in text
    assert "--pattern" not in text
    assert _branch_hook_args(text) == [
        f"--types={expected[0]}",
        f"--issueless-types={expected[1]}",
        f"--workflow={expected[2]}",
    ]
    assert (
        f"preserved-hook-fold: {BRANCH_GUARD_DRIFT_ID} in .pre-commit-config.yaml"
        in proc.stdout
    )
    assert "preserved-hook-drift:" not in proc.stdout


def test_the_guard_fold_touches_nothing_else_and_lands_at_its_template_position(
    tmp_path: Path,
) -> None:
    block = RETIRED_BRANCH_GUARD_BLOCKS["1.8.0"]
    seed = _guard_seed(tmp_path, block, "DEVKIT_VERSION=1.17.0\n")
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    _upgrade(tmp_path, seed, name="guard-surgical")
    after = _config(tmp_path, "guard-surgical")

    assert _hook_order(after) == [
        "check-added-large-files",
        "trailing-whitespace",
        "validate-branch-name",
        "typos",
    ]
    added, removed = _line_diff(before, after)
    assert removed == [line for line in block.splitlines() if line.strip()]
    # Everything added is the template's block, byte-exact and contiguous.
    template_block = _template_span("# Enforce topic branch naming", "- --workflow=")
    assert template_block in after
    assert added == [line for line in template_block.splitlines() if line.strip()]
    assert "  # The consumer's own note above the remote block." in after


def test_a_customised_guard_is_never_folded_and_surfaces_as_drift(
    tmp_path: Path,
) -> None:
    """A hand-written pattern (tessera's issue-less <type>/<slug>) is theirs."""
    block = RETIRED_BRANCH_GUARD_BLOCKS["1.8.0"].replace(
        "(?!^worktree/[0-9]+$)", "(?!^[a-z]+/[a-z0-9-]+$)(?!^worktree/[0-9]+$)"
    )
    seed = _guard_seed(tmp_path, block, "DEVKIT_VERSION=1.17.0\n")
    proc = _upgrade(tmp_path, seed, name="guard-custom")
    text = _config(tmp_path, "guard-custom")

    assert "(?!^[a-z]+/[a-z0-9-]+$)" in text
    assert "validate-branch-name" not in text
    assert "preserved-hook-fold:" not in proc.stdout
    assert (
        f"preserved-hook-drift: {BRANCH_GUARD_DRIFT_ID} in .pre-commit-config.yaml"
        in proc.stdout
    )


def test_the_guard_fold_is_idempotent(tmp_path: Path) -> None:
    seed = _guard_seed(
        tmp_path, RETIRED_BRANCH_GUARD_BLOCKS["0.3.0"], "DEVKIT_VERSION=1.4.0\n"
    )
    _upgrade(tmp_path, seed, name="guard-twice")
    first = _config(tmp_path, "guard-twice")
    again = scaffold(tmp_path, name="guard-twice", check=False)
    assert again.returncode == 0, again.stderr

    assert _config(tmp_path, "guard-twice") == first
    assert "preserved-hook-fold:" not in again.stdout
    assert first.count("- id: validate-branch-name") == 1


def test_preview_reports_the_planned_guard_fold_and_writes_nothing(
    tmp_path: Path,
) -> None:
    seed = _guard_seed(
        tmp_path, RETIRED_BRANCH_GUARD_BLOCKS["1.8.0"], "DEVKIT_VERSION=1.17.0\n"
    )
    before = (seed / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    proc = _upgrade(tmp_path, seed, name="guard-preview", preview=True)

    assert BRANCH_GUARD_DRIFT_ID in proc.stdout
    assert "REPLACED" in proc.stdout
    assert "preserved-hook-drift:" not in proc.stdout
    assert "preserved-hook-fold:" not in proc.stdout
    assert _config(tmp_path, "guard-preview") == before


def test_last_marker_pair_wins(tmp_path):
    first = "# >>> devkit:actionlint\nfirst\n# <<< devkit:actionlint\n"
    last = first.replace("first", "last")
    assert _hook_block_range(tmp_path, first + last, "actionlint") == last.rstrip()
