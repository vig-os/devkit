"""``harness prcheck`` base-ref invariants, the runner and its event (ADR-harness §5).

Test port 8. Every case runs against the synthetic repo of
:mod:`prcheck_fixtures`; its docstring names the bypass it kills.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import vig_utils
from harness_fixtures import SHARD_17, drop_object, git, maintain_in_foreground
from prcheck_fixtures import (
    advance_base,
    change,
    failures,
    last_event,
    last_resource,
    make,
    run,
)
from vig_utils.harness import contract, events, prcheck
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
    git(tmp_path, "mv", "src/core/b.py", "src/core/c.py")
    (tmp_path / "src/core/c.py").write_text("line\n" * 19 + "other\n")
    change(tmp_path)
    blob = drop_object(tmp_path, "base:src/core/b.py")
    (found,) = failures(tmp_path, capsys, "Implements: [[alpha]]")
    assert found.startswith("cannot diff ")
    assert found.endswith(f"fatal: unable to read {blob}")
    assert last_event(tmp_path)["outcome"] == {"stringValue": "error"}


def test_colliding_view_paths_fail_closed(tmp_path, capsys):
    """Kills: prcheck loading a config that harness check rejects, so a matrix
    view on the roadmap's path exempts the roadmap's hand-written lines from
    size_cap (#2179)."""
    views = "tracking: {views: {matrix: docs/ROADMAP.md}}\n"
    make(tmp_path, "size_cap", views)
    change(tmp_path, **{"docs/ROADMAP.md": "# Roadmap\n" + "hand\n" * 30})
    assert failures(tmp_path, capsys, "Implements: [[alpha]]") == [
        "docs/process/harness.yaml: tracking.views.roadmap and tracking.views.matrix "
        "are the same path 'docs/ROADMAP.md'"
    ]
    assert last_event(tmp_path)["outcome"] == {"stringValue": "error"}


def test_the_fixture_repo_keeps_its_objects_loose(tmp_path, monkeypatch):
    """Kills: auto-maintenance packing the fixture repo (#2181), which leaves the
    unreadable-object cases no loose object file to delete."""
    maintain_in_foreground(monkeypatch)
    make(tmp_path, **SHARD_17)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    for path in SHARD_17:
        drop_object(tmp_path, f"HEAD:{path}")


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


# --- mutation-found cases (#2121 slice 5c) --------------------------------------


def prcheck_argv(root: Path, body: str) -> list[str]:
    return ["prcheck", "--root", str(root), "--base", "base", "--body-file", body]


def test_a_passing_rule_reports_ok(tmp_path, capsys):
    """Kills: a passing rule's status line reading 'failed' or misspelt."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    _, out, _ = run(tmp_path, capsys, "Implements: [[alpha]]")
    assert out.splitlines()[0] == "scope: ok"


def test_the_body_can_come_from_stdin(tmp_path, capsys, monkeypatch):
    """Kills: '--body-file -' read as a file named '-' (a CI step piping the body)."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    monkeypatch.setattr("sys.stdin", io.StringIO("Implements: [[alpha]]\n"))
    assert main(prcheck_argv(tmp_path, "-")) == 0


def test_the_body_is_utf8_whatever_the_locale(tmp_path, capsys):
    """Kills: the body decoded with the locale's encoding, so a UTF-8 body fails
    (or reads as mojibake) on a runner with an ASCII or Latin-1 locale."""
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    body = tmp_path / ".git" / "PR_BODY.md"
    body.write_text("Implements: [[alpha]]\n\nCafé.\n", encoding="utf-8")
    argv = prcheck_argv(tmp_path, str(body))
    assert main(argv) == 0
    capsys.readouterr()
    ascii_locale = {"PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C"}
    package = str(Path(vig_utils.__file__).resolve().parents[1])
    script = "import sys; from vig_utils.harness.cli import main; sys.exit(main(sys.argv[1:]))"
    result = subprocess.run(
        [sys.executable, "-c", script, *argv],
        env={**os.environ, **ascii_locale, "PYTHONPATH": package},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_a_body_that_is_not_utf8_fails_closed_and_says_so(tmp_path, capsys):
    """Kills: a body with bytes that are not UTF-8 failing without saying why."""
    make(tmp_path)
    body = tmp_path / ".git" / "PR_BODY.md"
    body.write_bytes(b"Implements: [[alpha]]\n\xff\n")
    assert main(prcheck_argv(tmp_path, str(body))) == 1
    _, err = capsys.readouterr()
    assert f"harness prcheck: {body}: not UTF-8: " in err


def test_config_warnings_are_printed(tmp_path, capsys, monkeypatch):
    """Kills: a deprecated config contract read without telling the consumer."""
    monkeypatch.setattr(contract, "NEWEST_MINOR", {1: 0, 2: 0})
    make(tmp_path)
    change(tmp_path, **{"src/core/x.py": "x\n"})
    body = tmp_path / ".git" / "PR_BODY.md"
    body.write_text("Implements: [[alpha]]\n")
    assert main(prcheck_argv(tmp_path, str(body))) == 0
    _, err = capsys.readouterr()
    assert (
        "harness prcheck: warning: docs/process/harness.yaml: contract 1 is "
        "deprecated; this devkit reads contract 2 and drops 1 in its next major"
    ) in err.splitlines()


def test_the_event_records_the_duration_and_the_base_stamp(
    tmp_path, capsys, monkeypatch
):
    """Kills: duration_ms in seconds, offset by the clock or mis-scaled, and the
    event stamped from the head, whose config the PR itself writes."""
    make(tmp_path)
    harness = (tmp_path / "docs/process/harness.yaml").read_text()
    change(tmp_path, **{"docs/process/harness.yaml": harness.replace("1.0.0", "9.9.9")})
    ticks = iter([100.0])
    monkeypatch.setattr(prcheck.time, "monotonic", lambda: next(ticks, 101.0))
    run(tmp_path, capsys, "Implements: [[alpha]]")
    assert last_event(tmp_path)["duration_ms"] == {"intValue": "1000"}
    assert last_resource(tmp_path)["harness.version"] == "1.0.0"
