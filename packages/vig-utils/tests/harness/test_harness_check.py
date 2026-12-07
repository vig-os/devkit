"""`harness check`: exit codes, messages and the part-1 conformance invariants (§8)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from harness_fixtures import git, write_repo
from vig_utils.harness import contract as contract_module
from vig_utils.harness.check import conformance_failures
from vig_utils.harness.cli import main
from vig_utils.harness.config import load_config
from vig_utils.harness.source import WorkTree

if TYPE_CHECKING:
    from pathlib import Path

ADR2 = "docs/adr/0002-guide.md"


def run(root: Path, capsys: pytest.CaptureFixture[str], *args: str):
    code = main(["check", "--root", str(root), *args])
    out, err = capsys.readouterr()
    return code, out, err


def test_valid_config_exits_0(repo: Path, capsys):
    code, out, err = run(repo, capsys)
    assert (code, err) == (0, "")
    assert out == "harness check: OK (contract 1.0, harness 1.0.0, 1 ADRs)\n"


def test_invalid_config_exits_1_naming_file_and_key(tmp_path: Path, capsys):
    write_repo(tmp_path, harness_extra="batch: {pr_max_changed_lines: -1}\n")
    code, out, err = run(tmp_path, capsys)
    assert (code, out) == (1, "")
    assert err == (
        "harness check: docs/process/harness.yaml: $.batch.pr_max_changed_lines: "
        "-1 is less than the minimum of 1\n"
        "harness check: FAILED (1 error)\n"
    )


def test_usage_errors_exit_2(capsys):
    with pytest.raises(SystemExit) as caught:
        main([])
    assert caught.value.code == 2


def test_deprecation_warning_is_printed_and_exits_0(repo, capsys, monkeypatch):
    monkeypatch.setattr(contract_module, "NEWEST_MINOR", {1: 0, 2: 0})
    code, _, err = run(repo, capsys)
    assert code == 0
    assert err.startswith("harness check: warning: docs/process/harness.yaml: contract")


def test_every_adr_area_must_be_in_the_ownership_vocabulary(tmp_path: Path, capsys):
    write_repo(tmp_path, **{ADR2: "# G\n- Status: rejected\n- Areas: docs, ui\n"})
    assert conformance_failures(load_config(WorkTree(tmp_path))) == [
        "docs/adr/0002-guide.md: area 'ui' is not in docs/process/ownership.yaml areas"
    ]
    code, _, err = run(tmp_path, capsys)
    assert code == 1
    assert "area 'ui' is not in" in err


def test_ownership_must_not_repeat_an_adr_scope_glob(tmp_path: Path):
    write_repo(
        tmp_path,
        ownership="areas: [core, docs]\nshared: ['tests/helpers/**', 'src/core/**']\n"
        "area_paths: {docs: ['docs/guide/**']}\nsurface: ['docs/api/**']\n",
        **{ADR2: "# G\n- Status: superseded by 0003\n- Scope: `docs/guide/**`\n"},
    )
    assert conformance_failures(load_config(WorkTree(tmp_path))) == [
        "docs/process/ownership.yaml: area_paths.docs repeats 'docs/guide/**', "
        "the Scope of docs/adr/0002-guide.md",
        "docs/process/ownership.yaml: shared repeats 'src/core/**', "
        "the Scope of docs/adr/0001-core-layout.md",
    ]


def test_conformance_passes_on_disjoint_ownership(repo: Path):
    assert conformance_failures(load_config(WorkTree(repo))) == []


def test_check_reads_a_git_ref(repo: Path, capsys):
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    (repo / "docs/process/harness.yaml").write_text("contract: 1\n")
    assert run(repo, capsys)[0] == 1
    assert run(repo, capsys, "--ref", "HEAD")[0] == 0
    code, _, err = run(repo, capsys, "--ref", "nope")
    assert code == 1
    assert "cannot resolve git ref 'nope'" in err


@pytest.mark.parametrize(
    ("views", "expected"),
    [
        (
            "{matrix: docs/ROADMAP.md}",
            "tracking.views.roadmap and tracking.views.matrix are the same path "
            "'docs/ROADMAP.md'",
        ),
        (
            "{now: docs/tracking/briefs/now.md}",
            "tracking.views.now 'docs/tracking/briefs/now.md' is inside "
            "tracking.views.briefs",
        ),
        (
            "{briefs: docs}",
            "tracking.views.roadmap 'docs/ROADMAP.md' is inside tracking.views.briefs",
        ),
        (
            "{now: docs/tracking/now.yaml}",
            "tracking.views.now 'docs/tracking/now.yaml' is a harness config file",
        ),
        (
            "{roadmap: docs/tracking/milestones.yaml}",
            "tracking.views.roadmap 'docs/tracking/milestones.yaml' is a harness "
            "config file",
        ),
        (
            "{matrix: docs/process/MATRIX.md}",
            "tracking.views.matrix 'docs/process/MATRIX.md' is under docs/process/",
        ),
        (
            "{briefs: docs/process}",
            "tracking.views.briefs 'docs/process' is under docs/process/",
        ),
        (
            "{matrix: docs/tracking/matrix.yaml}",
            "tracking.views.matrix 'docs/tracking/matrix.yaml' is a *.yaml file "
            "under tracking.dir, read as items",
        ),
        (
            "{now: docs/tracking/sub/now.yaml}",
            "tracking.views.now 'docs/tracking/sub/now.yaml' is a *.yaml file "
            "under tracking.dir, read as items",
        ),
        (
            "{briefs: docs/ROADMAP.md/briefs}",
            "tracking.views.briefs 'docs/ROADMAP.md/briefs' is inside "
            "tracking.views.roadmap",
        ),
    ],
)
def test_view_paths_are_distinct_and_never_config(tmp_path, capsys, views, expected):
    """Kills: render overwriting another view, a config file or the process docs."""
    write_repo(tmp_path, harness_extra=f"tracking: {{views: {views}}}\n")
    code, _, err = run(tmp_path, capsys)
    assert code == 1
    assert f"harness check: docs/process/harness.yaml: {expected}" in err
    code, _, err = main(["render", "--root", str(tmp_path)]), *capsys.readouterr()
    assert code == 1
    assert f"harness render: docs/process/harness.yaml: {expected}" in err


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        (
            "harness_files: [AGENTS.md, 'docs/*.md']\n",
            "tracking.views.roadmap 'docs/ROADMAP.md' is in harness_files",
        ),
        (
            "harness_files: ['docs/tracking/briefs/m1.md']\n",
            "tracking.views.briefs file 'docs/tracking/briefs/m1.md' is in "
            "harness_files",
        ),
    ],
)
def test_view_paths_are_never_harness_files(tmp_path, capsys, extra, expected):
    """Kills: render rewriting a hashed harness file, bumping files_hash unseen."""
    write_repo(tmp_path, harness_extra=extra)
    code, _, err = run(tmp_path, capsys)
    assert code == 1
    assert f"harness check: docs/process/harness.yaml: {expected}" in err
