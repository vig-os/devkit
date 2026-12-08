"""``harness land <pr>``: merge a topic PR whose gate passed at its head (ADR-harness §5).

**What it does, in order:**

1. resolves the PR (head SHA, head branch, base branch, whether the head is in a
   fork) and reads, at the base (``origin/<base>``): the config, ``DEVKIT_REPO``
   and ``DEVKIT_WORKFLOW`` (unset or empty is ``gitflow``; any value other
   than ``gitflow`` and ``trunk`` is an error);
2. checks eligibility, by base and head-branch type together (:func:`refusal`):
   the base must be the trunk (``dev`` under gitflow, ``main`` under trunk) and
   the head's type one of ``land.head_types``. A ``release/*`` or
   ``chore/sync-main-to-dev-*`` head is a release-train PR and always refused,
   whatever ``land.head_types`` says, and so is a fork PR (the trust boundary
   of :mod:`.cilocal`);
3. checks the gate at the exact head SHA: when ``gate.local_context`` is one of
   ``gate.contexts`` it runs ``ci-local`` first, and a run that does not pass
   is a red gate. Then every context in ``gate.contexts`` must have passed at
   that SHA, as a commit status (its latest state ``success``) or a check run
   (its newest run ``completed`` with conclusion ``success``). A missing,
   failed, neutral or skipped context is a red gate. ``land`` does not wait
   for hosted CI: a pending context is not a pass either, and is reported as
   a gate still running, to re-run ``land`` when it settles (the outcome stays
   ``gate_red``);
4. re-reads the head, and refuses with ``head_moved`` when it changed;
5. merges with ``gh pr merge --match-head-commit <sha> --<gate.merge_method>``
   and reads the merge commit back;
6. fetches the base and runs ``harness deliver <merge sha>`` with the PR.

**Outcomes and exit codes.** ``merged`` exits as the delivery does: 0 when it
is green or skipped, 1 when it is red or errors; a red delivery never undoes
the merge. ``gate_red``, ``head_moved`` and ``error`` (a config, ``gh`` or
merge failure, a failed ``gh pr merge`` included) exit 1; ``refused`` exits 2,
with its ``refusal``: ``base``, ``head_type``, ``release_train`` or ``fork``.

**Telemetry.** Every run whose PR resolves appends one ``harness.land`` event
(ADR-harness §3), stamped from the base. ``base`` is the base's class
(``main``, ``dev``, ``release``, ``other``), never its name, and
``gate_wait_ms`` is the time spent in step 3. A record that cannot be written is
a warning and never changes the exit code.
"""

from __future__ import annotations

import json
import sys
import time
from typing import TYPE_CHECKING

from vig_utils.harness import cilocal, deliver, stamp
from vig_utils.harness.errors import ConfigError, HarnessError

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from pathlib import Path

PROG = "harness land"
EVENT = "harness.land"
TRUNKS = {"gitflow": "dev", "trunk": "main"}
RELEASE_TRAIN = ("release/", "chore/sync-main-to-dev-")
_MERGED = {"state": str, "mergeCommit": dict}


def _say(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)


def refusal(
    workflow: str, base: str, head: str, head_types: Collection[str], cross_repo: bool
) -> str | None:
    """Why ``land`` refuses the PR (ADR-harness §5 table), or None when it may land."""
    if cross_repo:
        return "fork"
    if head.startswith(RELEASE_TRAIN):
        return "release_train"
    if base != TRUNKS[workflow]:
        return "base"
    kind, slash, _ = head.partition("/")
    return None if slash and kind in head_types else "head_type"


def base_class(base: str) -> str:
    """The base's class for the event; branch names are free text (§3)."""
    if base in ("main", "dev"):
        return base
    return "release" if base.startswith("release/") else "other"


def _rows(shell: cilocal.Shell, root: Path, gate: cilocal.Gate, path: str, jq: str):
    """One JSON object per line of a paginated ``gh api`` read at the head SHA."""
    endpoint = f"repos/{gate.repo}/commits/{gate.head_sha}/{path}"
    for line in shell.read(
        ["gh", "api", "--paginate", endpoint, "--jq", jq], root
    ).splitlines():
        try:
            row = json.loads(line)
        except ValueError as error:
            raise cilocal.ShellError([f"gh api {path}: not JSON ({error})"]) from error
        if not isinstance(row, dict):
            raise cilocal.ShellError([f"gh api {path}: unexpected output"])
        yield row


def _status_state(row: dict) -> str:
    state = row.get("state")
    return "pass" if state == "success" else "pending" if state == "pending" else "fail"


def _run_state(row: dict) -> str:
    if row.get("status") != "completed":
        return "pending"
    return "pass" if row.get("conclusion") == "success" else "fail"


def context_states(
    shell: cilocal.Shell, root: Path, gate: cilocal.Gate
) -> dict[str, str]:
    """Each reported context's state at the head SHA: ``pass``, ``pending`` or ``fail``.

    A context reported by several sources takes the worst: any ``fail`` fails
    it, else any ``pending`` holds it pending.
    """
    states: dict[str, list[str]] = {}
    statuses = "status?per_page=100", ".statuses[] | {context, state}"
    for row in _rows(shell, root, gate, *statuses):
        states.setdefault(str(row.get("context")), []).append(_status_state(row))
    newest: dict[str, dict] = {}
    runs = "check-runs?per_page=100", ".check_runs[] | {name, status, conclusion, id}"
    for row in _rows(shell, root, gate, *runs):
        name, run_id = str(row.get("name")), row.get("id")
        if not isinstance(run_id, int):
            raise cilocal.ShellError(["gh api check-runs: a run has no id"])
        if name not in newest or run_id > newest[name]["id"]:
            newest[name] = row
    for name, row in newest.items():
        states.setdefault(name, []).append(_run_state(row))
    return {
        context: next(s for s in ("fail", "pending", "pass") if s in found)
        for context, found in states.items()
    }


