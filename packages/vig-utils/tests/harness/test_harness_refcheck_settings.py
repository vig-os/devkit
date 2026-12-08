"""``harness refcheck`` R8: settings references (ADR-harness §5; test port 9).

Every case runs against synthetic fixture config in a temp git repo; its
docstring names the bypass it kills.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from test_harness_refcheck import ADR1, commit, failures, make

if TYPE_CHECKING:
    from pathlib import Path


SETTINGS = "config/settings.toml"
R8 = f", settings: {{file: {SETTINGS}, ref_prefix: 'setting:'}}"
TOML = (
    '[batch]\nsize = 400\nratio = 0.5\nname = "x"\nflag = true\n'
    "[batch.deep]\nlist = [1, 2]\n"
)
ADR2 = "docs/adr/0002-next.md"


def with_settings(root: Path, text: str, **files: str) -> Path:
    """A repo listing R8, with ``text`` as docs/a.md and the TOML settings file."""
    return make(root, "R8", R8, **{SETTINGS: TOML, "docs/a.md": text, **files})


def test_r8_references_resolve_to_keys_of_the_settings_file(tmp_path, capsys):
    """Kills: a renamed or misspelt setting still cited by the docs."""
    text = (
        "`setting:batch.size`, `setting:batch.deep.list` and `setting:batch`\n\n"
        "`setting:batch.gone` and `setting:nope.x` and `setting:batch.size.x`\n"
    )
    with_settings(tmp_path, text)
    message = f"resolves to no key of {SETTINGS}"
    assert failures(tmp_path, capsys) == [
        f"R8: docs/a.md:3: setting:batch.gone {message}",
        f"R8: docs/a.md:3: setting:nope.x {message}",
        f"R8: docs/a.md:3: setting:batch.size.x {message}",
    ]


def test_r8_shown_defaults_equal_the_file_value_and_type(tmp_path, capsys):
    """Kills: a stale default, or 1 passing for true and 400.0 for 400."""
    text = (
        "`setting:batch.size` (default `400`). `setting:batch.name` (default "
        '`"x"`)\n`setting:batch.deep.list` (default `[1, 2]`)\n\n'
        "`setting:batch.ratio` (default `0.25`)\n"
        "`setting:batch.flag` (default `1`)\n"
        "`setting:batch.size` (default `400.0`), see above\n"
    )
    with_settings(tmp_path, text)
    assert failures(tmp_path, capsys) == [
        f"R8: docs/a.md:4: setting:batch.ratio shows default 0.25, but {SETTINGS} "
        "has 0.5",
        f"R8: docs/a.md:5: setting:batch.flag shows default 1, but {SETTINGS} has True",
        f"R8: docs/a.md:6: setting:batch.size shows default 400.0, but {SETTINGS} "
        "has 400",
    ]


def test_r8_a_malformed_default_fails_instead_of_passing(tmp_path, capsys):
    """Kills: an unparsable or near-miss default silently going unchecked."""
    text = (
        "`setting:batch.size` (default `four hundred`)\n\n"
        "`setting:batch.size` (default 400)\n"
    )
    with_settings(tmp_path, text)
    assert failures(tmp_path, capsys) == [
        "R8: docs/a.md:1: setting:batch.size default `four hundred` is not a TOML "
        "value",
        "R8: docs/a.md:3: setting:batch.size: write a shown default as "
        "(default `VALUE`)",
    ]


def test_r8_only_whole_code_spans_are_references(tmp_path, capsys):
    """Kills: false positives on prose, longer spans and code blocks."""
    text = (
        "setting:batch.gone in prose, `see setting:batch.gone`\n\n"
        "```toml\n`setting:batch.gone`\n```\n"
    )
    with_settings(tmp_path, text)
    assert failures(tmp_path, capsys) == []


def test_r8_quoted_and_malformed_keys_say_so(tmp_path, capsys):
    """Kills: a quoted key passing unchecked because it cannot be walked."""
    text = '`setting:batch."a.b"` `setting:` `setting:batch..size`\n'
    with_settings(tmp_path, text)
    assert failures(tmp_path, capsys) == [
        'R8: docs/a.md:1: setting:batch."a.b": quoted keys are unsupported',
        "R8: docs/a.md:1: setting: is not a dotted path of bare TOML keys",
        "R8: docs/a.md:1: setting:batch..size is not a dotted path of bare TOML keys",
    ]


def test_r8_frozen_bodies_are_skipped_but_headers_checked(tmp_path, capsys):
    """Kills: a frozen ADR hiding a header reference, or a proposed ADR quoting
    an accepted status line skipping its body."""
    accepted = (
        "# Core layout\n- Status: accepted\n- Scope: `src/core/**`\n- Areas: core\n"
        "- Tuning: `setting:batch.size` (default `300`), `setting:gone`\n"
        "\nBody cites `setting:also.gone` (default `1`).\n"
    )
    quoting = (
        "# Next\n- Status: proposed\n- Scope: —\n- Areas: core\n\nIt said:\n\n"
        "- Status: accepted\n\nand `setting:quoted.gone`\n"
    )
    with_settings(tmp_path, "", **{ADR1: accepted, ADR2: quoting})
    assert failures(tmp_path, capsys) == [
        f"R8: {ADR1}:5: setting:batch.size shows default 300, but {SETTINGS} has 400",
        f"R8: {ADR1}:5: setting:gone resolves to no key of {SETTINGS}",
        f"R8: {ADR2}:10: setting:quoted.gone resolves to no key of {SETTINGS}",
    ]


def test_r8_an_adr_accepted_in_the_change_is_still_checked(tmp_path, capsys):
    """Kills: accepting an ADR in the same PR to exempt its broken references."""
    body = "\n`setting:gone`\n"
    head = "# Next\n- Status: proposed\n- Scope: —\n- Areas: core\n"
    with_settings(tmp_path, "", **{ADR2: head + body})
    commit(tmp_path)
    (tmp_path / ADR2).write_text(head.replace("proposed", "accepted") + body)
    assert failures(tmp_path, capsys, "--base", "HEAD") == [
        f"R8: {ADR2}:6: setting:gone resolves to no key of {SETTINGS}"
    ]


def test_r8_the_settings_file_must_exist_parse_and_be_toml(tmp_path, capsys):
    """Kills: a missing or broken settings file read as "no keys to check"."""
    with_settings(tmp_path, "`setting:batch.size`\n", **{SETTINGS: "a = [\n"})
    (found,) = failures(tmp_path, capsys)
    assert found.startswith(f"R8: {SETTINGS}: invalid TOML: ")
    (tmp_path / SETTINGS).unlink()
    assert failures(tmp_path, capsys) == [f"R8: {SETTINGS}: not found"]
    make(tmp_path, "R8", ", settings: {file: config/s.yaml, ref_prefix: 's:'}")
    assert failures(tmp_path, capsys) == [
        "docs/process/harness.yaml: refcheck.settings.file must be a .toml file"
    ]


def test_r8_a_default_must_close_right_after_its_value(tmp_path, capsys):
    """Kills: `` (default `1` or `2`)`` read as a default of 1."""
    with_settings(tmp_path, "`setting:batch.size` (default `400` or `500`)\n")
    assert failures(tmp_path, capsys) == [
        "R8: docs/a.md:1: setting:batch.size: write a shown default as "
        "(default `VALUE`)"
    ]


def test_r8_an_unclosed_fence_fails_instead_of_hiding_the_rest(tmp_path, capsys):
    """Kills: one unclosed fence exempting every later settings reference."""
    with_settings(tmp_path, "text\n\n```\n`setting:batch.gone`\n")
    assert failures(tmp_path, capsys) == [
        "R8: docs/a.md:3: code fence is never closed; the rest of the file is not "
        "checked"
    ]


def test_r8_a_line_break_before_the_default_is_the_single_space(tmp_path, capsys):
    """Kills: a soft or hard line break hiding a stale default from the check."""
    text = (
        "`setting:batch.size`\n(default `300`)\n\n"
        "`setting:batch.ratio`\\\n(default `0.25`)\n\n"
        '`setting:batch.name`\n(default `"x"`)\n'
    )
    with_settings(tmp_path, text)
    assert failures(tmp_path, capsys) == [
        f"R8: docs/a.md:1: setting:batch.size shows default 300, but {SETTINGS} "
        "has 400",
        f"R8: docs/a.md:4: setting:batch.ratio shows default 0.25, but {SETTINGS} "
        "has 0.5",
    ]


def test_r8_prose_after_a_reference_starting_with_default_fails(tmp_path, capsys):
    """Kills: '(default behaviour applies)' read as no default and passing silently."""
    with_settings(tmp_path, "`setting:batch.size` (default behaviour applies)\n")
    assert failures(tmp_path, capsys) == [
        "R8: docs/a.md:1: setting:batch.size: write a shown default as "
        "(default `VALUE`)"
    ]


# --- mutation-found cases (#2121 slice 5b) --------------------------------------


def test_r8_table_and_array_defaults_compare_key_by_key(tmp_path, capsys):
    """Kills: a shown table or array passing with a missing key, another value or
    another length, or an equal one failing."""
    table = "[t]\nv = {a = 1, b = [1, 2]}\n"
    text = (
        "`setting:t.v` (default `{a = 1, b = [1, 2]}`)\n"
        "`setting:t.v` (default `{a = 1}`)\n"
        "`setting:t.v` (default `{a = 2, b = [1, 2]}`)\n"
        "`setting:batch.deep.list` (default `[1]`)\n"
        "`setting:batch.deep.list` (default `[1, 3]`)\n"
    )
    with_settings(tmp_path, text, **{SETTINGS: TOML + table})
    has = f"but {SETTINGS} has"
    assert failures(tmp_path, capsys) == [
        f"R8: docs/a.md:2: setting:t.v shows default {{a = 1}}, {has} "
        "{'a': 1, 'b': [1, 2]}",
        f"R8: docs/a.md:3: setting:t.v shows default {{a = 2, b = [1, 2]}}, {has} "
        "{'a': 1, 'b': [1, 2]}",
        f"R8: docs/a.md:4: setting:batch.deep.list shows default [1], {has} [1, 2]",
        f"R8: docs/a.md:5: setting:batch.deep.list shows default [1, 3], {has} [1, 2]",
    ]


def test_r8_a_single_quoted_key_says_quoted_keys_are_unsupported(tmp_path, capsys):
    """Kills: a single-quoted key reported as a malformed path, hiding the rule."""
    with_settings(tmp_path, "`setting:batch.'size'`\n")
    assert failures(tmp_path, capsys) == [
        "R8: docs/a.md:1: setting:batch.'size': quoted keys are unsupported"
    ]


def test_r8_a_frozen_header_with_a_dangling_default_fails(tmp_path, capsys):
    """Kills: a frozen ADR's header text rebuilt so that a reference ending its
    line in '(default' no longer reads as a malformed shown default, on a middle
    header line or the last one."""
    dangling = "- Tuning: `setting:batch.size` (default\n"
    head = "# Core layout\n- Status: accepted\n- Scope: `src/core/**`\n"
    for header, line in (
        (head + dangling + "- Areas: core\n", 4),
        (head + "- Areas: core\n" + dangling, 5),
    ):
        with_settings(tmp_path, "", **{ADR1: header + "\nBody.\n"})
        assert failures(tmp_path, capsys) == [
            f"R8: {ADR1}:{line}: setting:batch.size: write a shown default as "
            "(default `VALUE`)"
        ]
