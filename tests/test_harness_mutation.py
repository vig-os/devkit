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
import io
import json
import subprocess
import sys
import tomllib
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


def results(*rows: tuple[str, str]) -> str:
    """``mutmut results --all true`` output for ``(mutant name, status)`` rows."""
    return "".join(f"    {name}: {status}\n" for name, status in rows)


# --- scope ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "packages/vig-utils/src/vig_utils/harness/prcheck.py",
        "packages/vig-utils/src/vig_utils/harness/schemas/x.json",
        "packages/vig-utils/tests/harness/test_harness_prbody.py",
        "packages/vig-utils/tests/harness/mutation-floor.json",
        "packages/vig-utils/pyproject.toml",
        "packages/vig-utils/tests/conftest.py",
        "scripts/harness_mutation.py",
        ".github/workflows/ci.yml",
        "uv.lock",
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


# --- shards and tallies ---------------------------------------------------------


def test_the_shards_partition_every_mutant_exactly_once():
    """Kills: a mutant run by no shard (never counted) or by two (counted twice)."""
    names = [f"vig_utils.harness.prcheck.x_scope__mutmut_{n}" for n in range(1, 120)]
    names += ["vig_utils.harness.refcheck.xǁContextǁtext__mutmut_7"]
    for name in names:
        owners = [i for i in range(hm.SHARDS) if hm.in_shard(name, i)]
        assert len(owners) == 1, name
    assert hm.shard_pattern(0) == "vig_utils.harness.*__mutmut_*[05]"


def test_a_tally_counts_only_its_shard():
    """Kills: a shard counting the other shards' unchecked mutants, or none at all."""
    text = results(
        ("vig_utils.harness.prbody.x_a__mutmut_10", "killed"),
        ("vig_utils.harness.prbody.x_a__mutmut_5", "survived"),
        ("vig_utils.harness.prbody.x_a__mutmut_1", "not checked"),
    )
    assert hm.tally(text, 0) == {"killed": 1, "survived": 1}
    assert hm.not_killed(text, 0) == [
        "vig_utils.harness.prbody.x_a__mutmut_5: survived"
    ]
    with pytest.raises(hm.FloorError, match="no mutants of shard 2"):
        hm.tally(text, 2)
    with pytest.raises(hm.FloorError, match="unreadable"):
        hm.tally(text + "garbage\n", 0)


def test_kill_rate_counts_timeouts_as_kills_and_everything_else_against():
    """Kills: untested, suspicious or unchecked mutants inflating the rate."""
    counts = {"killed": 90, "timeout": 4, "survived": 2, "no tests": 2}
    counts |= {"suspicious": 1, "not checked": 1}
    assert hm.kill_rate(counts) == 94.0


def test_kill_rate_truncates_rather_than_rounds_up():
    """Kills: 98.996% rounding up to a 99.00% floor it does not reach."""
    assert hm.kill_rate({"killed": 98996, "survived": 1004}) == 98.99


def test_no_mutants_is_an_error():
    """Kills: a broken run with zero mutants passing the floor."""
    with pytest.raises(hm.FloorError, match="no mutants"):
        hm.kill_rate({})


def test_summing_needs_every_shard_once(tmp_path):
    """Kills: a missing shard (a cancelled runner) passing on the rest's rate."""
    for index in range(hm.SHARDS):
        (tmp_path / f"tally-{index}.json").write_text('{"killed": 2, "survived": 1}')
    assert hm.sum_tallies(tmp_path) == {"killed": 10, "survived": 5}
    (tmp_path / "tally-3.json").unlink()
    with pytest.raises(hm.FloorError, match="shard 3 has no tally"):
        hm.sum_tallies(tmp_path)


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


