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
- ``shard --index I`` prints the mutmut name pattern of shard I of
  :data:`SHARDS`. A mutant belongs to the shard of its number's last digit
  modulo :data:`SHARDS`, so the shards partition the mutants exactly and each
  spreads every function's mutants (the cost of a mutant depends on its
  function: a ``tracking`` mutant can run the whole guard suite);
- ``tally --shard I --out FILE`` reads ``mutmut results --all true`` on stdin
  and writes the status counts of shard I's mutants as JSON, listing the
  ones no test killed;
- ``check --tallies DIR [--base-ref REF] [--shards-result R]`` sums
  ``tally-<I>.json`` of every shard and fails (exit 1) when the shards' job
  result R is not ``success``, when a tally is missing, when the kill rate is
  below the floor in :data:`FLOOR`, or when the floor is lower than at REF.

The full run does not fit one CI runner, so the ``Harness Mutation`` matrix
runs one shard per runner and ``Harness Mutation Floor`` judges their sum.

**Bounded runs.** mutmut gives every pytest run ``--timeout=60``
(pytest-timeout) and the CI shards run under a 2 GiB address-space cap, so a
mutant that loops forever, or loops while allocating, fails its test and counts
as killed, the same way mutmut counts its own timeouts.

**Kill rate.** Killed plus timed-out mutants over all mutants, in percent,
truncated to two decimals. Any other status (survived, no tests, suspicious,
skipped, segfault, not checked) counts against it, so an incomplete run never
passes.

**Floor.** :data:`FLOOR` holds ``{"kill_rate_percent": N}``: the baseline kill
rate #2121 recorded. It only moves up. A surviving mutant is a missing test
case: kill it with a test, or, for an equivalent mutant (one no test can tell
apart from the original), mark the line ``# pragma: no mutate`` with a comment
saying why. Never lower the floor. When a PR raises the rate, raise the floor
to the new rate in the same PR.

Run locally from ``packages/vig-utils``::

    uv run --project ../.. --group mutation mutmut run --max-children 2
    for i in 0 1 2 3 4; do
      uv run --project ../.. --group mutation mutmut results --all true |
        python3 ../../scripts/harness_mutation.py tally --shard "$i" \\
          --out "mutants/tallies/tally-$i.json"
    done
    python3 ../../scripts/harness_mutation.py check --tallies mutants/tallies

``mutmut results`` lists the survivors and ``mutmut show <name>`` shows one.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLOOR = "packages/vig-utils/tests/harness/mutation-floor.json"
SCRIPT = "scripts/harness_mutation.py"
# Every input of the mutation jobs: the guard code and its tests, the mutmut
# config, the pinned tools (uv.lock), the jobs themselves and this script.
SCOPE = (
    "packages/vig-utils/src/vig_utils/harness/*",
    "packages/vig-utils/tests/harness/*",
    "packages/vig-utils/tests/conftest.py",
    "packages/vig-utils/pyproject.toml",
    ".github/workflows/ci.yml",
    "uv.lock",
    SCRIPT,
)
SHARDS = 5
KILLED = ("killed", "timeout")
_RESULT = re.compile(r"\s*(\S+): (\S.*)")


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


def shard_pattern(index: int) -> str:
    """The mutmut name pattern of shard ``index``: the digits ``i`` and ``i + 5``."""
    digits = "".join(str(d) for d in range(10) if d % SHARDS == index)
    return f"vig_utils.harness.*__mutmut_*[{digits}]"


def in_shard(name: str, index: int) -> bool:
    return fnmatch.fnmatchcase(name, shard_pattern(index))


def tally(results: str, index: int) -> dict[str, int]:
    """Status counts of shard ``index``'s mutants in ``mutmut results`` output."""
    counts: dict[str, int] = {}
    for line in results.splitlines():
        found = _RESULT.fullmatch(line)
        if found is None:
            raise FloorError(f"unreadable mutmut results line: {line!r}")
        if in_shard(found[1], index):
            counts[found[2]] = counts.get(found[2], 0) + 1
    if not counts:
        raise FloorError(f"mutmut results lists no mutants of shard {index}")
    return counts


def not_killed(results: str, index: int) -> list[str]:
    """``name: status`` of shard ``index``'s mutants that no test killed."""
    rows = (_RESULT.fullmatch(line) for line in results.splitlines())
    return [
        f"{row[1]}: {row[2]}"
        for row in rows
        if row and in_shard(row[1], index) and row[2] not in KILLED
    ]


