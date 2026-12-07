"""A synthetic consumer repo for ``harness prcheck`` (ADR-harness §5); no real config.

The base commit is the branch ``base``; :func:`change` commits the PR on top of it.
Areas: ``core`` owns ADR 0001's ``src/core/**`` and ADR 0004's ``src/part/*.py``
and ``src/gen/**/*.py``;
``tools`` owns the accepted ADR 0003's ``src/tools/**`` plus ``scripts/**``, and
the superseded ADR 0002's ``src/old/**`` no longer; ``docs`` owns ``docs/guide/**``.
"""

from __future__ import annotations

import json
import shutil
from typing import TYPE_CHECKING

import yaml
from harness_fixtures import consumer, git
from vig_utils.harness.cli import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

ITEMS = "docs/tracking/items.yaml"
ROADMAP = "docs/ROADMAP.md"
BUG_TEST = "tests/core/test_bug_old.py"
MARKED = '@pytest.mark.xfail(reason="[[{key}]]")\ndef test_it():\n    pass\n'
OWNERSHIP = """\
areas: [core, docs, tools]
area_paths: {docs: ['docs/guide/**'], tools: ['scripts/**']}
always_allowed: ['docs/tracking/**', docs/ROADMAP.md]
shared: ['tests/helpers/**', 'src/util/**']
paired_tests: ['tests/test_{module}.py']
surface: [src/core/api.py]
"""
ADRS = {
    "docs/adr/0001-core-layout.md": ("accepted", "`src/core/**`", "core"),
    "docs/adr/0002-old.md": ("superseded by 0003", "`src/old/**`", "tools"),
    "docs/adr/0003-tools.md": ("accepted", "`src/tools/**`", "tools"),
    "docs/adr/0004-part.md": ("proposed", "`src/part/*.py`, `src/gen/**/*.py`", "core"),
}


def item(key: str, areas: tuple[str, ...] = ("core",), **fields) -> dict:
    """A valid open feature item; ``fields`` override."""
    return {
        "key": key,
        "title": f"Title {key}",
        "kind": "feature",
        "milestone": "m1",
        "areas": list(areas),
        "status": "decided",
        "summary": "S.",
        "source": ["src/core/a.py"],
        "verify": [{"method": "test", "ref": "tests/core/test_a.py"}],
        **fields,
    }


def bug(key: str, repro: str | None = None, **fields) -> dict:
    """A complete open edge item whose repro test is ``repro``."""
    repro = repro or f"tests/core/test_{key.replace('-', '_')}.py"
    edge = {"concern": "correctness", "found_in": "#1", "repro": repro}
    return item(key, kind="bug", **edge | fields)


BASE_ITEMS = [
    item("alpha", aliases=["old-alpha"]),
    item("beta", ("docs",)),
    item("gamma", ("tools",)),
    item("shipped", status="done"),
    bug("bug-old"),
]


def items(*extra: dict, base: list[dict] | None = None) -> str:
    return yaml.safe_dump([*(BASE_ITEMS if base is None else base), *extra])


def make(root: Path, rules: str = "scope", extra: str = "", **files: str) -> Path:
    """Commit the base config with ``prcheck.rules: [rules]`` and branch ``base`` there."""
    adrs = {
        path: f"# T\n- Status: {status}\n- Scope: {scope}\n- Areas: {areas}\n\nBody.\n"
        for path, (status, scope, areas) in ADRS.items()
    }
    content = {
        "ownership": OWNERSHIP,
        "adr": None,
        ITEMS: items(),
        BUG_TEST: MARKED.format(key="bug-old"),
        ROADMAP: "# Roadmap\n",
        ".gitignore": ".harness/\n",
        "src/core/api.py": "API = 1\n",
        **adrs,
        **files,
    }
    harness = (
        f"prcheck: {{rules: [{rules}], owners: [boss]}}\n"
        "batch: {pr_max_changed_lines: 20, open_prs_max: 2, edge_items_max_per_pr: 1}\n"
    )
    root.mkdir(exist_ok=True)
    consumer(root, harness + extra, **content)
    git(root, "init", "-q", "-b", "main")
    commit(root)
    git(root, "branch", "base")
    return root


def commit(root: Path) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "c")


def change(root: Path, **files: str | None) -> None:
    """Write (None deletes) ``files`` and commit them as the PR head."""
    for path, text in files.items():
        target = root / path
        if text is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
    commit(root)


def advance_base(root: Path, **files: str) -> None:
    """Commit ``files`` on ``base`` after the PR forked, then return to the PR."""
    git(root, "switch", "-q", "base")
    change(root, **files)
    git(root, "switch", "-q", "main")


def run(
    root: Path, capsys: pytest.CaptureFixture[str], body: str, *args: str
) -> tuple[int, str, list[str]]:
    """Run prcheck against ``base`` with ``body``; return code, stdout, failures."""
    body_file = root / ".git" / "PR_BODY.md"
    body_file.write_text(body)
    argv = ["prcheck", "--root", str(root), "--base", "base"]
    code = main([*argv, "--body-file", str(body_file), *args])
    out, err = capsys.readouterr()
    lines = [line.removeprefix("harness prcheck: ") for line in err.splitlines()]
    lines = [line for line in lines if not line.startswith(("warning: ", "FAILED"))]
    assert (code == 0) is (lines == []), err
    return code, out, lines


def failures(
    root: Path, capsys: pytest.CaptureFixture[str], body: str, *args: str
) -> list[str]:
    return run(root, capsys, body, *args)[2]


def without_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Set ``PATH`` to a directory holding only ``git``."""
    bin_dir = tmp_path / "nogh"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(bin_dir))


def last_resource(root: Path) -> dict:
    """The resource attributes of the last record, decoded."""
    line = (root / ".harness/events.jsonl").read_text().splitlines()[-1]
    resource = json.loads(line)["resourceLogs"][0]["resource"]
    return {a["key"]: a["value"]["stringValue"] for a in resource["attributes"]}


def last_event(root: Path) -> dict:
    """The attributes of the last ``harness.prcheck`` record, decoded."""
    line = (root / ".harness/events.jsonl").read_text().splitlines()[-1]
    record = json.loads(line)["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
    assert record["eventName"] == "harness.prcheck"
    return {a["key"]: a["value"] for a in record["attributes"]}
