"""``harness deliver <sha>``: the deliver dispatcher of ADR-harness §5.

**The hook.** ``deliver.command`` and ``deliver.settings`` are read from
``harness.yaml`` at ``<sha>``, the trunk commit being delivered, so the commit
must be in the local repository. The command is split as a shell would split
it, without a shell, and invoked as ``<command> <sha>`` in a clean detached
checkout of ``<sha>`` (ci-local's worktree helper, in a temp dir outside the
repo, removed on exit), so a relative command such as ``./scripts/deliver.sh``
is the script at ``<sha>``, never the working tree's. It runs with:

- ``HARNESS_DELIVER_REPORT``, a path in a new temp dir where the hook may write
  its report;
- ``HARNESS_PR``, the PR number when one is given (``--pr``; ``land`` gives
  its PR), and unset otherwise;
- ``deliver.settings`` as JSON on standard input, uninterpreted.

**Trust boundary.** The hook is code from ``<sha>`` and runs with the caller's
full environment, credentials included: deliver only trunk commits.

**Outcome.** Hook exit 0 is ``green``, 1 is ``red`` (an unexpected artifact
diff) and anything else, a command that cannot start or a checkout that cannot
be made included, is ``error``.
With ``deliver.command: null`` the run says that no hook is configured and the
outcome is ``skipped``: visible, not silent. ``harness deliver`` exits 0 on
``green`` and ``skipped``, 1 on ``red`` and ``error`` and when the commit's
config cannot be read, and 2 on a usage error.

**The report.** The hook may write a JSON object of numeric fields, at most
64 KiB: each key matches ``^[a-z][a-z0-9_]{0,31}$``, at most 32 keys, each value
a signed 64-bit integer or a finite number (``true`` is not a number), the
bounds the event schema enforces. Any other report is dropped whole, with a
warning; the outcome stands and the event is still recorded. The fields become the ``report`` map of
the ``harness.deliver`` event (ADR-harness §3), stamped from ``<sha>``.
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

from vig_utils.harness import cilocal, events
from vig_utils.harness.config import load_config
from vig_utils.harness.emit import Stamp, emit
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.source import GitRef

if TYPE_CHECKING:
    from collections.abc import Callable

PROG = "harness deliver"
EVENT = "harness.deliver"
REPORT_KEY = re.compile(r"[a-z][a-z0-9_]{0,31}")
REPORT_MAX_KEYS = 32
REPORT_MAX_BYTES = 64 * 1024
OUTCOMES = {0: "green", 1: "red"}


def _say(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)


def _number(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value in events._INT64  # noqa: SLF001 - the event schema's own bound
    return isinstance(value, float) and math.isfinite(value)


def read_report(path: Path) -> dict[str, int | float] | None:
    """The hook's report, or None when it wrote none or wrote an invalid one."""
    if not path.exists():
        return None
    try:
        if path.stat().st_size > REPORT_MAX_BYTES:
            _say(f"warning: report dropped: over {REPORT_MAX_BYTES} bytes")
            return None
        report = json.loads(path.read_text(), parse_constant=float)
    except (OSError, ValueError) as error:
        _say(f"warning: report dropped: not JSON ({error})")
        return None
    if not isinstance(report, dict):
        _say("warning: report dropped: not a JSON object")
    elif len(report) > REPORT_MAX_KEYS:
        _say(f"warning: report dropped: more than {REPORT_MAX_KEYS} keys")
    elif not all(REPORT_KEY.fullmatch(key) for key in report):
        _say(f"warning: report dropped: a key does not match {REPORT_KEY.pattern}")
    elif not all(_number(value) for value in report.values()):
        _say("warning: report dropped: a value is not an int64 or a finite number")
    else:
        return report or None
    return None


def run_hook(root: Path, command: str, sha: str, settings: dict, env: dict) -> int:
    """Run ``<command> <sha>`` in a checkout of ``sha``; 127 if it cannot start."""
    try:
        argv = [*shlex.split(command), sha]
        with cilocal.worktree(cilocal.Shell(), root, sha) as checkout:
            return subprocess.run(  # noqa: S603 - argv list, never a shell
                argv,
                cwd=checkout,
                input=json.dumps(settings),
                text=True,
                env=env,
                check=False,
            ).returncode
    except cilocal.ShellError as error:
        _say(f"no checkout of {sha}: {'; '.join(error.errors)}")
        return 127
    except (OSError, ValueError) as error:
        _say(f"the hook cannot start: {error}")
        return 127


def _deliver(root: Path, sha: str, pr: int | None, deliver: dict) -> dict:
    """Run the hook; return the event attributes after ``sha``."""
    if deliver["command"] is None:
        _say("no deliver hook is configured (deliver.command: null); skipped")
        return {"outcome": "skipped"}
    env = {k: v for k, v in os.environ.items() if k != "HARNESS_PR"}
    if pr is not None:
        env["HARNESS_PR"] = str(pr)
    with tempfile.TemporaryDirectory(prefix="harness-deliver-") as temp:
        env["HARNESS_DELIVER_REPORT"] = report_path = str(Path(temp) / "report.json")
        code = run_hook(root, deliver["command"], sha, deliver["settings"], env)
        report = read_report(Path(report_path))
    return {"outcome": OUTCOMES.get(code, "error"), "exit_code": code, "report": report}


def run_deliver(
    root: Path,
    sha: str,
    pr: int | None = None,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Deliver trunk commit ``sha``; exit 0 on green or skipped, 1 otherwise."""
    started = clock()
    try:
        source = GitRef(root, sha)
        config = load_config(source)
        event_stamp = Stamp.from_config(source)
    except ConfigError as error:
        for message in error.errors:
            _say(message)
        _say(f"warning: {EVENT} not recorded: the config at {sha} cannot be read")
        return 1
    attributes = _deliver(root, sha, pr, config.harness["deliver"])
    _say(attributes["outcome"].upper())
    emit(
        root,
        EVENT,
        {"sha": sha, **attributes, "duration_ms": int((clock() - started) * 1000)},
        event_stamp,
        config.harness["events"]["lanes"],
        warn=lambda m: _say(f"warning: {m}"),
    )
    return 0 if attributes["outcome"] in ("green", "skipped") else 1
