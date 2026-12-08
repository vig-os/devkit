"""``harness ci-local <pr>``: the local gate (ADR-harness §5, #2122 slice 3).

The effects that leave the machine (``gh`` and ``git fetch``) and the dev shell
(``nix develop``) go through a fake :class:`Shell`; every other git command is
real, so the detached worktree, its head and its removal are the real thing.
A socket guard proves the run never opens a network connection.
"""

from __future__ import annotations

import json
import socket
import subprocess
from pathlib import Path

import pytest
from harness_fixtures import consumer, git
from vig_utils.harness import cilocal, events
from vig_utils.harness.cli import main

PR = 42
MANIFEST = "DEVKIT_VERSION=2.0.0\nDEVKIT_REPO=owner/name\nDEVKIT_MODE={mode}\n"
STEPS = ("lint", "test", "harness-check")
MISSING = object()


class FakeShell:
    """Answer gh, git fetch and nix from a script; run every other git for real."""

    def __init__(self, root: Path, codes: dict[str, int] | None = None) -> None:
        self.root = root
        self.head = git(root, "rev-parse", "HEAD")
        self.codes = codes or {}
        self.probe = 0
        self.status_fails: set[str] = set()
        self.view_fails = False
        self.cross_repo = False
        self.view: dict[str, object] = {}
        self.reads: list[list[str]] = []
        self.calls: list[tuple[list[str], Path, dict[str, str]]] = []
        self.statuses: list[dict[str, str]] = []
        self.worktrees: list[Path] = []

    def read(self, argv: list[str], cwd: Path) -> str:
        self.reads.append(argv)
        if argv[:3] == ["gh", "pr", "view"]:
            if self.view_fails:
                raise cilocal.ShellError(["gh pr view failed"])
            view = {
                "headRefOid": self.head,
                "baseRefName": "base",
                "headRefName": "feature/1-x",
                "isCrossRepository": self.cross_repo,
                **self.view,
            }
            # Answer only the fields asked for, as gh does.
            asked = argv[argv.index("--json") + 1].split(",")
            return json.dumps(
                {k: view[k] for k in asked if k in view and view[k] is not MISSING}
            )
        if argv[:2] == ["gh", "api"]:
            fields = dict(a.split("=", 1) for a in argv if "=" in a)
            if fields["state"] in self.status_fails:
                raise cilocal.ShellError(["gh api failed"])
            self.statuses.append({"endpoint": argv[-1], **fields})
            return ""
        if argv[:2] == ["git", "fetch"]:
            return ""
        assert argv[0] == "git", argv
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
        if done.returncode:
            raise cilocal.ShellError([done.stderr.strip()])
        return done.stdout

    def call(self, argv: list[str], cwd: Path, env: dict[str, str]) -> int:
        assert argv[:2] == ["nix", "develop"], argv
        wt = Path(argv[2])
        assert cwd == wt
        assert git(wt, "rev-parse", "HEAD") == self.head
        self.worktrees.append(wt)
        harness_env = {k: v for k, v in env.items() if k.startswith("HARNESS_")}
        self.calls.append((argv[3:], cwd, harness_env))
        if argv[3:] == ["-c", "true"]:
            return self.probe
        return self.codes.get(argv[-1], 0)

    @property
    def steps_run(self) -> list[str]:
        return [argv[-1] for argv, _, _ in self.calls if argv[1] == "just"]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("ci-local opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def make(
    tmp_path: Path, mode: str = "direnv", extra: str = "", manifest: str = MANIFEST
) -> Path:
    """A repo whose ``origin/base`` holds the gate config; HEAD is the PR head."""
    root = tmp_path / "repo"
    root.mkdir()
    gate = f"gate: {{steps: [{', '.join(STEPS)}]}}\nbatch: {{gate_target_minutes: 1}}\n"
    consumer(root, gate + extra, **{".vig-os": manifest.format(mode=mode)})
    (root / ".gitignore").write_text(".harness/\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "update-ref", "refs/remotes/origin/base", "HEAD")
    (root / "feature.txt").write_text("change\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "head")
    return root


def ticks(*seconds: float):
    """A monotonic clock reading ``seconds`` in turn, then the last one forever.

    ci-local reads it once at the start, before and after each step, and once
    at the end.
    """
    values = list(seconds)
    return lambda: values.pop(0) if len(values) > 1 else values[0]


def run(root: Path, shell: FakeShell, clock=None) -> int:
    return cilocal.run_ci_local(root, PR, shell=shell, clock=clock or ticks(0, 5))


def event(root: Path) -> dict:
    """The decoded attributes of the only ``harness.ci_local`` record."""
    lines = (root / ".harness/events.jsonl").read_text().splitlines()
    assert len(lines) == 1, lines
    doc = events.decode(json.loads(lines[0]))
    events.validate(json.loads(lines[0]))
    record = doc["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
    assert record["eventName"] == "harness.ci_local"
    return record["attributes"]


def outcomes(attributes: dict) -> dict[str, str]:
    steps = attributes.get("steps", {}).get("kvlistValue", {})
    return {
        step: value["kvlistValue"]["outcome"]["stringValue"]
        for step, value in steps.items()
    }


# --- the passing run ------------------------------------------------------------


def test_runs_the_steps_in_order_in_the_heads_dev_shell(tmp_path: Path) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    assert run(root, shell) == 0
    assert [argv for argv, _, _ in shell.calls] == [
        ["-c", "true"],
        *(["-c", "just", step] for step in STEPS),
    ]
    assert len(set(shell.worktrees)) == 1
    worktree = shell.worktrees[0]
    assert not worktree.is_relative_to(root)
    assert not worktree.exists()
    assert str(worktree) not in git(root, "worktree", "list")


def test_every_step_gets_the_pr_context(tmp_path: Path) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    assert run(root, shell) == 0
    context = {
        "HARNESS_PR": str(PR),
        "HARNESS_BASE": "origin/base",
        "HARNESS_HEAD_SHA": shell.head,
    }
    assert [env for _, _, env in shell.calls] == [context] * (len(STEPS) + 1)


def test_posts_pending_then_success_at_the_head(tmp_path: Path) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    assert run(root, shell) == 0
    endpoint = f"repos/owner/name/statuses/{shell.head}"
    assert [(s["endpoint"], s["state"], s["context"]) for s in shell.statuses] == [
        (endpoint, "pending", "harness/ci-local"),
        (endpoint, "success", "harness/ci-local"),
    ]


def test_fetches_the_base_and_the_pr_head(tmp_path: Path) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    run(root, shell)
    fetch = next(argv for argv in shell.reads if argv[:2] == ["git", "fetch"])
    assert "+refs/heads/base:refs/remotes/origin/base" in fetch
    assert f"refs/pull/{PR}/head" in fetch


def test_the_pass_event_decodes(tmp_path: Path) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    assert run(root, shell, ticks(0, 1, 2, 3, 4, 7.5)) == 0
    attributes = event(root)
    assert attributes["pr"] == {"intValue": PR}
    assert attributes["head_sha"] == {"stringValue": shell.head}
    assert attributes["outcome"] == {"stringValue": "pass"}
    assert attributes["duration_ms"] == {"intValue": 7500}
    assert outcomes(attributes) == dict.fromkeys(STEPS, "pass")
    lint = attributes["steps"]["kvlistValue"]["lint"]["kvlistValue"]
    assert lint["duration_ms"] == {"intValue": 1000}


def test_the_gate_comes_from_the_base_not_the_change(tmp_path: Path) -> None:
    root = make(tmp_path)
    harness = root / "docs/process/harness.yaml"
    harness.write_text(harness.read_text().replace("lint, test, ", ""))
    git(root, "commit", "-qam", "drop steps in the PR")
    shell = FakeShell(root)
    assert run(root, shell) == 0
    assert shell.steps_run == list(STEPS)


# --- failing closed -------------------------------------------------------------


def test_a_step_that_exits_1_fails_and_stops_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    shell = FakeShell(root, {"test": 1})
    assert run(root, shell) == 1
    assert shell.steps_run == ["lint", "test"]
    assert outcomes(event(root)) == {"lint": "pass", "test": "fail"}
    assert event(root)["outcome"] == {"stringValue": "fail"}
    assert [s["state"] for s in shell.statuses] == ["pending", "failure"]
    assert "test: failed (exit 1)" in capsys.readouterr().err
    assert not shell.worktrees[0].exists()


@pytest.mark.parametrize("code", [2, 127, -9])
def test_any_other_non_zero_exit_is_an_error(tmp_path: Path, code: int) -> None:
    root = make(tmp_path)
    shell = FakeShell(root, {"lint": code})
    assert run(root, shell) == 1
    assert outcomes(event(root)) == {"lint": "error"}
    assert event(root)["outcome"] == {"stringValue": "error"}
    assert [s["state"] for s in shell.statuses] == ["pending", "failure"]


def test_a_dev_shell_that_cannot_start_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    shell.probe = 1
    assert run(root, shell) == 1
    assert shell.steps_run == []
    assert event(root)["outcome"] == {"stringValue": "error"}
    assert "steps" not in event(root)
    assert "dev shell" in capsys.readouterr().err
    assert [s["state"] for s in shell.statuses] == ["pending", "failure"]


@pytest.mark.parametrize("mode", ["devcontainer", "bare"])
def test_refuses_without_a_flake(
    tmp_path: Path, mode: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path, mode=mode)
    shell = FakeShell(root)
    assert run(root, shell) == 2
    assert shell.calls == []
    assert shell.statuses == []
    assert event(root)["outcome"] == {"stringValue": "refused"}
    assert f"DEVKIT_MODE={mode}" in capsys.readouterr().err


def test_refuses_a_fork_pr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    shell.cross_repo = True
    assert run(root, shell) == 2
    assert shell.calls == []
    assert shell.statuses == []
    assert event(root)["outcome"] == {"stringValue": "refused"}
    assert "fork" in capsys.readouterr().err


def test_an_unset_devkit_repo_fails_before_any_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path, manifest="DEVKIT_VERSION=2.0.0\nDEVKIT_MODE={mode}\n")
    shell = FakeShell(root)
    assert run(root, shell) == 1
    assert shell.statuses == []
    assert shell.calls == []
    assert "DEVKIT_REPO unset" in capsys.readouterr().err


def test_post_status_refuses_an_empty_repo(tmp_path: Path) -> None:
    gate = cilocal.Gate(PR, "a" * 40, "base", repo="")
    with pytest.raises(cilocal.ShellError, match="DEVKIT_REPO unset"):
        cilocal.post_status(FakeShell(make(tmp_path)), tmp_path, gate, "pending")


def test_an_unresolvable_pr_fails_without_an_event(tmp_path: Path) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    shell.view_fails = True
    assert run(root, shell) == 1
    assert shell.calls == []
    assert not (root / ".harness/events.jsonl").exists()


@pytest.mark.parametrize("value", [MISSING, None, "true"])
def test_a_malformed_cross_repository_flag_fails_closed(
    tmp_path: Path, value: object
) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    shell.view = {"isCrossRepository": value}
    assert run(root, shell) == 1
    assert shell.statuses == []
    assert shell.calls == []


def test_a_head_that_is_not_a_sha_fails_without_an_event(tmp_path: Path) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    shell.head = "main"
    assert run(root, shell) == 1
    assert shell.calls == []
    assert not (root / ".harness/events.jsonl").exists()


def test_invalid_base_config_is_an_error(tmp_path: Path) -> None:
    root = make(tmp_path, extra="bogus_key: 1\n")
    shell = FakeShell(root)
    assert run(root, shell) == 1
    assert shell.calls == []
    assert shell.statuses == []


@pytest.mark.parametrize("state", ["pending", "success"])
def test_a_status_that_cannot_be_posted_is_an_error(tmp_path: Path, state: str) -> None:
    root = make(tmp_path)
    shell = FakeShell(root)
    shell.status_fails = {state}
    assert run(root, shell) == 1
    assert event(root)["outcome"] == {"stringValue": "error"}
    if state == "pending":
        assert shell.calls == []


# --- never gating -----------------------------------------------------------------


def test_telemetry_never_gates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    (root / ".harness").write_text("a file where the sink directory belongs\n")
    assert run(root, FakeShell(root)) == 0
    assert "harness.ci_local not recorded" in capsys.readouterr().err


def test_over_the_gate_target_is_a_notice_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    assert run(root, FakeShell(root), ticks(0, 61)) == 0
    err = capsys.readouterr().err
    assert "over batch.gate_target_minutes (1)" in err
    assert "not enforced" in err
    assert event(root)["duration_ms"] == {"intValue": 61000}


def test_within_the_gate_target_prints_no_notice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    assert run(root, FakeShell(root), ticks(0, 60)) == 0
    assert "gate_target_minutes" not in capsys.readouterr().err


# --- the CLI --------------------------------------------------------------------


def test_the_cli_dispatches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    monkeypatch.setattr(
        "vig_utils.harness.cli.run_ci_local",
        lambda root, pr: seen.append((root, pr)) or 0,
    )
    assert main(["ci-local", "7", "--root", str(tmp_path)]) == 0
    assert seen == [(tmp_path, 7)]


@pytest.mark.parametrize("pr", ["abc", "0"])
def test_the_cli_rejects_a_bad_pr_number(pr: str) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["ci-local", pr])
    assert raised.value.code == 2
