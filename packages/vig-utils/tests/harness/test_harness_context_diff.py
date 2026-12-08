"""``harness context diff``: the ``context.prefix_changed`` event (ADR-harness §7).

The measured set is the auto-loaded files plus ``context.prefix_files``, derived
from the config at each side and compared over their union. Every case runs in
a temp git repo of synthetic config; its docstring names the bypass it kills.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from harness_fixtures import consumer, git
from vig_utils.harness import events
from vig_utils.harness.cli import main

if TYPE_CHECKING:
    from pathlib import Path

SHIM = "@AGENTS.md\n"
EVENTS = ".harness/events.jsonl"


def repo(root: Path, context: str = "", **files: str | None) -> Path:
    """A committed consumer whose root and src/core hold their context pair."""
    base = {
        "CLAUDE.md": SHIM,
        "src/core/AGENTS.md": "# Core\n",
        "src/core/CLAUDE.md": SHIM,
        ".gitignore": ".harness/\n",
        **files,
    }
    consumer(root, f"context: {{{context}}}\n", **base)
    git(root, "init", "-q", "-b", "main")
    commit(root)
    return root


def commit(root: Path, **files: str | None) -> str:
    for path, text in files.items():
        target = root / path
        if text is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "c")
    return git(root, "rev-parse", "HEAD")


def diff(root: Path, capsys, *args: str) -> tuple[int, str, dict | None]:
    """Run it over HEAD~1..HEAD; return the code, stdout and the event written."""
    before = (
        len((root / EVENTS).read_text().splitlines()) if (root / EVENTS).exists() else 0
    )
    code = main(["context", "diff", "HEAD~1", "HEAD", "--root", str(root), *args])
    out, err = capsys.readouterr()
    lines = (root / EVENTS).read_text().splitlines() if (root / EVENTS).exists() else []
    if len(lines) == before:
        return code, out + err, None
    record = events.validate(json.loads(lines[-1]))
    log = record["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
    assert log["eventName"] == "context.prefix_changed"
    return code, out + err, log["attributes"]


def files(attributes: dict) -> dict[str, tuple[int, int]]:
    found = attributes["files"]["kvlistValue"]
    return {
        path: tuple(
            v["kvlistValue"][k]["intValue"] for k in ("bytes_before", "bytes_after")
        )
        for path, v in found.items()
    }


def test_a_root_file_change_emits_one_event(tmp_path, capsys):
    """Kills: a prefix change going unrecorded, or the wrong sha or flags."""
    repo(tmp_path)
    sha = commit(tmp_path, **{"AGENTS.md": "# Agents, longer\n"})
    code, out, attributes = diff(tmp_path, capsys)
    assert code == 0, out
    assert files(attributes) == {"AGENTS.md": (9, 17)}
    assert attributes["merge_sha"] == {"stringValue": sha}
    assert attributes["root_changed"] == {"boolValue": True}
    assert attributes["approved"] == {"boolValue": False}
    assert "pr" not in attributes
    assert "AGENTS.md: 9 -> 17 bytes" in out


def test_an_unmeasured_change_emits_nothing(tmp_path, capsys):
    """Kills: an event for every push, which would drown the real flushes."""
    repo(tmp_path)
    commit(tmp_path, **{"docs/other.md": "x\n", "src/core/a.py": "x\n"})
    code, out, attributes = diff(tmp_path, capsys)
    assert (code, attributes) == (0, None)
    assert "no measured file changed" in out


def test_a_same_size_edit_counts(tmp_path, capsys):
    """Kills: comparing byte sizes only, which misses an edit of equal length."""
    repo(tmp_path)
    commit(tmp_path, **{"src/core/AGENTS.md": "# Corx\n"})
    _, _, attributes = diff(tmp_path, capsys)
    assert files(attributes) == {"src/core/AGENTS.md": (7, 7)}
    assert attributes["root_changed"] == {"boolValue": False}


def test_prefix_files_are_measured(tmp_path, capsys):
    """Kills: a shared skill list (a prefix file) flushing caches unrecorded."""
    repo(tmp_path, "prefix_files: [docs/skills.md]", **{"docs/skills.md": "a\n"})
    commit(tmp_path, **{"docs/skills.md": "a\nb\n"})
    _, _, attributes = diff(tmp_path, capsys)
    assert files(attributes) == {"docs/skills.md": (2, 4)}
    assert attributes["root_changed"] == {"boolValue": False}


def test_the_measured_set_is_the_union_of_both_sides(tmp_path, capsys):
    """Kills: a change that unlists its prefix file, or a new context directory
    whose files appear in the same push, escaping the measurement."""
    repo(tmp_path, "prefix_files: [docs/skills.md]", **{"docs/skills.md": "a\n"})
    harness = (tmp_path / "docs/process/harness.yaml").read_text()
    changed = harness.replace("prefix_files: [docs/skills.md]", "extra_dirs: [tools]")
    commit(
        tmp_path,
        **{
            "docs/process/harness.yaml": changed,
            "docs/skills.md": None,
            "tools/AGENTS.md": "# Tools\n",
            "tools/CLAUDE.md": SHIM,
        },
    )
    _, _, attributes = diff(tmp_path, capsys)
    assert files(attributes) == {
        "docs/skills.md": (2, 0),
        "tools/AGENTS.md": (0, 8),
        "tools/CLAUDE.md": (0, 11),
    }


def test_a_side_without_harness_config_measures_nothing_there(tmp_path, capsys):
    """Kills: the push that enables harness failing instead of being measured."""
    (tmp_path / "AGENTS.md").write_text("# Old\n")
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path)
    repo(tmp_path)
    _, _, attributes = diff(tmp_path, capsys)
    assert files(attributes) == {
        "AGENTS.md": (6, 9),
        "CLAUDE.md": (0, 11),
        "src/core/AGENTS.md": (0, 7),
        "src/core/CLAUDE.md": (0, 11),
    }


def test_the_pr_and_its_approval_come_from_the_body(tmp_path, capsys):
    """Kills: approval read from the wrong config side or from hidden text."""
    repo(tmp_path, "approval_marker: 'Owner-ok:'")
    harness = (tmp_path / "docs/process/harness.yaml").read_text()
    commit(
        tmp_path,
        **{
            "AGENTS.md": "# New\n",
            "docs/process/harness.yaml": harness.replace("Owner-ok:", "Mine:"),
        },
    )
    body = tmp_path / "body.md"
    for text, approved in (
        ("Owner-ok: yes\n", True),
        ("Mine: yes\n", False),
        ("<!-- Owner-ok: yes -->\n", False),
    ):
        body.write_text(text)
        _, _, attributes = diff(tmp_path, capsys, "--pr", "7", "--body-file", str(body))
        assert attributes["pr"] == {"intValue": 7}
        assert attributes["approved"] == {"boolValue": approved}, text


def test_a_bad_ref_fails_closed(tmp_path, capsys):
    """Kills: an unreadable push reported as no change."""
    repo(tmp_path)
    code = main(["context", "diff", "nope", "HEAD", "--root", str(tmp_path)])
    assert code == 1
    assert "cannot resolve git ref 'nope'" in capsys.readouterr().err


def test_root_changed_holds_when_any_root_file_changed(tmp_path, capsys):
    """Kills: root_changed requiring every changed file to be a root file."""
    repo(tmp_path)
    commit(tmp_path, **{"CLAUDE.md": SHIM + "x\n", "src/core/AGENTS.md": "# C\n"})
    _, _, attributes = diff(tmp_path, capsys)
    assert set(files(attributes)) == {"CLAUDE.md", "src/core/AGENTS.md"}
    assert attributes["root_changed"] == {"boolValue": True}
