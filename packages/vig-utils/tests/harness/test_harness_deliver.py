"""``harness deliver <sha>``: the deliver hook contract (ADR-harness §5, #2122 slice 4).

The hook is a real Python script run as ``deliver.command``; it records what it
was given and exits as the test says.
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest
from harness_fixtures import consumer, git
from vig_utils.harness import deliver, events
from vig_utils.harness.cli import main

HOOK = """\
import json, os, sys
seen = {"argv": sys.argv[1:], "pr": os.environ.get("HARNESS_PR"),
        "settings": sys.stdin.read()}
open(os.environ["HOOK_SEEN"], "w").write(json.dumps(seen))
if os.environ.get("HOOK_REPORT"):
    open(os.environ["HARNESS_DELIVER_REPORT"], "w").write(os.environ["HOOK_REPORT"])
sys.exit(int(os.environ.get("HOOK_EXIT", "0")))
"""


def make(tmp_path: Path, deliver_yaml: str) -> tuple[Path, str]:
    """A repo whose one commit holds ``deliver_yaml``; return it and that commit."""
    root = tmp_path / "repo"
    root.mkdir()
    consumer(root, deliver_yaml)
    (root / ".gitignore").write_text(".harness/\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "trunk")
    return root, git(root, "rev-parse", "HEAD")


@pytest.fixture
def hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The hook script; the path where it records what it saw is HOOK_SEEN."""
    script = tmp_path / "hook.py"
    script.write_text(HOOK)
    seen = tmp_path / "seen.json"
    monkeypatch.setenv("HOOK_SEEN", str(seen))
    monkeypatch.delenv("HOOK_REPORT", raising=False)
    monkeypatch.delenv("HOOK_EXIT", raising=False)
    return seen


def hooked(tmp_path: Path, settings: str = "{}") -> tuple[Path, str]:
    command = shlex.join([sys.executable, str(tmp_path / "hook.py")])
    return make(tmp_path, f"deliver: {{command: '{command}', settings: {settings}}}\n")


def recorded(root: Path) -> dict:
    """The decoded attributes of the only ``harness.deliver`` record."""
    lines = (root / ".harness/events.jsonl").read_text().splitlines()
    assert len(lines) == 1, lines
    events.validate(json.loads(lines[0]))
    record = events.decode(json.loads(lines[0]))["resourceLogs"][0]["scopeLogs"][0]
    assert record["logRecords"][0]["eventName"] == "harness.deliver"
    return record["logRecords"][0]["attributes"]


def test_no_command_is_a_visible_skip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, sha = make(tmp_path, "")
    assert deliver.run_deliver(root, sha) == 0
    assert "no deliver hook is configured" in capsys.readouterr().err
    attributes = recorded(root)
    assert attributes["outcome"] == {"stringValue": "skipped"}
    assert attributes["sha"] == {"stringValue": sha}
    assert "exit_code" not in attributes


