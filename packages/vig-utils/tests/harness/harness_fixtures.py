"""Synthetic harness config fixtures (ADR-harness §2); no real consumer config."""

from __future__ import annotations

import re
import subprocess
import textwrap
from pathlib import Path

import pytest

HARNESS = "docs/process/harness.yaml"
OWNERSHIP = "docs/process/ownership.yaml"
MILESTONES = "docs/tracking/milestones.yaml"
NOW = "docs/tracking/now.yaml"
ADR = "docs/adr/0001-core-layout.md"
# Schema keywords that say what a value is; the schema walks share this one list.
TYPED = ("type", "$ref", "enum", "const")

MINIMAL = {
    HARNESS: "contract: 1\nversion: 1.0.0\n",
    OWNERSHIP: "areas: [core, docs]\narea_paths: {docs: ['docs/guide/**']}\n",
    MILESTONES: "- {id: m1, title: First}\n- {id: later, title: Later, backlog: true}\n",
    NOW: "updated: 2026-12-07\nfocus: []\nwaiting: []\nnotes: []\n",
    ADR: "# Core layout\n- Status: accepted\n- Scope: `src/core/**`, `tests/core/**`\n"
    "- Areas: core\n\nBody text.\n",
    "docs/adr/README.md": "# ADR index\n",
}
# The ADR whose §2 sketch is the single source of the documented harness.yaml
# defaults: the schema defaults and the scaffolded seed must both equal it.
ADR_DOC = Path(__file__).resolve().parents[4] / "docs/rfcs/ADR-harness.md"


def adr_sketch(text: str) -> str:
    """The first fenced YAML block of ADR-harness §2: the harness.yaml sketch.

    The ADR is the single source of the documented defaults ("every path below
    is the default"), so a drift between the ADR and the schema, or between the
    ADR and the scaffolded seed, fails a test.
    """
    section = text.split("### 2. Consumer config contract", 1)
    match = re.search(r"^```yaml\n(.*?)^```$", section[-1], re.DOTALL | re.MULTILINE)
    if len(section) != 2 or match is None:
        raise AssertionError(f"no §2 harness.yaml sketch found in {ADR_DOC}")
    return match[1]


# The manifest and AGENTS.md that the default ``harness_files`` globs and the
# resource stamp need (ADR-harness §3).
MANIFEST = (
    "# vig-os devkit configuration\nDEVKIT_VERSION=2.0.0\nDEVKIT_REPO=owner/name\n"
)
AGENTS = "# Agents\n"


def write_repo(
    root: Path, harness_extra: str = "", **files: str | bytes | None
) -> Path:
    """Write MINIMAL plus overrides (keyed by MINIMAL's constant names) to root."""
    names = {"harness": HARNESS, "ownership": OWNERSHIP, "milestones": MILESTONES}
    names |= {"now": NOW, "adr": ADR}
    content = dict(MINIMAL)
    for name, text in files.items():
        content[names.get(name, name)] = text
    if isinstance(content[HARNESS], str):
        content[HARNESS] += textwrap.dedent(harness_extra)
    for rel, text in content.items():
        if text is not None:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            data = text if isinstance(text, bytes) else text.encode()
            path.write_bytes(data)
    return root


def consumer(root: Path, harness_extra: str = "", **files: str | None) -> Path:
    """The minimal config plus the manifest and AGENTS.md that the default globs need."""
    files = {".vig-os": MANIFEST, "AGENTS.md": AGENTS, **files}
    return write_repo(root, harness_extra, **files)


def git(root: Path, *args: str) -> str:
    """Run git in root with a fixed synthetic identity."""
    env_args = ["-c", "user.name=fixture", "-c", "user.email=fixture@example.com"]
    return subprocess.run(
        ["git", "-C", str(root), *env_args, *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A working tree holding the minimal valid config."""
    return write_repo(tmp_path)
