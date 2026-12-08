"""``harness render``: the governing-ADRs block of per-folder AGENTS.md (§7).

The fixture config's context directories are ``src/core`` and ``tests/core``
(ADR 0001's ``Scope``) and ``docs/guide`` (an ``area_paths`` glob). Each case's
docstring names the bypass it kills.
"""

from __future__ import annotations

from test_harness_tracking import item
from test_harness_views import fixture, render

BEGIN = "<!-- harness:governing-adrs:begin -->"
END = "<!-- harness:governing-adrs:end -->"
CORE = "src/core/AGENTS.md"
ONE = "- [ADR-0001](../../docs/adr/0001-core-layout.md): Core layout (accepted)"


def nested(head: str = "# Core\n\nRules.\n\n", tail: str = "\nAfter.\n") -> str:
    return f"{head}{BEGIN}\n{END}\n{tail}"


def adr(title: str, status: str, scope: str) -> str:
    return f"# {title}\n- Status: {status}\n- Scope: {scope}\n- Areas: core\n"


def test_render_fills_the_block_and_leaves_the_rest(tmp_path, capsys):
    """Kills: a missing block render, or text outside the markers rewritten."""
    fixture(tmp_path, item("a"), **{CORE: nested(), "docs/guide/AGENTS.md": nested()})
    assert render(tmp_path, capsys)[0] == 0
    assert (tmp_path / CORE).read_text() == (
        f"# Core\n\nRules.\n\n{BEGIN}\n{ONE}\n{END}\n\nAfter.\n"
    )
    guide = (tmp_path / "docs/guide/AGENTS.md").read_text()
    assert f"{BEGIN}\n- None.\n{END}" in guide


def test_only_live_adrs_rooted_at_the_folder_govern_it(tmp_path, capsys):
    """Kills: listing dead ADRs, ADRs of another folder, or an unstable order."""
    files = {
        CORE: nested(),
        "docs/adr/0003-gen.md": adr("Gen", "proposed", "`src/core/*.py`"),
        "docs/adr/0002-old.md": adr("Old", "rejected", "`src/core/**`"),
        "docs/adr/0004-lib.md": adr("Lib", "accepted", "`src/core/lib/**`"),
    }
    fixture(tmp_path, item("a"), **files)
    assert render(tmp_path, capsys)[0] == 0
    block = (tmp_path / CORE).read_text().split(BEGIN)[1].split(END)[0]
    assert block == (
        f"\n{ONE}\n- [ADR-0003](../../docs/adr/0003-gen.md): Gen (proposed)\n"
    )


def test_render_check_reports_a_stale_block(tmp_path, capsys):
    """Kills: a block that drifted from the ADR Scope lines passing --check."""
    fixture(tmp_path, item("a"), **{CORE: nested()})
    code, _, err = render(tmp_path, capsys, "--check")
    assert code == 1
    assert f"{CORE}: out of date; run `harness render`" in err
    assert (tmp_path / CORE).read_text() == nested()
    render(tmp_path, capsys)
    assert render(tmp_path, capsys, "--check")[0] == 0


def test_files_without_the_block_or_outside_context_dirs_are_untouched(
    tmp_path, capsys
):
    """Kills: render writing into an AGENTS.md that never opted in, the root
    pair (R7 keeps blocks out of it), or a folder that is no context directory."""
    files = {
        CORE: "# Core\n",
        "AGENTS.md": nested("# Root\n"),
        "lib/AGENTS.md": nested("# Lib\n"),
    }
    fixture(tmp_path, item("a"), **files)
    assert render(tmp_path, capsys)[0] == 0
    for path, text in files.items():
        assert (tmp_path / path).read_text() == text, path


def test_a_malformed_block_fails_and_is_left_alone(tmp_path, capsys):
    """Kills: splicing into a file whose markers do not pair, losing text."""
    for at, text in enumerate((f"{BEGIN}\n{BEGIN}\n{END}\n", f"{END}\n{BEGIN}\n")):
        root = tmp_path / str(at)
        fixture(root, item("a"), **{CORE: text})
        code, _, err = render(root, capsys)
        assert code == 1
        assert f"{CORE}: needs one {BEGIN!r} line and one {END!r} line after it" in err
        assert (root / CORE).read_text() == text
