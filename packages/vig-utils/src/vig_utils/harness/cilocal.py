"""``harness ci-local <pr>``: the local gate of ADR-harness §5.

**What it runs, in order:**

1. resolves the PR's head SHA and base branch (``gh pr view``) and fetches the
   base and the PR head from ``origin``;
2. reads the gate at the base (``origin/<base>``), never from the change: the
   ``gate`` settings and ``batch.gate_target_minutes`` of ``harness.yaml``, and
   ``DEVKIT_MODE`` and ``DEVKIT_REPO`` of ``.vig-os``;
3. refuses a PR whose head is in another repository (a fork; see the trust
   boundary below), and refuses unless ``DEVKIT_MODE`` is ``direnv`` or
   ``both``: the gate needs the head's flake, so in ``devcontainer`` and
   ``bare`` mode the gate must be hosted contexts (a documented limit);
4. posts ``gate.local_context`` as a ``pending`` commit status at the head SHA
   of ``DEVKIT_REPO`` (read at the base; unset, nothing is posted);
5. creates a clean detached worktree at that SHA in a new temp dir outside the
   repo, starts its dev shell once (``nix develop <wt> -c true``), then runs
   each ``gate.steps`` step as ``nix develop <wt> -c just <step>`` in it, so the
   recipes, hooks and toolchain come from the tree under test. Every step gets
   the PR context ``HARNESS_PR``, ``HARNESS_BASE`` (``origin/<base>``) and
   ``HARNESS_HEAD_SHA``; the ``justfile.harness`` recipes default to them;
6. stops at the first step that does not pass (fail closed), posts
   ``success`` or ``failure``, and removes the worktree on every exit path.

**Step outcomes.** Exit 0 is ``pass``, exit 1 is ``fail``, any other exit (a
signal, a missing tool) is ``error``. A dev shell that cannot start is an
``error`` of the run, and no step runs.

**Exit codes**, as ``harness judge``: 0 when every step passes; 1 when a step
fails or errors, or the run itself errors (an unresolvable PR, invalid base
config, a status that cannot be posted, a worktree that cannot be made); 2
when it refuses, or on a usage error.

**Gate target.** ``batch.gate_target_minutes`` is procedure (ADR-harness §2)
and is not enforced: a run over it prints a notice and its duration is in the
event, and the exit code is unchanged.

**Telemetry.** Every run whose head SHA resolves appends one
``harness.ci_local`` event (ADR-harness §3), stamped from the base: ``outcome``
(``pass``, ``fail``, ``refused``, ``error``), ``steps`` (each step that ran,
with its outcome and ``duration_ms``) and ``duration_ms``. A record that cannot
be written is a warning and never changes the exit code. The status context
and the event carry no host name.

**Network.** ``gh`` and ``git fetch`` are the only commands that reach the
network; they go through :class:`Shell`, as every other command does, so the
whole run can be driven offline.

**Trust boundary.** ``ci-local`` (and ``harness land``, which runs it) executes
the recipes, hooks and flake of the PR's head with the caller's full
environment, credentials included. Reading the gate at the base protects only
the list of steps, not what the head's recipes do. Run it only on a PR whose
code you would run anyway, never on an untrusted fork PR. As a guard, a PR whose
head is in another repository (``isCrossRepository``) is refused; a branch
pushed to the base repository is trusted as much as its pusher.

**Known limits.** The PR head is fetched as GitHub's ``refs/pull/<pr>/head``.
A step listed twice in ``gate.steps`` runs twice, and the event keeps its last
run, since the ``steps`` map is keyed by step id.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from vig_utils.harness import stamp
from vig_utils.harness.config import load_config
from vig_utils.harness.emit import Stamp, emit
from vig_utils.harness.errors import ConfigError, HarnessError
from vig_utils.harness.source import GitRef

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping

    from vig_utils.harness.config import Config

PROG = "harness ci-local"
EVENT = "harness.ci_local"
FLAKE_MODES = ("direnv", "both")
EXIT_PASS, EXIT_FAIL, EXIT_REFUSED = 0, 1, 2
_STEP_FAILED = 1
SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
_VIEW = {
    "headRefOid": str,
    "baseRefName": str,
    "headRefName": str,
    "isCrossRepository": bool,
}


class ShellError(HarnessError):
    """A command whose output ci-local needs exited non-zero or could not start."""


class Shell:
    """The commands ci-local runs: ``read`` captures, ``call`` streams."""

    def read(self, argv: list[str], cwd: Path) -> str:
        """Run ``argv`` and return its stdout; raise ShellError when it fails."""
        try:
            done = subprocess.run(  # noqa: S603 - argv is built here, never a shell
                argv, cwd=cwd, capture_output=True, text=True, check=False
            )
        except OSError as error:
            raise ShellError([f"{argv[0]}: {error}"]) from error
        if done.returncode:
            detail = done.stderr.strip() or f"exit {done.returncode}"
            raise ShellError([f"{' '.join(argv[:3])}: {detail}"])
        return done.stdout

    def call(self, argv: list[str], cwd: Path, env: Mapping[str, str]) -> int:
        """Run ``argv`` with its output on the terminal; 127 when it cannot start."""
        try:
            return subprocess.run(argv, cwd=cwd, env=env, check=False).returncode  # noqa: S603
        except OSError as error:
            print(f"{PROG}: {argv[0]}: {error}", file=sys.stderr)
            return 127


@dataclass
class Gate:
    """One run's inputs: the PR, its head and base, and the base's gate config."""

    pr: int
    head_sha: str
    base: str
    head_ref: str = ""
    cross_repo: bool = False
    config: Config | None = None
    base_ref: GitRef | None = None
    repo: str = ""
    steps: dict[str, dict[str, int | str]] = field(default_factory=dict)

    @property
    def base_remote(self) -> str:
        return f"origin/{self.base}"

    @property
    def gate(self) -> dict:
        return self.config.harness["gate"]

    def environ(self) -> dict[str, str]:
        """The caller's environment plus the PR context every step reads."""
        return {
            **os.environ,
            "HARNESS_PR": str(self.pr),
            "HARNESS_BASE": self.base_remote,
            "HARNESS_HEAD_SHA": self.head_sha,
        }


