"""The managed ``harness-context.yml`` workflow (ADR-harness §7, #2124).

It is the one emitter of ``context.prefix_changed`` for every change that
reaches the trunk: it runs on pushes to ``main`` and ``dev``, exits at once when
the pushed branch is not the trunk of ``DEVKIT_WORKFLOW``, runs ``harness
context diff`` with the merged PR's number and body, and uploads the events
file as the ``harness-events`` artifact. It ships with the ``harness`` group.

Refs: #2124
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.test_scaffold_harness import ENABLED, PLAIN, _tree
from tests.workflow_scaffold import (
    WORKFLOWS,
    load_workflow,
    on_block,
    parse_github_output,
    step_by_id,
    steps_of_job,
)

ROOT = Path(__file__).resolve().parent.parent
REL = ".github/workflows/harness-context.yml"
REL_NAME = Path(REL).name
DOC = load_workflow(WORKFLOWS / "harness-context.yml")
STEPS = steps_of_job(DOC, "measure")


def test_it_runs_on_pushes_to_main_and_dev_only() -> None:
    """No branch literal is rendered per model: the job reads the model itself."""
    assert on_block(DOC) == {"push": {"branches": ["main", "dev"]}}


@pytest.mark.parametrize(
    ("manifest", "branch", "measure"),
    [
        ("DEVKIT_WORKFLOW=gitflow\n", "dev", "true"),
        ("DEVKIT_WORKFLOW=gitflow\n", "main", "false"),
        ("", "dev", "true"),
        ("", "main", "false"),
        ("DEVKIT_WORKFLOW=trunk\n", "main", "true"),
        ("DEVKIT_WORKFLOW=trunk\n", "dev", "false"),
    ],
)
def test_the_trunk_gate_follows_devkit_workflow(
    tmp_path: Path, manifest: str, branch: str, measure: str
) -> None:
    """Executed, not shape-checked: a release-train push to main under gitflow
    (a merge already counted on dev) is never measured twice."""
    (tmp_path / ".vig-os").write_text(f"DEVKIT_VERSION=2.0.0\n{manifest}")
    output = tmp_path / "out"
    output.write_text("")
    step = step_by_id(STEPS, "trunk")
    env = {**os.environ, "GITHUB_OUTPUT": str(output), "BRANCH": branch}
    subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
    )
    assert parse_github_output(output) == {"measure": measure}


def test_gh_runs_with_the_jobs_own_token() -> None:
    """Kills: a PAT or App token (a ``secrets.*`` value) swapped in for the job's
    own ``github.token`` where ``gh`` runs, which would give the trunk-push job
    more than its own read access (#2185)."""
    tokens = {
        (job, step.get("name")): step["env"]["GH_TOKEN"]
        for job, spec in DOC["jobs"].items()
        for step in spec.get("steps", [])
        if "GH_TOKEN" in step.get("env", {})
    }
    jobs = {job: spec.get("env", {}) for job, spec in DOC["jobs"].items()}
    assert tokens == {("measure", "Find the merged PR"): "${{ github.token }}"}
    assert not [job for job, env in jobs.items() if "GH_TOKEN" in env]
    assert "GH_TOKEN" not in DOC.get("env", {})


def test_later_steps_run_only_on_the_trunk() -> None:
    gated = [s for s in STEPS if s.get("id") not in ("trunk", "checkout")]
    assert gated
    for step in gated:
        assert "steps.trunk.outputs.measure == 'true'" in step.get("if", ""), step


def test_it_measures_the_push_with_the_merged_pr() -> None:
    measure = step_by_id(STEPS, "measure")
    assert measure["env"]["BEFORE"] == "${{ github.event.before }}"
    assert measure["env"]["AFTER"] == "${{ github.sha }}"
    assert measure["env"]["PR"] == "${{ steps.pr.outputs.number }}"
    assert 'harness context diff "$BEFORE" "$AFTER"' in measure["run"]
    assert "--body-file" in measure["run"]
    lookup = step_by_id(STEPS, "pr")
    assert "commits/${SHA}/pulls" in lookup["run"]
    upload = step_by_id(STEPS, "upload")
    assert upload["with"]["name"] == "harness-events"
    assert upload["with"]["path"] == ".harness/events.jsonl"
    assert DOC["jobs"]["measure"]["permissions"] == {
        "contents": "read",
        "pull-requests": "read",
        "packages": "read",
    }


def test_it_ships_with_the_harness_group_only(tmp_path: Path) -> None:
    assert not (_tree(tmp_path, "plain", PLAIN) / REL).exists()
    assert (_tree(tmp_path, "enabled", ENABLED) / REL).is_file()


def test_zizmor_baselines_it_for_the_toolchain_image_only() -> None:
    """The measure job runs on the runtime-resolved toolchain image, which
    cannot be SHA-pinned (unpinned-images); its checkout persists no
    credential, so it is not exempted from artipacked."""
    for baseline in ("zizmor.yml", "assets/workspace/zizmor.yml"):
        rules = yaml.safe_load((ROOT / baseline).read_text(encoding="utf-8"))["rules"]
        exempt = {audit for audit, cfg in rules.items() if REL_NAME in cfg["ignore"]}
        assert exempt == {"unpinned-images"}, baseline


def test_renovate_leaves_it_to_devkit_upgrade() -> None:
    """A managed workflow is regenerated on upgrade, so the shipped Renovate
    preset never bumps its pins in a consumer (#1332)."""
    preset = ROOT / "assets/workspace/.github/renovate-default.json"
    rules = json.loads(preset.read_text(encoding="utf-8"))["packageRules"]
    assert REL in rules[-1]["matchFileNames"]
    assert rules[-1]["enabled"] is False