def sum_tallies(directory: Path) -> dict[str, int]:
    """The summed counts of ``tally-<i>.json`` for every shard; all must exist."""
    total: dict[str, int] = {}
    for index in range(SHARDS):
        path = directory / f"tally-{index}.json"
        if not path.is_file():
            raise FloorError(f"shard {index} has no tally ({path})")
        for status, count in json.loads(path.read_text(encoding="utf-8")).items():
            total[status] = total.get(status, 0) + count
    return total


def kill_rate(counts: dict[str, int]) -> float:
    """Killed plus timed-out mutants over all mutants, in percent, truncated."""
    total = sum(counts.values())
    if total <= 0:
        raise FloorError("mutmut reported no mutants; the run did not happen")
    killed = sum(counts.get(status, 0) for status in KILLED)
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


def _exists_at(root: Path, ref: str, path: str) -> bool:
    return _git(root, "cat-file", "-e", f"{ref}:{path}").returncode == 0


def base_floor(root: Path, ref: str) -> float | None:
    """The floor at ``ref``; None only for the PR that introduces mutation testing.

    That PR is recognised explicitly: :data:`SCRIPT` does not exist at the base.
    Once it does, the floor must exist at :data:`FLOOR` there too, so moving,
    renaming or deleting the floor file fails closed instead of skipping the
    only-up check.
    """
    if _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode:
        raise FloorError(f"{ref} is not a commit")
    if not _exists_at(root, ref, SCRIPT):
        return None
    shown = _git(root, "show", f"{ref}:{FLOOR}")
    if shown.returncode:
        raise FloorError(
            f"{FLOOR} is not at the base {ref}, which already has mutation "
            "testing; the floor keeps its path and is never re-introduced"
        )
    return read_floor(shown.stdout)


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
    if args.shards_result != "success":
        raise FloorError(
            f"a mutation shard did not finish (result: {args.shards_result}); "
            "the floor cannot be judged without every shard"
        )
    counts = sum_tallies(Path(args.tallies))
    rate = kill_rate(counts)
    floor = read_floor(Path(args.floor).read_text(encoding="utf-8"))
    base = base_floor(ROOT, args.base_ref) if args.base_ref else None
    killed = sum(counts.get(status, 0) for status in KILLED)
    total = sum(counts.values())
    print(f"kill rate {rate:.2f}% ({killed} of {total} mutants), floor {floor}%")
    print("by status: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    failures = floor_failures(rate, floor, base)
    for failure in failures:
        print(f"harness mutation: {failure}", file=sys.stderr)
    if not failures and rate > floor:
        print(f"the rate is above the floor: raise {FLOOR} to {rate:.2f}")
    return 1 if failures else 0


def _shard(args: argparse.Namespace) -> int:
    print(shard_pattern(args.index))
    return 0


def _tally(args: argparse.Namespace) -> int:
    results = sys.stdin.read()
    counts = tally(results, args.shard)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(counts, sort_keys=True), encoding="utf-8")
    print(f"shard {args.shard}: {counts}")
    print("not killed (mutmut show <name> for the diff):")
    for row in not_killed(results, args.shard):
        print(f"  {row}")
    return 0


def _scope(args: argparse.Namespace) -> int:
    print("true" if in_scope(changed_paths(ROOT, args.base)) else "false")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    scope = commands.add_parser("scope", help="does the change need the job?")
    scope.add_argument("--base", required=True, help="the PR's base ref")
    scope.set_defaults(run=_scope)
    shard = commands.add_parser("shard", help="the mutant pattern of a shard")
    shard.add_argument("--index", type=int, choices=range(SHARDS), required=True)
    shard.set_defaults(run=_shard)
    count = commands.add_parser("tally", help="count a shard's mutmut results")
    count.add_argument("--shard", type=int, choices=range(SHARDS), required=True)
    count.add_argument("--out", required=True, help="the tally JSON to write")
    count.set_defaults(run=_tally)
    check = commands.add_parser("check", help="hold the kill rate to the floor")
    check.add_argument("--tallies", required=True, help="dir of tally-<i>.json")
    check.add_argument("--floor", default=str(ROOT / FLOOR), help="the floor file")
    check.add_argument("--base-ref", help="the floor may not be lower than here")
    check.add_argument(
        "--shards-result", default="success", help="the shards' job result"
    )
    check.set_defaults(run=_check)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (FloorError, OSError, ValueError) as error:
        print(f"harness mutation: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