def _say(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)


def pr_view(shell: Shell, root: Path, pr: int, fields: Mapping[str, type]) -> dict:
    """``gh pr view --json`` of ``fields``, each checked against its type."""
    view = shell.read(["gh", "pr", "view", str(pr), "--json", ",".join(fields)], root)
    try:
        data = json.loads(view)
    except ValueError as error:
        raise ShellError([f"gh pr view {pr}: not JSON ({error})"]) from error
    if not isinstance(data, dict) or any(
        not isinstance(data.get(key), kind) for key, kind in fields.items()
    ):
        raise ShellError([f"gh pr view {pr}: unexpected output"])
    return data


def resolve(shell: Shell, root: Path, pr: int) -> Gate:
    """The PR's head SHA, head branch and base branch; fetch the base and the head."""
    data = pr_view(shell, root, pr, _VIEW)
    if not SHA.fullmatch(data["headRefOid"]):
        raise ShellError([f"gh pr view {pr}: the head is not a commit SHA"])
    gate = Gate(
        pr,
        data["headRefOid"],
        data["baseRefName"],
        data["headRefName"],
        data["isCrossRepository"],
    )
    shell.read(
        [
            "git",
            "fetch",
            "--quiet",
            "origin",
            f"+refs/heads/{gate.base}:refs/remotes/{gate.base_remote}",
            f"refs/pull/{pr}/head",
        ],
        root,
    )
    return gate


def load_gate(root: Path, gate: Gate) -> None:
    """Read the gate config and ``DEVKIT_REPO`` at the base; fail closed."""
    gate.base_ref = GitRef(root, gate.base_remote)
    gate.config = load_config(gate.base_ref)
    gate.repo = stamp.manifest_value(gate.base_ref, "DEVKIT_REPO", default="")
    if not gate.repo:
        raise ConfigError([f"DEVKIT_REPO unset in .vig-os at {gate.base_remote}"])


def post_status(shell: Shell, root: Path, gate: Gate, state: str) -> None:
    """Post ``gate.local_context`` at the head SHA; raise ShellError on failure."""
    if not gate.repo:
        raise ShellError(["DEVKIT_REPO unset; no commit status can be posted"])
    shell.read(
        [
            "gh",
            "api",
            "--method",
            "POST",
            "-f",
            f"state={state}",
            "-f",
            f"context={gate.gate['local_context']}",
            "-f",
            f"description={len(gate.gate['steps'])} gate steps: {state}",
            f"repos/{gate.repo}/statuses/{gate.head_sha}",
        ],
        root,
    )


@contextlib.contextmanager
def worktree(shell: Shell, root: Path, sha: str) -> Iterator[Path]:
    """A clean detached worktree at ``sha`` in a new temp dir; removed on exit."""
    parent = Path(tempfile.mkdtemp(prefix="harness-ci-local-"))
    path = parent / "wt"
    try:
        shell.read(
            ["git", "worktree", "add", "--quiet", "--detach", str(path), sha], root
        )
        yield path
    finally:
        # Deleting the directory and pruning is `git worktree remove --force`,
        # and also cleans up a worktree whose `add` stopped part way.
        shutil.rmtree(parent, ignore_errors=True)
        with contextlib.suppress(ShellError):
            shell.read(["git", "worktree", "prune"], root)