def test_tally_and_check_report_the_rate_and_fail_below_the_floor(
    tmp_path, capsys, monkeypatch
):
    """Kills: the CLI exiting 0 when the rate drops."""
    floor = tmp_path / "floor.json"
    floor.write_text('{"kill_rate_percent": 95.0}')
    rows = [(f"vig_utils.harness.prbody.x_a__mutmut_{n}", "killed") for n in range(95)]
    rows += [
        (f"vig_utils.harness.prbody.x_b__mutmut_{n}", "survived") for n in range(5)
    ]
    tallies = tmp_path / "tallies"
    tallies.mkdir()
    for index in range(hm.SHARDS):
        mine = [row for row in rows if hm.in_shard(row[0], index)]
        monkeypatch.setattr("sys.stdin", io.StringIO(results(*mine)))
        out = tallies / f"tally-{index}.json"
        assert hm.main(["tally", "--shard", str(index), "--out", str(out)]) == 0
    capsys.readouterr()
    argv = ["check", "--tallies", str(tallies), "--floor", str(floor)]
    assert hm.main(argv) == 0
    assert (
        "kill rate 95.00% (95 of 100 mutants), floor 95.0%" in capsys.readouterr().out
    )
    floor.write_text('{"kill_rate_percent": 95.01}')
    assert hm.main(argv) == 1
    assert "below the floor" in capsys.readouterr().err


def _commit(root: Path, **files: str | None) -> None:
    """Write (None deletes) ``files`` under ``root`` and commit them."""
    for rel, text in files.items():
        path = root / rel
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "c")


FLOOR_90 = '{"kill_rate_percent": 90.0}\n'


SCRIPT = "scripts/harness_mutation.py"


def test_the_base_floor_is_read_at_the_base_ref(tmp_path):
    """Kills: the only-up check comparing the floor with itself."""
    git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, **{SCRIPT: "x\n", hm.FLOOR: FLOOR_90})
    git(tmp_path, "branch", "base")
    _commit(tmp_path, **{hm.FLOOR: '{"kill_rate_percent": 80.0}\n'})
    assert hm.base_floor(tmp_path, "base") == 90.0
    with pytest.raises(hm.FloorError, match="not a commit"):
        hm.base_floor(tmp_path, "no-such-ref")


def test_only_the_pr_introducing_mutation_testing_has_no_base_floor(tmp_path):
    """Kills: the first PR failing for want of a base floor."""
    git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, **{"README.md": "r\n"})
    git(tmp_path, "branch", "base")
    _commit(tmp_path, **{SCRIPT: "x\n", hm.FLOOR: FLOOR_90})
    assert hm.base_floor(tmp_path, "base") is None


@pytest.mark.parametrize("moved_to", ["moved.json", None])
def test_a_moved_or_deleted_floor_fails_closed(tmp_path, moved_to):
    """Kills: renaming or deleting the floor so the base has none at its path.

    Once the base has mutation testing (the script exists there), its floor
    must be at :data:`FLOOR`; a later PR can never re-introduce it lower.
    """
    git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, **{SCRIPT: "x\n", "elsewhere.json": FLOOR_90})
    if moved_to is None:
        _commit(tmp_path, **{"elsewhere.json": None})
    git(tmp_path, "branch", "base")
    _commit(tmp_path, **{hm.FLOOR: '{"kill_rate_percent": 10.0}\n'})
    with pytest.raises(hm.FloorError, match="not at the base"):
        hm.base_floor(tmp_path, "base")


# --- the CI jobs ----------------------------------------------------------------


def _jobs() -> dict:
    return load_workflow(CI)["jobs"]


def test_the_jobs_run_only_on_harness_changes():
    """Kills: the expensive jobs running on every PR."""
    jobs = _jobs()
    scope = run_text_of_job(jobs["harness-mutation-scope"])
    assert 'scripts/harness_mutation.py scope --base "origin/${BASE_REF}"' in scope
    gate = "needs.harness-mutation-scope.outputs.run == 'true'"
    for name in ("harness-mutation", "harness-mutation-floor"):
        assert gate in jobs[name]["if"]
        assert "harness-mutation-scope" in jobs[name]["needs"]


def test_every_shard_runs_and_the_floor_sees_them_all():
    """Kills: a shard missing from the matrix, or the floor judged before all ran."""
    jobs = _jobs()
    shard = jobs["harness-mutation"]
    assert shard["strategy"]["matrix"]["shard"] == list(range(hm.SHARDS))
    assert shard["strategy"]["fail-fast"] is False
    run = run_text_of_job(shard)
    assert 'shard --index "${SHARD}")"' in run
    assert 'mutmut-run "$(nproc)" "${pattern}"' in run
    assert 'tally --shard "${SHARD}"' in run
    floor = jobs["harness-mutation-floor"]
    assert "harness-mutation" in floor["needs"]
    check = run_text_of_job(floor)
    assert "scripts/harness_mutation.py check" in check
    assert '--tallies "${RUNNER_TEMP}/tallies"' in check
    assert '--base-ref "origin/${BASE_REF}"' in check


