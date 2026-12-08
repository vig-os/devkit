"""``harness land <pr>``: eligibility, the gate, the merge (ADR-harness §5, #2122 slice 4).

``gh`` and ``git fetch`` go through a fake :class:`cilocal.Shell`; every other
git command is real. The fake's ``gh pr merge`` writes a real squash commit onto
``origin/<base>``, so ``deliver`` reads its config at a real merge commit.
``ci-local`` has its own tests; here a stub stands in for it.
"""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from harness_fixtures import consumer, git
from vig_utils.harness import cilocal, events, land
from vig_utils.harness.cli import main

if TYPE_CHECKING:
    from pathlib import Path

PR = 42
MANIFEST = "DEVKIT_VERSION=2.0.0\nDEVKIT_REPO=owner/name\nDEVKIT_MODE=direnv\n"


def run_(name: str, conclusion: str = "success", status: str = "completed", id_=1):
    return {"name": name, "status": status, "conclusion": conclusion, "id": id_}


class FakeGh:
    """Answer gh and git fetch from a script; run every other git for real."""

    def __init__(self, root: Path, base: str = "dev", head_ref: str = "feature/1-x"):
        self.root = root
        self.head = git(root, "rev-parse", "HEAD")
        self.view = {
            "headRefOid": self.head,
            "baseRefName": base,
            "headRefName": head_ref,
            "isCrossRepository": False,
        }
        self.moved_to = ""
        self.check_runs = [run_("CI Summary")]
        self.statuses: list[dict] = []
        self.merge_fails = False
        self.merges: list[list[str]] = []
        self.merge_sha = ""
        self.after_merge: dict | None = None  # what gh reports after the merge
        self.views = 0

    def read(self, argv: list[str], cwd: Path) -> str:
        if argv[:3] == ["gh", "pr", "view"]:
            return self._view(argv)
        if argv[:3] == ["gh", "pr", "merge"]:
            return self._merge(argv)
        if argv[:2] == ["gh", "api"]:
            assert f"repos/owner/name/commits/{self.head}/" in argv[-3], argv
            rows = self.check_runs if "check-runs" in argv[-3] else self.statuses
            return "".join(json.dumps(row) + "\n" for row in rows)
        if argv[:2] == ["git", "fetch"]:
            return ""
        assert argv[0] == "git", argv
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
        if done.returncode:
            raise cilocal.ShellError([done.stderr.strip()])
        return done.stdout

    def _view(self, argv: list[str]) -> str:
        self.views += 1
        view = dict(self.view)
        if self.moved_to and self.views > 1:
            view["headRefOid"] = self.moved_to
        if self.merge_sha:
            merged = {"state": "MERGED", "mergeCommit": {"oid": self.merge_sha}}
            view |= merged if self.after_merge is None else self.after_merge
        fields = argv[argv.index("--json") + 1].split(",")
        return json.dumps({field: view.get(field) for field in fields})

    def _merge(self, argv: list[str]) -> str:
        if self.merge_fails:
            raise cilocal.ShellError(["gh pr merge: the pull request is not mergeable"])
        self.merges.append(argv)
        trunk = f"refs/remotes/origin/{self.view['baseRefName']}"
        self.merge_sha = git(
            self.root, "commit-tree", "HEAD^{tree}", "-p", trunk, "-m", "squash"
        )
        git(self.root, "update-ref", trunk, self.merge_sha)
        return ""


