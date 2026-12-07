"""``harness check``: validate the config and run the conformance invariants (§8).

Implemented invariants, run only once every config file is valid:

- every ADR area is in the vocabulary: each ADR's ``Areas`` names are members of
  ``ownership.yaml: areas``;
- ownership never repeats an ADR scope: no glob in ``ownership.yaml``
  (``area_paths``, ``always_allowed``, ``shared``, ``surface``) equals a ``Scope``
  glob of any ADR, whatever its status. ``paired_tests`` holds path templates,
  not globs, and is not compared.

"Every filed edge item passes triage" needs the tracking items and lands with
them in #2121 part 2.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from vig_utils.harness.config import OWNERSHIP_PATH, Config, ConfigError, load_config
from vig_utils.harness.source import GitRef, WorkTree

if TYPE_CHECKING:
    from pathlib import Path

PROG = "harness check"


def _adr_area_failures(config: Config) -> list[str]:
    known = set(config.ownership.areas)
    return [
        f"{adr.path}: area {area!r} is not in {OWNERSHIP_PATH} areas"
        for adr in config.adrs
        for area in adr.areas
        if area not in known
    ]


def _ownership_globs(config: Config) -> list[tuple[str, str]]:
    ownership = config.ownership
    labelled = [
        (f"area_paths.{area}", glob)
        for area, globs in ownership.area_paths.items()
        for glob in globs
    ]
    for key in ("always_allowed", "shared", "surface"):
        labelled += [(key, glob) for glob in getattr(ownership, key)]
    return labelled


def _scope_repeat_failures(config: Config) -> list[str]:
    owner_of = {}
    for adr in config.adrs:
        for glob in adr.scope:
            owner_of.setdefault(glob, adr.path)
    return [
        f"{OWNERSHIP_PATH}: {label} repeats {glob!r}, the Scope of {owner_of[glob]}"
        for label, glob in _ownership_globs(config)
        if glob in owner_of
    ]


def conformance_failures(config: Config) -> list[str]:
    """Return one message per violated conformance invariant."""
    return [*_adr_area_failures(config), *_scope_repeat_failures(config)]


def _fail(messages: list[str]) -> int:
    for message in messages:
        print(f"{PROG}: {message}", file=sys.stderr)
    count = len(messages)
    print(f"{PROG}: FAILED ({count} error{'' if count == 1 else 's'})", file=sys.stderr)
    return 1


def run_check(root: Path, ref: str | None) -> int:
    """Exit 0 when config and invariants hold (warnings allowed), 1 otherwise."""
    try:
        config = load_config(GitRef(root, ref) if ref else WorkTree(root))
    except ConfigError as error:
        return _fail(error.errors)
    for warning in config.warnings:
        print(f"{PROG}: warning: {warning}", file=sys.stderr)
    failures = conformance_failures(config)
    if failures:
        return _fail(failures)
    print(
        f"{PROG}: OK (contract {config.contract}, harness {config.version}, "
        f"{len(config.adrs)} ADRs)"
    )
    return 0