def gate_passed(
    shell: cilocal.Shell, root: Path, gate: cilocal.Gate, clock: Callable[[], float]
) -> bool:
    """Run ci-local when its context is listed; then every context must have passed.

    A pending context is not a pass either, but it is said apart from a red one:
    the gate is still running, and ``land`` can be re-run when it settles.
    """
    contexts = gate.gate["contexts"]
    if gate.gate["local_context"] in contexts:
        # `shell` is ci-local's command runner (argv lists), not subprocess's shell=True.
        code = cilocal.run_ci_local(root, gate.pr, shell=shell, clock=clock)  # nosec B604
        if code != cilocal.EXIT_PASS:
            _say(f"gate red: ci-local exited {code}")
            return False
    states = context_states(shell, root, gate)
    pending = [c for c in contexts if states.get(c) == "pending"]
    red = [c for c in contexts if states.get(c, "fail") == "fail"]
    if red:
        _say(f"gate red at {gate.head_sha}: not passed: {', '.join(red)}")
    if pending:
        _say(
            f"gate still running at {gate.head_sha} (pending: {', '.join(pending)}); "
            "re-run land when it settles"
        )
    return not red and not pending


def _workflow(gate: cilocal.Gate) -> str:
    workflow = stamp.manifest_value(gate.base_ref, "DEVKIT_WORKFLOW", default="gitflow")
    if workflow not in TRUNKS:
        raise ConfigError(
            [f".vig-os: DEVKIT_WORKFLOW must be one of {', '.join(TRUNKS)}"]
        )
    return workflow


def merge(shell: cilocal.Shell, root: Path, gate: cilocal.Gate) -> str:
    """Merge at exactly the gated head; return the merge commit's SHA."""
    method = gate.gate["merge_method"]
    pr = str(gate.pr)
    shell.read(
        ["gh", "pr", "merge", pr, "--match-head-commit", gate.head_sha, f"--{method}"],
        root,
    )
    view = cilocal.pr_view(shell, root, gate.pr, _MERGED)
    sha = view["mergeCommit"].get("oid")
    if (
        view["state"] != "MERGED"
        or not isinstance(sha, str)
        or not cilocal.SHA.fullmatch(sha)
    ):
        raise cilocal.ShellError([f"gh pr view {pr}: the merge is not confirmed"])
    return sha


def _land(
    shell: cilocal.Shell,
    root: Path,
    gate: cilocal.Gate,
    clock: Callable[[], float],
    found: dict,
) -> str:
    """The landing's outcome; ``found`` collects its other event attributes."""
    try:
        cilocal.load_gate(root, gate)
        head_types = gate.config.harness["land"]["head_types"]
        why = refusal(
            _workflow(gate), gate.base, gate.head_ref, head_types, gate.cross_repo
        )
        if why:
            found["refusal"] = why
            _say(
                f"refused ({why}): {gate.head_ref} into {gate.base} is not a topic PR to the trunk"
            )
            return "refused"
        started = clock()
        green = gate_passed(shell, root, gate, clock)
        found["gate_wait_ms"] = int((clock() - started) * 1000)
        if not green:
            return "gate_red"
        head = cilocal.pr_view(shell, root, gate.pr, {"headRefOid": str})["headRefOid"]
        if head != gate.head_sha:
            _say(f"head moved from {gate.head_sha} to {head}; nothing merged")
            return "head_moved"
        found["merge_sha"] = merge(shell, root, gate)
    except HarnessError as error:
        for message in error.errors:
            _say(message)
        return "error"
    return "merged"


def _deliver(shell: cilocal.Shell, root: Path, gate: cilocal.Gate, sha: str) -> int:
    """Fetch the trunk, so the merge commit is local, and deliver it."""
    try:
        shell.read(
            [
                "git",
                "fetch",
                "--quiet",
                "origin",
                f"+refs/heads/{gate.base}:refs/remotes/{gate.base_remote}",
            ],
            root,
        )
    except cilocal.ShellError as error:
        for message in error.errors:
            _say(message)
        _say(f"merged as {sha}, but it cannot be fetched to deliver")
        return 1
    return deliver.run_deliver(root, sha, gate.pr)


def run_land(
    root: Path,
    pr: int,
    *,
    shell: cilocal.Shell | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Land PR ``pr``; exit 0 when merged and delivered, 1 otherwise, 2 when refused."""
    shell = shell or cilocal.Shell()
    try:
        gate = cilocal.resolve(shell, root, pr)
    except cilocal.ShellError as error:
        for message in error.errors:
            _say(message)
        _say(f"warning: {EVENT} not recorded: the PR cannot be resolved")
        return 1
    found: dict = {}
    outcome = _land(shell, root, gate, clock, found)
    attributes = {
        "pr": pr,
        "head_sha": gate.head_sha,
        "outcome": outcome,
        "base": base_class(gate.base),
        **found,
    }
    cilocal.record(root, gate, EVENT, attributes)
    _say(outcome.upper())
    if outcome == "merged":
        return _deliver(shell, root, gate, found["merge_sha"])
    return 2 if outcome == "refused" else 1
