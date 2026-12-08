#!/usr/bin/env python3
"""The harness mutation floor: scope, kill rate and floor (ADR-harness §8, #2121).

Mutation testing over the harness guard modules runs as the ``Harness
Mutation`` CI job, never as a per-commit hook. mutmut's configuration (the
modules it mutates and the tests that must kill their mutants) is
``[tool.mutmut]`` in ``packages/vig-utils/pyproject.toml``; this script decides
the rest:

- ``scope --base REF`` prints ``true`` when the change from the merge base of
  REF and ``HEAD`` touches a path in :data:`SCOPE` (the harness package, its
  tests and this job's own config), else ``false``;
- ``check --stats FILE [--base-ref REF]`` reads ``mutmut export-cicd-stats``'s
  JSON and fails (exit 1) when the kill rate is below the floor in
  :data:`FLOOR`, or when the floor is lower than at REF.

**Kill rate.** Killed plus timed-out mutants over all mutants, in percent,
truncated to two decimals. A surviving, untested, suspicious, skipped or
unchecked mutant counts against it, so an incomplete run never passes.

**Floor.** :data:`FLOOR` holds ``{"kill_rate_percent": N}``: the baseline kill
rate #2121 recorded. It only moves up. A surviving mutant is a missing test
case: kill it with a test, or, for an equivalent mutant (one no test can tell
apart from the original), mark the line ``# pragma: no mutate`` with a comment
saying why. Never lower the floor. When a PR raises the rate, raise the floor
to the new rate in the same PR.

Run locally from ``packages/vig-utils``::

    uv run --project ../.. --group mutation mutmut run --max-children 2
    uv run --project ../.. --group mutation mutmut export-cicd-stats
    uv run --project ../.. python ../../scripts/harness_mutation.py check \\
        --stats mutants/mutmut-cicd-stats.json

``mutmut results`` lists the survivors and ``mutmut show <name>`` shows one.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLOOR = "packages/vig-utils/tests/harness/mutation-floor.json"
SCOPE = (
    "packages/vig-utils/src/vig_utils/harness/*",
    "packages/vig-utils/tests/harness/*",
    "packages/vig-utils/pyproject.toml",
    "scripts/harness_mutation.py",
)
KILLED = ("killed", "timeout")


class FloorError(Exception):
    """An input the floor check cannot trust; the job fails closed on it."""


def in_scope(paths: list[str]) -> bool:
    """Whether any path is one the mutation job covers (``*`` crosses ``/``)."""
    return any(fnmatch.fnmatchcase(p, glob) for p in paths for glob in SCOPE)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
    )


def changed_paths(root: Path, base: str) -> list[str]:
    """The paths changed from the merge base of ``base`` and HEAD to HEAD."""
    result = _git(root, "diff", "--name-only", "--no-renames", f"{base}...HEAD")
    if result.returncode:
        raise FloorError(f"git diff {base}...HEAD failed: {result.stderr.strip()}")
    return result.stdout.splitlines()


def kill_rate(stats: dict) -> float:
    """Killed plus timed-out mutants over all mutants, in percent, truncated."""
    total = stats.get("total")
    if not isinstance(total, int) or total <= 0:
        raise FloorError("mutmut reported no mutants; the run did not happen")
    killed = sum(stats[key] for key in KILLED)
    return math.floor(killed * 10000 / total) / 100


def read_floor(text: str) -> float:
    """The ``kill_rate_percent`` of a floor file; anything else is an error."""
    try:
        floor = json.loads(text)["kill_rate_percent"]
    except (ValueError, TypeError, KeyError) as error:
        raise FloorError(f"{FLOOR} is malformed: {error!r}") from error
    if isinstance(floor, bool) or not isinstance(floor, int | float):
        raise FloorError(f"{FLOOR}: kill_rate_percent must be a number")
    if not 0 <= floor <= 100:
        raise FloorError(f"{FLOOR}: kill_rate_percent {floor} is not a percentage")
    return float(floor)


def base_floor(root: Path, ref: str) -> float | None:
    """The floor at ``ref``, or None when the file does not exist there yet."""
    if _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode:
        raise FloorError(f"{ref} is not a commit")
    shown = _git(root, "show", f"{ref}:{FLOOR}")
    return read_floor(shown.stdout) if shown.returncode == 0 else None


def floor_failures(rate: float, floor: float, base: float | None) -> list[str]:
    """Why the rate or the floor fails; empty when both hold."""
    failures = []
    if rate < floor:
        failures.append(
            f"kill rate {rate:.2f}% is below the floor {floor}%: kill the "
            "surviving mutants with tests (mutmut results lists them)"
        )
    if base is not None and floor < base:
        failures.append(
            f"{FLOOR} lowers the floor from {base}% to {floor}%; it only moves up"
        )
    return failures


def _check(args: argparse.Namespace) -> int:
    stats = json.loads(Path(args.stats).read_text(encoding="utf-8"))
    rate = kill_rate(stats)
    floor = read_floor(Path(args.floor).read_text(encoding="utf-8"))
    base = base_floor(ROOT, args.base_ref) if args.base_ref else None
    killed = sum(stats[key] for key in KILLED)
    print(
        f"kill rate {rate:.2f}% ({killed} of {stats['total']} mutants), floor {floor}%"
    )
    failures = floor_failures(rate, floor, base)
    for failure in failures:
        print(f"harness mutation: {failure}", file=sys.stderr)
    if not failures and rate > floor:
        print(f"the rate is above the floor: raise {FLOOR} to {rate:.2f}")
    return 1 if failures else 0


def _scope(args: argparse.Namespace) -> int:
    print("true" if in_scope(changed_paths(ROOT, args.base)) else "false")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    scope = commands.add_parser("scope", help="does the change need the job?")
    scope.add_argument("--base", required=True, help="the PR's base ref")
    scope.set_defaults(run=_scope)
    check = commands.add_parser("check", help="hold the kill rate to the floor")
    check.add_argument("--stats", required=True, help="mutmut-cicd-stats.json")
    check.add_argument("--floor", default=str(ROOT / FLOOR), help="the floor file")
    check.add_argument("--base-ref", help="the floor may not be lower than here")
    check.set_defaults(run=_check)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (FloorError, OSError, ValueError) as error:
        print(f"harness mutation: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