def test_a_green_hook_gets_the_sha_the_pr_and_the_settings(
    tmp_path: Path, hook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, sha = hooked(tmp_path, "{env: staging, n: 2}")
    monkeypatch.setenv("HOOK_REPORT", '{"artifacts": 3, "size_mb": 1.5}')
    assert deliver.run_deliver(root, sha, pr=7) == 0
    seen = json.loads(hook.read_text())
    assert seen["argv"] == [sha]
    assert seen["pr"] == "7"
    assert json.loads(seen["settings"]) == {"env": "staging", "n": 2}
    attributes = recorded(root)
    assert attributes["outcome"] == {"stringValue": "green"}
    assert attributes["exit_code"] == {"intValue": 0}
    assert attributes["report"] == {
        "kvlistValue": {"artifacts": {"intValue": 3}, "size_mb": {"doubleValue": 1.5}}
    }


def test_without_a_pr_harness_pr_is_unset(
    tmp_path: Path, hook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HARNESS_PR", "99")
    root, sha = hooked(tmp_path)
    assert deliver.run_deliver(root, sha) == 0
    assert json.loads(hook.read_text())["pr"] is None


@pytest.mark.parametrize(("code", "outcome"), [(1, "red"), (3, "error")])
def test_exit_1_is_red_and_any_other_exit_an_error(
    tmp_path: Path, hook: Path, monkeypatch: pytest.MonkeyPatch, code, outcome
) -> None:
    monkeypatch.setenv("HOOK_EXIT", str(code))
    root, sha = hooked(tmp_path)
    assert deliver.run_deliver(root, sha) == 1
    assert recorded(root)["outcome"] == {"stringValue": outcome}
    assert recorded(root)["exit_code"] == {"intValue": code}


def test_a_command_that_cannot_start_is_an_error(tmp_path: Path) -> None:
    root, sha = make(tmp_path, "deliver: {command: ./no-such-hook}\n")
    assert deliver.run_deliver(root, sha) == 1
    assert recorded(root)["outcome"] == {"stringValue": "error"}


@pytest.mark.parametrize(
    "report",
    [
        '{"size": "big"}',
        '{"ok": true}',
        '{"Bad-Key": 1}',
        '{"nested": {"a": 1}}',
        "[1, 2]",
        "{not json",
        '{"x": NaN}',
        json.dumps({f"k{n}": n for n in range(33)}),
        json.dumps({"huge": 2**63}),
        json.dumps({"tiny": -(2**63) - 1}),
        json.dumps({"a" + "b" * 32: 1}),
        '{"ok-x": 1}',
        '{"n": 1' + " " * 64 * 1024 + "}",
    ],
)
def test_a_bad_report_is_dropped_and_the_verdict_stands(
    tmp_path: Path,
    hook: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    report: str,
) -> None:
    monkeypatch.setenv("HOOK_REPORT", report)
    root, sha = hooked(tmp_path)
    assert deliver.run_deliver(root, sha) == 0
    attributes = recorded(root)
    assert attributes["outcome"] == {"stringValue": "green"}
    assert "report" not in attributes
    assert "report dropped" in capsys.readouterr().err


def test_the_int64_bounds_are_kept(
    tmp_path: Path, hook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOOK_REPORT", json.dumps({"hi": 2**63 - 1, "lo": -(2**63)}))
    root, sha = hooked(tmp_path)
    assert deliver.run_deliver(root, sha) == 0
    assert recorded(root)["report"]["kvlistValue"] == {
        "hi": {"intValue": 2**63 - 1},
        "lo": {"intValue": -(2**63)},
    }


def test_a_report_of_exactly_64_kib_is_kept(
    tmp_path: Path, hook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    head = '{"n": 1'
    monkeypatch.setenv("HOOK_REPORT", head + " " * (64 * 1024 - len(head) - 1) + "}")
    root, sha = hooked(tmp_path)
    assert deliver.run_deliver(root, sha) == 0
    assert recorded(root)["report"] == {"kvlistValue": {"n": {"intValue": 1}}}


def test_32_report_keys_are_kept(
    tmp_path: Path, hook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOOK_REPORT", json.dumps({f"k{n}": n for n in range(32)}))
    root, sha = hooked(tmp_path)
    assert deliver.run_deliver(root, sha) == 0
    assert len(recorded(root)["report"]["kvlistValue"]) == 32


def test_the_command_comes_from_the_delivered_commit(tmp_path: Path) -> None:
    root, sha = make(tmp_path, "deliver: {command: 'false'}\n")
    harness = root / "docs/process/harness.yaml"
    harness.write_text(harness.read_text().replace("'false'", "'true'"))
    assert deliver.run_deliver(root, sha) == 1


def test_the_hook_runs_from_a_checkout_of_the_delivered_commit(
    tmp_path: Path, hook: Path
) -> None:
    root, _ = make(tmp_path, "deliver: {command: ./deliver.sh}\n")
    script = root / "deliver.sh"
    script.write_text('#!/bin/sh\nprintf "at-sha %s" "$PWD" > "$HOOK_SEEN"\n')
    script.chmod(0o755)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the hook")
    sha = git(root, "rev-parse", "HEAD")
    script.write_text('#!/bin/sh\necho working-tree > "$HOOK_SEEN"\n')
    assert deliver.run_deliver(root, sha) == 0
    word, cwd = hook.read_text().split(" ", 1)
    assert word == "at-sha"
    assert not Path(cwd).is_relative_to(root)
    assert not Path(cwd).exists()
    assert cwd not in git(root, "worktree", "list")


def test_an_unknown_sha_is_an_error_without_an_event(tmp_path: Path) -> None:
    root, _ = make(tmp_path, "")
    assert deliver.run_deliver(root, "e" * 40) == 1
    assert not (root / ".harness/events.jsonl").exists()


def test_the_cli_dispatches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    monkeypatch.setattr(
        "vig_utils.harness.cli.run_deliver",
        lambda root, sha, pr: seen.append((root, sha, pr)) or 0,
    )
    assert main(["deliver", "a" * 40, "--pr", "3", "--root", str(tmp_path)]) == 0
    assert seen == [(tmp_path, "a" * 40, 3)]


@pytest.mark.parametrize("sha", ["abc123", "A" * 40, "main"])
def test_the_cli_takes_a_full_sha_only(sha: str) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["deliver", sha])
    assert raised.value.code == 2
