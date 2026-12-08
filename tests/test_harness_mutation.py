"""Tests for scripts/harness_mutation.py, the harness mutation floor (#2121).

ADR-harness §8: mutation testing over the guard modules runs as a CI job on
changes under ``vig_utils/harness/``; #2121 records the baseline kill rate,
which acts as a floor that only moves up. These cases pin the three decisions
the job makes: whether a change is in scope, the kill rate it computes from
mutmut's stats, and the floor it holds the rate (and the floor itself) to.

Refs: #2121
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.workflow_scaffold import load_workflow, run_text_of_job

ROOT = Path(__file__).resolve().parent.parent
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _load():
    spec = importlib.util.spec_from_file_location(
        "harness_mutation", ROOT / "scripts" / "harness_mutation.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["harness_mutation"] = module
    spec.loader.exec_module(module)
    return module


hm = _load()


def stats(**counts: int) -> dict:
    """A mutmut-cicd-stats.json payload; unnamed counts are zero."""
    keys = (
        "killed",
        "survived",
        "total",
        "no_tests",
        "skipped",
        "suspicious",
        "timeout",
        "check_was_interrupted_by_user",
        "segfault",
    )
    return {key: counts.get(key, 0) for key in keys}


# --- scope ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "packages/vig-utils/src/vig_utils/harness/prcheck.py",
        "packages/vig-utils/src/vig_utils/harness/schemas/x.json",
        "packages/vig-utils/tests/harness/test_harness_prbody.py",
        "packages/vig-utils/tests/harness/mutation-floor.json",
        "packages/vig-utils/pyproject.toml",
        "scripts/harness_mutation.py",
    ],
)
def test_harness_changes_are_in_scope(path):
    """Kills: a guard-module or guard-test change skipping the mutation job."""
    assert hm.in_scope([path])


@pytest.mark.parametrize(
    "path",
    [
        "packages/vig-utils/src/vig_utils/glossary.py",
        "packages/vig-utils/tests/test_glossary.py",
        "docs/rfcs/ADR-harness.md",
        "CHANGELOG.md",
    ],
)
def test_other_changes_are_out_of_scope(path):
    """Kills: the expensive job running on every PR."""
    assert not hm.in_scope([path, "README.md"])


def git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=f", "-c", "user.email=f@example.com"]
    subprocess.run(["git", "-C", str(root), *identity, *args], check=True)


def test_in_scope_reads_the_diff_from_the_merge_base(tmp_path):
    """Kills: base-only changes (dev moving on) counting as this PR's changes."""
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "README.md").write_text("r\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "c")
    git(tmp_path, "branch", "base")
    git(tmp_path, "switch", "-q", "base")
    guard = tmp_path / "scripts" / "harness_mutation.py"
    guard.parent.mkdir()
    guard.write_text("x\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "c")
    git(tmp_path, "switch", "-q", "main")
    assert hm.changed_paths(tmp_path, "base") == []
    (tmp_path / "README.md").write_text("s\n")
    git(tmp_path, "commit", "-qam", "c")
    assert hm.changed_paths(tmp_path, "base") == ["README.md"]


# --- kill rate ------------------------------------------------------------------


def test_kill_rate_counts_timeouts_as_kills_and_everything_else_against():
    """Kills: untested, suspicious or unchecked mutants inflating the rate."""
    payload = stats(
        killed=90, timeout=4, survived=2, no_tests=2, suspicious=1, total=100
    )
    assert hm.kill_rate(payload) == 94.0


def test_kill_rate_truncates_rather_than_rounds_up():
    """Kills: 98.996% rounding up to a 99.00% floor it does not reach."""
    assert hm.kill_rate(stats(killed=98996, total=100000)) == 98.99


def test_no_mutants_is_an_error():
    """Kills: a broken run with zero mutants passing the floor."""
    with pytest.raises(hm.FloorError, match="no mutants"):
        hm.kill_rate(stats())


# --- floor ----------------------------------------------------------------------


def test_a_rate_below_the_floor_fails():
    """Kills: a dropping kill rate passing the job."""
    (failure,) = hm.floor_failures(97.49, 97.5, None)
    assert "97.49% is below the floor 97.5%" in failure
    assert hm.floor_failures(97.5, 97.5, None) == []
    assert hm.floor_failures(99.0, 97.5, None) == []


def test_the_floor_only_moves_up():
    """Kills: a PR lowering the floor to let a surviving mutant through."""
    (failure,) = hm.floor_failures(99.0, 97.0, 97.5)
    assert "lowers the floor from 97.5% to 97.0%" in failure
    assert hm.floor_failures(99.0, 98.0, 97.5) == []


def test_read_floor_rejects_a_malformed_file(tmp_path):
    """Kills: a typo in the floor file disabling the gate."""
    floor = tmp_path / "floor.json"
    floor.write_text(json.dumps({"kill_rate_percent": 97.5}))
    assert hm.read_floor(floor.read_text()) == 97.5
    for text in (
        "{}",
        '{"kill_rate_percent": "97"}',
        "[",
        '{"kill_rate_percent": 101}',
    ):
        with pytest.raises(hm.FloorError):
            hm.read_floor(text)


def test_the_committed_floor_is_readable():
    """Kills: the committed floor file drifting out of the format the job reads."""
    assert 0 < hm.read_floor((ROOT / hm.FLOOR).read_text()) <= 100


def test_check_reports_the_rate_and_fails_below_the_floor(tmp_path, capsys):
    """Kills: the CLI exiting 0 when the rate drops."""
    floor = tmp_path / "floor.json"
    floor.write_text('{"kill_rate_percent": 95.0}')
    payload = tmp_path / "stats.json"
    payload.write_text(json.dumps(stats(killed=95, survived=5, total=100)))
    argv = ["check", "--stats", str(payload), "--floor", str(floor)]
    assert hm.main(argv) == 0
    assert (
        "kill rate 95.00% (95 of 100 mutants), floor 95.0%" in capsys.readouterr().out
    )
    payload.write_text(json.dumps(stats(killed=94, survived=6, total=100)))
    assert hm.main(argv) == 1
    assert "below the floor" in capsys.readouterr().err


def test_the_base_floor_is_read_at_the_base_ref(tmp_path):
    """Kills: the only-up check comparing the floor with itself, or failing the first PR."""
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "c")
    assert hm.base_floor(tmp_path, "HEAD") is None
    floor = tmp_path / hm.FLOOR
    floor.parent.mkdir(parents=True)
    floor.write_text('{"kill_rate_percent": 90.0}')
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "c")
    floor.write_text('{"kill_rate_percent": 80.0}')
    assert hm.base_floor(tmp_path, "HEAD") == 90.0
    with pytest.raises(hm.FloorError):
        hm.base_floor(tmp_path, "no-such-ref")


