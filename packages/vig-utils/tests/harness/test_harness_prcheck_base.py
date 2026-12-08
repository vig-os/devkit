"""``harness prcheck`` base-ref invariants, the runner and its event (ADR-harness §5).

Test port 8. Every case runs against the synthetic repo of
:mod:`prcheck_fixtures`; its docstring names the bypass it kills.
"""

from __future__ import annotations

import json

from harness_fixtures import git
from prcheck_fixtures import advance_base, change, failures, last_event, make, run
from vig_utils.harness import events
from vig_utils.harness.cli import main


def test_the_rules_come_from_the_base(tmp_path, capsys):
    """Kills: a PR widening its own area or unlisting a rule in the same change."""
    make(tmp_path)
    ownership = (tmp_path / "docs/process/ownership.yaml").read_text()
    harness = (tmp_path / "docs/process/harness.yaml").read_text()
    change(
        tmp_path,
        **{
            "docs/process/ownership.yaml": ownership.replace(
                "tools: ['scripts/**']", "core: ['src/tools/**']"
            ),
            "docs/process/harness.yaml": harness.replace("rules: [scope]", "rules: []"),
            "src/tools/x.py": "x\n",
        },
    )
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        "scope: docs/process/harness.yaml is outside the scope of this PR",
        "scope: docs/process/ownership.yaml is outside the scope of this PR",
        "scope: src/tools/x.py is outside the scope of this PR",
    ]


def test_a_bad_base_or_an_unreadable_diff_fails_closed(tmp_path, capsys):
    """Kills: a guard that cannot read its inputs reporting a pass."""
    make(tmp_path, **{"src/core/b.py": "line\n" * 20})
    found = failures(tmp_path, capsys, "Implements: [[alpha]]", "--head", "nope")
    assert found == [f"cannot resolve git ref 'nope' in {tmp_path}"]
    assert not (tmp_path / ".harness/events.jsonl").exists()
    blob = git(tmp_path, "rev-parse", "HEAD:src/core/b.py")
    git(tmp_path, "mv", "src/core/b.py", "src/core/c.py")
    (tmp_path / "src/core/c.py").write_text("line\n" * 19 + "other\n")
    change(tmp_path)
    (tmp_path / ".git/objects" / blob[:2] / blob[2:]).unlink()
    (found,) = failures(tmp_path, capsys, "Implements: [[alpha]]")
    assert found.startswith("cannot diff ")
    assert found.endswith(f"fatal: unable to read {blob}")
    assert last_event(tmp_path)["outcome"] == {"stringValue": "error"}


def test_warnings_go_to_stderr_never_into_the_rule_report(tmp_path, capsys):
    """Kills: a warning printed on stdout, where it reads as a rule verdict line."""
    make(tmp_path)
    body = tmp_path / ".git" / "PR_BODY.md"
    body.write_text("Implements: [[alpha]]")
    argv = ["prcheck", "--root", str(tmp_path), "--base", "base", "--head", "nope"]
    assert main([*argv, "--body-file", str(body)]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert (
        "harness prcheck: warning: harness.prcheck not recorded: the base or head "
        "cannot be resolved"
    ) in err.splitlines()


def test_a_missing_body_file_fails_closed(tmp_path, capsys):
    """Kills: an unreadable body read as an empty (planning) body."""
    make(tmp_path)
    argv = ["prcheck", "--root", str(tmp_path), "--base", "base"]
    code = main([*argv, "--body-file", str(tmp_path / "none.md")])
    assert code == 1
    assert "none.md: cannot read" in capsys.readouterr().err


def test_every_run_records_a_valid_prcheck_event(tmp_path, capsys):
    """Kills: telemetry missing a field, or carrying free text or logins."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n", "src/tools/y.py": "y\n"})
    body = "Implements: [[alpha]]\nCross-scope: ADR-0003 hook\n"
    code, out, _ = run(tmp_path, capsys, body, "--pr", "12")
    assert code == 0
    assert out.splitlines()[-1].startswith("harness prcheck: OK")
    line = (tmp_path / ".harness/events.jsonl").read_text().splitlines()[-1]
    events.validate(json.loads(line))
    attributes = last_event(tmp_path)
    head = git(tmp_path, "rev-parse", "HEAD")
    assert attributes == {
        "pr": {"intValue": "12"},
        "head_sha": {"stringValue": head},
        "outcome": {"stringValue": "pass"},
        "changed_files": {"intValue": "2"},
        "counted_lines": {"intValue": "2"},
        "implements": {"intValue": "1"},
        "cross_scope": {"intValue": "1"},
        "new_edge_items": {"intValue": "0"},
        "duration_ms": attributes["duration_ms"],
    }
    change(tmp_path, **{"scripts/z.sh": "z\n"})
    run(tmp_path, capsys, body)
    assert last_event(tmp_path)["failures"] == {
        "kvlistValue": {"values": [{"key": "scope", "value": {"intValue": "1"}}]}
    }


def test_the_diff_starts_at_the_merge_base_not_the_moved_base(tmp_path, capsys):
    """Kills: diffing against the base tip, so base-only changes read as the PR's."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    advance_base(tmp_path, **{"src/tools/later.py": "later\n"})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == []
    assert last_event(tmp_path)["changed_files"] == {"intValue": "1"}