def test_every_guard_module_is_mutated_with_its_tests():
    """Kills: a guard module of ADR-harness §8 escaping mutation testing.

    The guards are prbody and prcheck, refcheck, tracking (validate) and the R7
    context guards; each is mutated and its test files kill the mutants.
    """
    package = tomllib.loads((ROOT / "packages/vig-utils/pyproject.toml").read_text())
    config = package["tool"]["mutmut"]
    for module in ("prbody", "prcheck", "refcheck", "tracking", "context"):
        assert f"src/vig_utils/harness/{module}.py" in config["only_mutate"]
        tests = config["pytest_add_cli_args_test_selection"]
        assert any(t.startswith(f"tests/harness/test_harness_{module}") for t in tests)
        # Every test file of the module is selected, so a new one kills mutants.
        on_disk = (ROOT / "packages/vig-utils/tests/harness").glob(
            f"test_harness_{module}*.py"
        )
        for path in on_disk:
            assert f"tests/harness/{path.name}" in tests, path.name


def test_every_mutant_run_is_bounded_per_test():
    """Kills: a mutant that makes a test loop forever stalling its shard.

    Every pytest run mutmut makes gets ``--timeout=60`` (pytest-timeout, in the
    ``mutation`` group only): a test that runs out of time fails, so its mutant
    counts as killed, as mutmut counts its own timeouts.
    """
    package = tomllib.loads((ROOT / "packages/vig-utils/pyproject.toml").read_text())
    assert "--timeout=60" in package["tool"]["mutmut"]["pytest_add_cli_args"]
    root = tomllib.loads((ROOT / "pyproject.toml").read_text())
    group = root["dependency-groups"]["mutation"]
    assert any(dep.startswith("pytest-timeout==") for dep in group)


def test_the_floor_runs_and_fails_when_a_shard_did_not_finish(tmp_path, capsys):
    """Kills: a failed or cancelled shard skipping the floor silently."""
    floor = _jobs()["harness-mutation-floor"]
    assert floor["if"].startswith("always() &&")
    check = run_text_of_job(floor)
    assert '--shards-result "${SHARDS_RESULT}"' in check
    argv = ["check", "--tallies", str(tmp_path), "--shards-result", "cancelled"]
    assert hm.main(argv) == 1
    err = capsys.readouterr().err
    assert "a mutation shard did not finish (result: cancelled)" in err


def test_the_shards_cap_each_process_address_space():
    """Kills: a runaway mutant (a cycle check that never ends, growing a stack)
    thrashing the runner until the job times out instead of being killed.

    mutmut's own limits are CPU and wall time; a mutant that only allocates
    outlives both. Under ``ulimit -v`` it hits ENOMEM within seconds and fails
    its test, which is the kill it deserves.
    """
    run = run_text_of_job(_jobs()["harness-mutation"])
    # Only mutmut is capped: uv itself cannot start its thread pool under the
    # cap on a many-core host, so uv starts uncapped and bash caps mutmut.
    assert "bash -c 'ulimit -v 2097152 && exec mutmut run --max-children" in run


def test_the_shards_reuse_results_only_for_identical_inputs():
    """Kills: a partial cache restore reusing kills that a helper-module change voids.

    mutmut re-runs a mutant when its own function changes, but not when a module
    it calls without mutating it (source.py, config.py, ...) does, so a restore
    from another input set could keep a stale kill and pass the floor.
    """
    steps = _jobs()["harness-mutation"]["steps"]
    (cache,) = [s for s in steps if "actions/cache" in s.get("uses", "")]
    assert "restore-keys" not in cache["with"]
    key = cache["with"]["key"]
    assert "${{ matrix.shard }}" in key
    for path in ("packages/vig-utils/src/**", "packages/vig-utils/tests/harness/**"):
        assert path in key
    for path in ("packages/vig-utils/pyproject.toml", "uv.lock", "flake.lock"):
        assert path in key