# --- the CI job -----------------------------------------------------------------


def _job() -> dict:
    return load_workflow(CI)["jobs"]["harness-mutation"]


def test_the_job_runs_only_on_harness_changes_and_holds_the_floor():
    """Kills: the job running on every PR, or never comparing against the base."""
    run = run_text_of_job(_job())
    assert 'scripts/harness_mutation.py scope --base "origin/${BASE_REF}"' in run
    assert "--group mutation mutmut)" in run
    assert '"${mutmut[@]}" run --max-children' in run
    assert '"${mutmut[@]}" export-cicd-stats' in run
    assert '--base-ref "origin/${BASE_REF}"' in run
    gated = [s for s in _job()["steps"] if "mutmut" in str(s.get("run", ""))]
    assert gated
    assert all(s.get("if") == "steps.scope.outputs.run == 'true'" for s in gated)


def test_the_job_reuses_results_only_for_identical_inputs():
    """Kills: a partial cache restore reusing kills that a helper-module change voids.

    mutmut re-runs a mutant when its own function changes, but not when a module
    it calls without mutating it (source.py, config.py, ...) does, so a restore
    from another input set could keep a stale kill and pass the floor.
    """
    (cache,) = [s for s in _job()["steps"] if "actions/cache" in s.get("uses", "")]
    assert "restore-keys" not in cache["with"]
    key = cache["with"]["key"]
    for path in ("packages/vig-utils/src/**", "packages/vig-utils/tests/harness/**"):
        assert path in key
    for path in ("packages/vig-utils/pyproject.toml", "uv.lock", "flake.lock"):
        assert path in key
