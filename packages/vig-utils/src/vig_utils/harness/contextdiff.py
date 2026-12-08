"""``harness context diff <before> <after>``: measure a push (ADR-harness §7).

The **measured set** of each side is the auto-loaded ``AGENTS.md``/``CLAUDE.md``
files, every file their ``@`` imports reach (transitively, with R7's symlink and
out-of-repository rules), plus ``context.prefix_files``
(:func:`.context.measured`), derived from that side's own config and files. A file of the union whose content differs
between the two commits changed; equal sizes do not hide an edit. When any did,
one ``context.prefix_changed`` event is recorded, stamped from ``<after>``:

- ``merge_sha``: the ``<after>`` commit;
- ``files``: each changed path with ``bytes_before`` and ``bytes_after`` (0
  where the file is absent);
- ``root_changed``: whether the root ``AGENTS.md`` or ``CLAUDE.md`` changed;
- ``pr`` (only with ``--pr``) and ``approved``: whether ``--body-file``, the
  PR's body, carries ``context.approval_marker`` as :mod:`.prcheck`'s
  ``context_marker`` reads it, with the marker from ``<before>``'s config (the
  base). Without a body (a direct push) ``approved`` is false.

A side without ``docs/process/harness.yaml`` (the push that enables the harness)
measures nothing; any other unreadable config, ref or file fails closed (exit
1), and so does a symlink in the measured set. Telemetry never gates: an event
that cannot be recorded is a warning, and the exit code stays 0. Known limit:
event schema 1 keys ``files`` by paths of ``[A-Za-z0-9._-]`` segments, so a
measured path with other characters cannot be recorded and the event is
dropped with a warning.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

from vig_utils.harness import context
from vig_utils.harness.check import fail
from vig_utils.harness.config import load_config
from vig_utils.harness.contract import HARNESS_PATH
from vig_utils.harness.emit import record
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.prbody import carries_marker
from vig_utils.harness.source import GitRef

if TYPE_CHECKING:
    from vig_utils.harness.config import Config

PROG = "harness context diff"
EVENT = "context.prefix_changed"


def _config(ref: GitRef) -> Config | None:
    """The side's config, or None when it has no harness.yaml."""
    if ref.read(HARNESS_PATH) is None:
        return None
    config = load_config(ref)
    for warning in config.warnings:
        _warn(warning)
    return config


def _measured(ref: GitRef, config: Config | None) -> list[str]:
    return [] if config is None else context.measured(config, ref.tree(), ref.read)


def _bytes(text: str | None) -> int:
    return 0 if text is None else len(text.encode())


def changes(before: GitRef, after: GitRef) -> tuple[dict[str, dict], Config | None]:
    """The changed measured files with their sizes, and the base config."""
    old, new = _config(before), _config(after)
    paths = dict.fromkeys([*_measured(before, old), *_measured(after, new)])
    changed = {}
    for path in sorted(paths):
        was, now = before.read(path), after.read(path)
        if was != now:
            changed[path] = {"bytes_before": _bytes(was), "bytes_after": _bytes(now)}
    return changed, old or new


def _approved(config: Config | None, body_file: str | None) -> bool:
    if body_file is None or config is None:
        return False
    try:
        body = Path(body_file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError([f"{body_file}: cannot read: {error}"]) from error
    return carries_marker(body, config.harness["context"]["approval_marker"])


def _warn(message: str) -> None:
    print(f"{PROG}: warning: {message}", file=sys.stderr)


def run_context_diff(
    root: Path, before: str, after: str, pr: int | None, body_file: str | None
) -> int:
    """Measure ``before..after``; record one event when a measured file changed."""
    try:
        refs = GitRef(root, before), GitRef(root, after)
        changed, base = changes(*refs)
        approved = _approved(base, body_file)
    except ConfigError as error:
        return fail(error.errors, PROG)
    if not changed:
        print(f"{PROG}: no measured file changed")
        return 0
    for path, size in changed.items():
        print(f"{path}: {size['bytes_before']} -> {size['bytes_after']} bytes")
    attributes = {
        "merge_sha": refs[1].sha,
        "pr": pr,
        "files": changed,
        "root_changed": any(path in context.pair(context.ROOT) for path in changed),
        "approved": approved,
    }
    record(root, EVENT, refs[1], attributes, warn=_warn)
    return 0
