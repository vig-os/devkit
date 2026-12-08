"""``harness check``: validate the config and run the conformance invariants (§8).

Implemented invariants, run only once every config file is valid:

- every ADR area is in the vocabulary: each ADR's ``Areas`` names are members of
  ``ownership.yaml: areas``;
- ownership never repeats an ADR scope: no glob in ``ownership.yaml``
  (``area_paths``, ``always_allowed``, ``shared``, ``surface``) equals a ``Scope``
  glob of any ADR, whatever its status. ``paired_tests`` holds path templates,
  not globs, and is not compared;
- the ``tracking.views`` paths never collide (:func:`view_path_failures`): they
  are pairwise distinct, no file view lies inside ``views.briefs`` or holds it,
  no file view is a ``*.yaml`` under ``tracking.dir`` (it would load as items),
  none is a harness config file or under ``docs/process/``, and no view file
  (each ``<briefs>/<milestone>.md`` included) matches ``harness_files``.
  ``harness render`` checks the same rule before it writes anything, and
  ``harness prcheck`` before it judges a PR (:func:`require_distinct_views`);
- every filed edge item passes triage (:func:`.tracking.triage_failures`).

``harness check`` also loads the tracking items, so an invalid item fails it as
it fails ``harness validate``.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from vig_utils.harness.config import OWNERSHIP_PATH, Config, ConfigError, load_config
from vig_utils.harness.contract import HARNESS_PATH
from vig_utils.harness.globs import match_any
from vig_utils.harness.source import GitRef, WorkTree
from vig_utils.harness.tracking import (
    Tracking,
    is_under,
    load_tracking,
    triage_failures,
)

if TYPE_CHECKING:
    from pathlib import Path

    from vig_utils.harness.config import Source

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


VIEW_NAMES = ("roadmap", "matrix", "briefs", "now")
PROCESS_DIR = "docs/process"


def view_path_failures(config: Config) -> list[str]:
    """Collisions between ``tracking.views`` paths, config files and process docs."""
    tracking = config.harness["tracking"]
    views = {name: tracking["views"][name] for name in VIEW_NAMES}
    config_files = {
        HARNESS_PATH,
        OWNERSHIP_PATH,
        f"{tracking['dir']}/milestones.yaml",
        tracking["now_source"],
    }
    failures = [
        f"tracking.views.{a} and tracking.views.{b} are the same path {views[a]!r}"
        for n, a in enumerate(VIEW_NAMES)
        for b in VIEW_NAMES[n + 1 :]
        if views[a] == views[b]
    ]
    for name, path in views.items():
        where = f"tracking.views.{name} {path!r}"
        if name != "briefs" and path != views["briefs"]:
            if is_under(path, [views["briefs"]]):
                failures.append(f"{where} is inside tracking.views.briefs")
            if is_under(views["briefs"], [path]):
                failures.append(
                    f"tracking.views.briefs {views['briefs']!r} is inside "
                    f"tracking.views.{name}"
                )
            if path.endswith(".yaml") and is_under(path, [tracking["dir"]]):
                failures.append(
                    f"{where} is a *.yaml file under tracking.dir, read as items"
                )
        if path in config_files:
            failures.append(f"{where} is a harness config file")
        if is_under(path, [PROCESS_DIR]):
            failures.append(f"{where} is under {PROCESS_DIR}/")
    failures += _harness_file_views(config)
    return [f"{HARNESS_PATH}: {failure}" for failure in failures]


def require_distinct_views(config: Config) -> None:
    """Raise :class:`ConfigError` naming every :func:`view_path_failures` collision.

    ``harness render`` and ``harness prcheck`` call it after loading the config,
    so neither writes nor judges views from a config ``harness check`` rejects.
    """
    collisions = view_path_failures(config)
    if collisions:
        raise ConfigError(collisions)


def _harness_file_views(config: Config) -> list[str]:
    """Views that ``harness_files`` hashes: a render would change the harness."""
    hashed = config.harness["harness_files"]
    views = config.harness["tracking"]["views"]
    files = [
        (f"tracking.views.{name}", views[name])
        for name in VIEW_NAMES
        if name != "briefs"
    ]
    files += [
        ("tracking.views.briefs file", f"{views['briefs']}/{milestone.id}.md")
        for milestone in config.milestones
    ]
    return [
        f"{label} {path!r} is in harness_files"
        for label, path in files
        if match_any(path, hashed)
    ]


def conformance_failures(config: Config) -> list[str]:
    """Return one message per violated conformance invariant."""
    return [
        *_adr_area_failures(config),
        *_scope_repeat_failures(config),
        *view_path_failures(config),
    ]


def fail(messages: list[str], prog: str = PROG) -> int:
    """Print each message and a FAILED summary to stderr; return exit code 1."""
    for message in messages:
        print(f"{prog}: {message}", file=sys.stderr)
    count = len(messages)
    print(f"{prog}: FAILED ({count} error{'' if count == 1 else 's'})", file=sys.stderr)
    return 1


def load_all(root: Path, ref: str | None, prog: str) -> tuple[Source, Config, Tracking]:
    """Load config and items from the working tree or ``ref``; print warnings."""
    source = GitRef(root, ref) if ref else WorkTree(root)
    config = load_config(source)
    tracking = load_tracking(source, config)
    for warning in config.warnings:
        print(f"{prog}: warning: {warning}", file=sys.stderr)
    return source, config, tracking


def run_validate(root: Path, ref: str | None) -> int:
    """``harness validate``: exit 0 when config and every item are valid, else 1."""
    prog = "harness validate"
    try:
        _, _, tracking = load_all(root, ref, prog)
    except ConfigError as error:
        return fail(error.errors, prog)
    count = len(tracking.items)
    print(f"{prog}: OK ({count} item{'' if count == 1 else 's'})")
    return 0


def run_check(root: Path, ref: str | None) -> int:
    """Exit 0 when config and invariants hold (warnings allowed), 1 otherwise."""
    try:
        _, config, tracking = load_all(root, ref, PROG)
    except ConfigError as error:
        return fail(error.errors)
    failures = conformance_failures(config) + triage_failures(config, tracking)
    if failures:
        return fail(failures)
    print(
        f"{PROG}: OK (contract {config.contract}, harness {config.version}, "
        f"{len(config.adrs)} ADRs)"
    )
    return 0