def make(tmp_path: Path, extra: str = "", manifest: str = MANIFEST) -> Path:
    """A repo whose ``origin/dev`` and ``origin/main`` hold the config; HEAD is the PR."""
    root = tmp_path / "repo"
    root.mkdir()
    consumer(root, extra, **{".vig-os": manifest})
    (root / ".gitignore").write_text(".harness/\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    for base in ("dev", "main", "other"):
        git(root, "update-ref", f"refs/remotes/origin/{base}", "HEAD")
    (root / "feature.txt").write_text("change\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "head")
    return root


@pytest.fixture(autouse=True)
def ci_local(monkeypatch: pytest.MonkeyPatch) -> dict:
    """ci-local exits ``code`` (default 0); record each PR it ran for."""
    state = {"code": 0, "ran": []}

    def stub(_root, pr, *, shell, clock):
        state["ran"].append(pr)
        return state["code"]

    monkeypatch.setattr(cilocal, "run_ci_local", stub)
    return state


def run(root: Path, gh: FakeGh) -> int:
    return land.run_land(root, PR, shell=gh, clock=lambda: 0.0)


def records(root: Path) -> dict[str, dict]:
    """The decoded attributes of each recorded event, by event name."""
    found = {}
    for line in (root / ".harness/events.jsonl").read_text().splitlines():
        events.validate(json.loads(line))
        scope = events.decode(json.loads(line))["resourceLogs"][0]["scopeLogs"][0]
        record = scope["logRecords"][0]
        found[record["eventName"]] = {
            key: next(iter(value.values()))
            for key, value in record["attributes"].items()
        }
    return found


# --- eligibility (ADR-harness §5 table) -----------------------------------------


@pytest.mark.parametrize(
    ("workflow", "base", "head", "refusal"),
    [
        ("gitflow", "dev", "feature/1-x", None),
        ("gitflow", "dev", "bugfix/1-x", None),
        ("gitflow", "dev", "chore/plan-next", None),
        ("gitflow", "main", "feature/1-x", "base"),
        ("gitflow", "release/1.2.3", "feature/1-x", "base"),
        ("gitflow", "dev", "release/1.2.3", "release_train"),
        ("gitflow", "main", "release/1.2.3", "release_train"),
        ("gitflow", "dev", "chore/sync-main-to-dev-1.2.3", "release_train"),
        ("gitflow", "dev", "docs/1-x", "head_type"),
        ("gitflow", "dev", "feature", "head_type"),
        ("trunk", "main", "feature/1-x", None),
        ("trunk", "main", "chore/plan-next", None),
        ("trunk", "dev", "feature/1-x", "base"),
        ("trunk", "main", "release/1.2.3", "release_train"),
        ("trunk", "main", "chore/sync-main-to-dev-1", "release_train"),
        ("trunk", "main", "hotfix/1-x", "head_type"),
    ],
)
def test_eligibility_by_workflow_base_and_head_type(workflow, base, head, refusal):
    types = ("feature", "bugfix", "chore")
    assert land.refusal(workflow, base, head, types, cross_repo=False) == refusal


def test_head_types_narrow_but_never_reopen_the_train():
    assert land.refusal("gitflow", "dev", "chore/x", ("feature",), False) == "head_type"
    sync = "chore/sync-main-to-dev-1"
    assert land.refusal("gitflow", "dev", sync, ("chore",), False) == "release_train"


def test_a_fork_is_refused_before_anything_else():
    assert land.refusal("gitflow", "main", "release/1", ("feature",), True) == "fork"


# --- the landing ------------------------------------------------------------------


def test_lands_a_green_topic_pr(tmp_path: Path, ci_local: dict) -> None:
    root = make(tmp_path)
    # The PR's own config change never applies: land reads the base's.
    harness = root / "docs/process/harness.yaml"
    harness.write_text(harness.read_text() + "gate: {merge_method: merge}\n")
    git(root, "commit", "-qam", "change the merge method in the PR")
    gh = FakeGh(root)
    assert run(root, gh) == 0
    assert gh.merges == [
        ["gh", "pr", "merge", str(PR), "--match-head-commit", gh.head, "--squash"]
    ]
    assert ci_local["ran"] == []  # the default gate.contexts has no local context
    event = records(root)["harness.land"]
    assert event == {
        "pr": PR,
        "head_sha": gh.head,
        "merge_sha": gh.merge_sha,
        "outcome": "merged",
        "base": "dev",
        "gate_wait_ms": 0,
    }
    assert gh.merge_sha != gh.head
    assert records(root)["harness.deliver"]["sha"] == gh.merge_sha


def test_merges_with_the_configured_method(tmp_path: Path) -> None:
    root = make(tmp_path, "gate: {merge_method: rebase}\n")
    gh = FakeGh(root)
    assert run(root, gh) == 0
    assert gh.merges[0][-1] == "--rebase"


def test_trunk_mode_lands_into_main(tmp_path: Path) -> None:
    root = make(tmp_path, manifest=MANIFEST + "DEVKIT_WORKFLOW=trunk\n")
    gh = FakeGh(root, base="main")
    assert run(root, gh) == 0
    assert records(root)["harness.land"]["base"] == "main"


def test_an_empty_workflow_is_gitflow(tmp_path: Path) -> None:
    root = make(tmp_path, manifest=MANIFEST + "DEVKIT_WORKFLOW=\n")
    gh = FakeGh(root, base="main")
    assert run(root, gh) == 2
    assert records(root)["harness.land"]["refusal"] == "base"


def test_an_unknown_workflow_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path, manifest=MANIFEST + "DEVKIT_WORKFLOW=ring\n")
    gh = FakeGh(root)
    assert run(root, gh) == 1
    assert gh.merges == []
    assert "DEVKIT_WORKFLOW" in capsys.readouterr().err
    assert records(root)["harness.land"]["outcome"] == "error"


@pytest.mark.parametrize(
    ("base", "head", "cross", "refusal", "base_class"),
    [
        ("main", "feature/1-x", False, "base", "main"),
        ("other", "feature/1-x", False, "base", "other"),
        ("dev", "release/1.2.3", False, "release_train", "dev"),
        ("dev", "feature/1-x", True, "fork", "dev"),
    ],
)
def test_a_refusal_merges_nothing_and_exits_2(  # noqa: PLR0913
    tmp_path: Path, ci_local: dict, base, head, cross, refusal, base_class
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root, base=base, head_ref=head)
    gh.view["isCrossRepository"] = cross
    assert run(root, gh) == 2
    assert gh.merges == []
    assert ci_local["ran"] == []
    event = records(root)["harness.land"]
    assert (event["outcome"], event["refusal"], event["base"]) == (
        "refused",
        refusal,
        base_class,
    )
    assert "harness.deliver" not in records(root)


# --- the gate at the exact head ----------------------------------------------------


@pytest.mark.parametrize(
    "check_runs",
    [
        [],
        [run_("CI Summary", "failure")],
        [run_("CI Summary", None, "in_progress")],
        [run_("CI Summary", "neutral")],
        [run_("CI Summary", id_=1), run_("CI Summary", "failure", id_=2)],
        [run_("Other")],
    ],
)
def test_a_context_that_has_not_passed_is_gate_red(
    tmp_path: Path, check_runs: list, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.check_runs = check_runs
    assert run(root, gh) == 1
    assert gh.merges == []
    assert records(root)["harness.land"]["outcome"] == "gate_red"
    assert "CI Summary" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("check_runs", "statuses"),
    [
        ([run_("CI Summary", None, "in_progress")], []),
        ([run_("CI Summary", None, "queued")], []),
        ([], [{"context": "CI Summary", "state": "pending"}]),
    ],
)
def test_a_pending_gate_says_it_is_still_running(
    tmp_path: Path, check_runs, statuses, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.check_runs, gh.statuses = check_runs, statuses
    assert run(root, gh) == 1
    assert gh.merges == []
    assert records(root)["harness.land"]["outcome"] == "gate_red"
    err = capsys.readouterr().err
    assert "gate still running" in err
    assert "re-run land when it settles" in err
    assert "gate red" not in err


def test_a_failed_context_is_red_not_pending(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.check_runs = [run_("CI Summary", "failure")]
    assert run(root, gh) == 1
    err = capsys.readouterr().err
    assert "gate red" in err
    assert "still running" not in err


def test_a_failure_wins_over_pending_for_the_same_context(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.check_runs = [run_("CI Summary", None, "in_progress")]
    gh.statuses = [{"context": "CI Summary", "state": "failure"}]
    assert run(root, gh) == 1
    err = capsys.readouterr().err
    assert "gate red" in err
    assert "still running" not in err


def test_the_newest_run_of_a_check_decides(tmp_path: Path) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.check_runs = [run_("CI Summary", "failure", id_=1), run_("CI Summary", id_=2)]
    assert run(root, gh) == 0


def test_a_commit_status_context_counts(tmp_path: Path) -> None:
    root = make(tmp_path, 'gate: {contexts: ["CI Summary", "ext/scan"]}\n')
    gh = FakeGh(root)
    gh.statuses = [{"context": "ext/scan", "state": "pending"}]
    assert run(root, gh) == 1
    gh.statuses = [{"context": "ext/scan", "state": "success"}]
    gh.merge_sha = ""
    assert run(root, gh) == 0


def test_a_context_present_as_both_must_pass_as_both(tmp_path: Path) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.statuses = [{"context": "CI Summary", "state": "failure"}]
    assert run(root, gh) == 1
    assert gh.merges == []


def test_a_passing_status_does_not_cover_a_failed_newest_run(tmp_path: Path) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.statuses = [{"context": "CI Summary", "state": "success"}]
    gh.check_runs = [run_("CI Summary", id_=1), run_("CI Summary", "failure", id_=2)]
    assert run(root, gh) == 1
    assert gh.merges == []
    assert records(root)["harness.land"]["outcome"] == "gate_red"


def test_a_passing_status_does_not_cover_a_running_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.statuses = [{"context": "CI Summary", "state": "success"}]
    gh.check_runs = [run_("CI Summary", None, "in_progress")]
    assert run(root, gh) == 1
    assert gh.merges == []
    assert "gate still running" in capsys.readouterr().err


def test_a_listed_local_context_runs_ci_local_first(
    tmp_path: Path, ci_local: dict
) -> None:
    root = make(tmp_path, 'gate: {contexts: ["CI Summary", "harness/ci-local"]}\n')
    gh = FakeGh(root)
    gh.statuses = [{"context": "harness/ci-local", "state": "success"}]
    assert run(root, gh) == 0
    assert ci_local["ran"] == [PR]


def test_a_failed_ci_local_is_gate_red_whatever_the_statuses_say(
    tmp_path: Path, ci_local: dict
) -> None:
    root = make(tmp_path, 'gate: {contexts: ["CI Summary", "harness/ci-local"]}\n')
    gh = FakeGh(root)
    gh.statuses = [{"context": "harness/ci-local", "state": "success"}]
    ci_local["code"] = 1
    assert run(root, gh) == 1
    assert gh.merges == []
    assert records(root)["harness.land"]["outcome"] == "gate_red"


def test_unparsable_gate_output_is_an_error(tmp_path: Path) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.check_runs = ["not an object"]
    assert run(root, gh) == 1
    assert gh.merges == []
    assert records(root)["harness.land"]["outcome"] == "error"


# --- after the gate -------------------------------------------------------------------


def test_a_moved_head_is_refused_as_head_moved(tmp_path: Path) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.moved_to = "f" * 40
    assert run(root, gh) == 1
    assert gh.merges == []
    assert records(root)["harness.land"]["outcome"] == "head_moved"


def test_a_failed_merge_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.merge_fails = True
    assert run(root, gh) == 1
    event = records(root)["harness.land"]
    assert event["outcome"] == "error"
    assert "merge_sha" not in event
    assert "not mergeable" in capsys.readouterr().err
    assert "harness.deliver" not in records(root)


@pytest.mark.parametrize(
    "after_merge",
    [
        {"state": "OPEN", "mergeCommit": None},  # queued, as by a merge queue
        {"state": "OPEN", "mergeCommit": {"oid": "b" * 40}},
        {"state": "MERGED", "mergeCommit": {"oid": "not-a-sha"}},
    ],
)
def test_an_unconfirmed_merge_is_an_error_and_delivers_nothing(
    tmp_path: Path, after_merge: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.after_merge = after_merge
    assert run(root, gh) == 1
    assert len(gh.merges) == 1
    event = records(root)["harness.land"]
    assert event["outcome"] == "error"
    assert "merge_sha" not in event
    assert "harness.deliver" not in records(root)
    assert f"gh pr view {PR}" in capsys.readouterr().err


def test_a_red_delivery_keeps_the_merge_and_exits_1(tmp_path: Path) -> None:
    root = make(tmp_path, "deliver: {command: 'false'}\n")
    gh = FakeGh(root)
    assert run(root, gh) == 1
    assert records(root)["harness.land"]["outcome"] == "merged"
    assert records(root)["harness.deliver"]["outcome"] == "red"


def test_an_unresolvable_pr_fails_without_an_event(tmp_path: Path) -> None:
    root = make(tmp_path)
    gh = FakeGh(root)
    gh.view = {"headRefOid": gh.head}  # gh's answer lacks the fields land asks for
    assert run(root, gh) == 1
    assert not (root / ".harness/events.jsonl").exists()


# --- the CLI -------------------------------------------------------------------------


def test_the_cli_dispatches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    monkeypatch.setattr(
        "vig_utils.harness.cli.run_land", lambda root, pr: seen.append((root, pr)) or 0
    )
    assert main(["land", "7", "--root", str(tmp_path)]) == 0
    assert seen == [(tmp_path, 7)]