def step_outcome(code: int) -> str:
    """Exit 0 is pass, exit 1 is fail, anything else is error."""
    return "pass" if code == 0 else "fail" if code == _STEP_FAILED else "error"


def run_steps(shell: Shell, wt: Path, gate: Gate, clock: Callable[[], float]) -> str:
    """Start the dev shell, then run each step until one does not pass."""
    env, develop = gate.environ(), ["nix", "develop", str(wt)]
    if shell.call([*develop, "-c", "true"], wt, env) != 0:
        _say("the dev shell of the head cannot start")
        return "error"
    for step in gate.gate["steps"]:
        started = clock()
        code = shell.call([*develop, "-c", "just", step], wt, env)
        outcome = step_outcome(code)
        gate.steps[step] = {
            "outcome": outcome,
            "duration_ms": int((clock() - started) * 1000),
        }
        _say(f"{step}: {'ok' if outcome == 'pass' else f'{outcome}ed (exit {code})'}")
        if outcome != "pass":
            return outcome
    return "pass"


def gate_run(shell: Shell, root: Path, gate: Gate, clock: Callable[[], float]) -> str:
    """Post pending, run the steps in a fresh worktree, post the final status."""
    outcome = "error"
    try:
        post_status(shell, root, gate, "pending")
        with worktree(shell, root, gate.head_sha) as wt:
            outcome = run_steps(shell, wt, gate, clock)
    finally:
        state = "success" if outcome == "pass" else "failure"
        try:
            post_status(shell, root, gate, state)
        except ShellError as error:
            _say(f"the {state} status cannot be posted: {'; '.join(error.errors)}")
            outcome = "error"
    return outcome


def record(root: Path, gate: Gate, event: str, attributes: dict) -> None:
    """Emit ``event``, stamped from the base; never a verdict."""
    try:
        if gate.base_ref is None:
            raise ConfigError(["the base cannot be read"])
        event_stamp = Stamp.from_config(gate.base_ref)
        lanes = gate.config.harness["events"]["lanes"] if gate.config else []
    except ConfigError as error:
        print(
            f"harness: warning: {event} not recorded: {'; '.join(error.errors)}",
            file=sys.stderr,
        )
        return
    emit(
        root,
        event,
        attributes,
        event_stamp,
        lanes,
        warn=lambda m: print(f"harness: warning: {m}", file=sys.stderr),
    )


def _notice(gate: Gate, duration_ms: int) -> None:
    """Say when the run went over ``batch.gate_target_minutes``; never gates."""
    if gate.config is None:
        return
    target = gate.config.harness["batch"]["gate_target_minutes"]
    if duration_ms > target * 60_000:
        _say(
            f"notice: took {duration_ms / 60_000:.1f} min, over "
            f"batch.gate_target_minutes ({target}); not enforced"
        )


def _gate(shell: Shell, root: Path, gate: Gate, clock: Callable[[], float]) -> str:
    """The run's outcome once the head is known; an error is said, not raised."""
    try:
        load_gate(root, gate)
        mode = stamp.manifest_value(gate.base_ref, "DEVKIT_MODE")
        if gate.cross_repo:
            _say(
                "refused: the PR's head is in a fork; ci-local runs the head's "
                "code with your credentials, so it never runs a fork PR"
            )
            return "refused"
        if mode not in FLAKE_MODES:
            _say(
                f"refused: DEVKIT_MODE={mode} has no flake; ci-local runs in the "
                f"{' and '.join(FLAKE_MODES)} modes, so gate on hosted contexts"
            )
            return "refused"
        return gate_run(shell, root, gate, clock)
    except HarnessError as error:
        for message in error.errors:
            _say(message)
        return "error"


def run_ci_local(
    root: Path,
    pr: int,
    *,
    shell: Shell | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Gate PR ``pr`` locally; exit 0 on pass, 1 on fail or error, 2 when refused."""
    shell = shell or Shell()
    started = clock()
    try:
        gate = resolve(shell, root, pr)
    except ShellError as error:
        for message in error.errors:
            _say(message)
        _say(f"warning: {EVENT} not recorded: the PR's head cannot be resolved")
        return EXIT_FAIL
    outcome = _gate(shell, root, gate, clock)
    duration_ms = int((clock() - started) * 1000)
    _notice(gate, duration_ms)
    attributes = {
        "pr": gate.pr,
        "head_sha": gate.head_sha,
        "outcome": outcome,
        "steps": gate.steps or None,
        "duration_ms": duration_ms,
    }
    record(root, gate, EVENT, attributes)
    _say(outcome.upper() if outcome != "pass" else "OK")
    return {"pass": EXIT_PASS, "refused": EXIT_REFUSED}.get(outcome, EXIT_FAIL)
