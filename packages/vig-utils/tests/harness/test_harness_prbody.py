"""The PR body parser of ``harness prcheck`` (ADR-harness §5; test port 2-4).

Pure unit tests: each docstring names the bypass the case kills.
"""

from __future__ import annotations

import pytest
from vig_utils.harness.prbody import Escape, clean, implements_like, parse_body


def parse(text: str):
    return parse_body(text, "ADR-")


# --- cleaning -----------------------------------------------------------------


def test_cleaning_keeps_line_numbers_and_drops_hidden_text():
    """Kills: a cleaned body shifting the line numbers its errors report."""
    raw = "a <!-- b --> c\n<!--\nx\n-->tail\n> q\n```\ncode\n````\nafter\nd\n"
    assert clean(raw).split("\n") == ["a  c", *[""] * 7, "after", "d", ""]


@pytest.mark.parametrize(
    "body",
    [
        "<!-- Implements: [[alpha]] -->",
        "<!--\nImplements: [[alpha]]\n-->",
        "<!-- x\n-->Implements: [[alpha]]",
        "<!--\nImplements: [[alpha]]",
        "> Implements: [[alpha]]",
        "   > Implements: [[alpha]]",
        "```\nImplements: [[alpha]]\n```",
        "```\nImplements: [[alpha]]\n",
        "   ```\nImplements: [[alpha]]\n```",
        "Intro <!-- x\nImplements: [[alpha]]",
        "~~~~\nImplements: [[alpha]]\n~~~",
        "````\n```\nImplements: [[alpha]]\n````",
        "~~~\n```\nImplements: [[alpha]]\n~~~",
        "- > Implements: [[alpha]]",
    ],
)
def test_hidden_quoted_or_commented_declarations_do_not_count(body):
    """Kills: a declaration reviewers cannot see conferring scope."""
    parsed = parse(body)
    assert (parsed.declared, parsed.keys, parsed.loose) == (False, (), True)


def test_a_fence_closes_only_on_its_own_character_and_length():
    """Kills: a shorter or other-character fence ending the block early."""
    assert parse("````\n```\nx\n````\nImplements: [[a]]").keys == ("a",)
    assert clean("~~~\n```\nx\n~~~\ny") == "\n\n\n\ny"


def test_text_around_an_inline_comment_stays_and_an_unclosed_one_hides_the_rest():
    """Kills: a line dropped for an inline comment, or text after ``<!--`` kept."""
    assert parse("Implements: <!-- note --> [[alpha]]").keys == ("alpha",)
    assert parse("Implements: [[alpha]] <!-- [[beta]]\nx -->").keys == ("alpha",)
    assert clean("   > q\n    > code") == "\n    > code"


# --- Implements: --------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "loose"),
    [
        ("This PR implements [[alpha]].", False),
        ("Implements [[alpha]]", False),
        ("`Implements: [[alpha]]`", True),
        ("implements: [[alpha]]", True),
        ("IMPLEMENTS :: [[alpha]]", True),
        ("Implements​: [[alpha]]", True),
        ("x Implements: [[alpha]]", True),
        ("-Implements: [[alpha]]", True),
    ],
)
def test_a_mention_is_not_a_declaration(body, loose):
    """Kills: prose, code or a mis-cased keyword read as a declaration."""
    parsed = parse(body)
    assert (parsed.declared, parsed.loose) == (False, loose)
    assert implements_like(body) is loose


def test_lines_merge_keys_count_once_and_bullets_are_recognised():
    """Kills: only the first Implements line counting, or a bulleted one ignored."""
    body = (
        "  - Implements: [[alpha]],[[beta]]\n"
        "* Implements:\t[[alpha]] , [[old-alpha]]   [[gamma]]\n"
        "\tImplements: [[delta]]\r\n"
    )
    parsed = parse(body)
    assert parsed.keys == ("alpha", "beta", "old-alpha", "gamma", "delta")
    assert (parsed.declared, parsed.errors) == (True, ())


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("Implements: [[alpha]] and docs", "holds text other than [[key]] references"),
        ("Implements: [[alpha]]; [[beta]]", "holds text other than [[key]] references"),
        ("Implements: [[Alpha]]", "holds text other than [[key]] references"),
        ("Implements: [[alpha]", "holds text other than [[key]] references"),
        ("Implements:", "names no [[key]]"),
        ("- Implements: , ", "names no [[key]]"),
    ],
)
def test_other_text_on_an_implements_line_is_an_error(line, message):
    """Kills: a typo silently dropping a key from the declared scope."""
    parsed = parse(f"Intro\n{line}\n")
    assert parsed.errors == (f"body line 2: Implements: {message}",)
    assert parsed.declared is True
    assert parsed.keys == ()


# --- Cross-scope: -------------------------------------------------------------


def test_escapes_are_parsed_with_their_target_and_reason():
    """Kills: a bulleted escape ignored, or its reason truncated."""
    parsed = parse(
        "- Cross-scope: [[gamma]] shared fixture\n* Cross-scope: ADR-0003  needs a hook \n"
    )
    assert parsed.escapes == (
        Escape(1, "gamma", None, "shared fixture"),
        Escape(2, None, "ADR-0003", "needs a hook"),
    )
    assert [e.target for e in parsed.escapes] == ["[[gamma]]", "ADR-0003"]
    assert parsed.errors == ()


def test_the_adr_prefix_comes_from_config():
    """Kills: a hard-coded ``ADR-`` prefix rejecting a consumer's own."""
    parsed = parse_body("Cross-scope: DEC-7 why\n", "DEC-")
    assert parsed.escapes == (Escape(1, None, "DEC-7", "why"),)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("Cross-scope: [[gamma]]", "Cross-scope [[gamma]] has no reason"),
        ("Cross-scope: ADR-0003  ", "Cross-scope ADR-0003 has no reason"),
        (
            "Cross-scope: tools why",
            "Cross-scope needs [[key]] or ADR-NNNN, then a reason",
        ),
        (
            "Cross-scope: [[Gamma]] why",
            "Cross-scope needs [[key]] or ADR-NNNN, then a reason",
        ),
        ("Cross-scope:", "Cross-scope needs [[key]] or ADR-NNNN, then a reason"),
    ],
)
def test_an_escape_without_a_target_or_reason_is_an_error(line, message):
    """Kills: an escape that names nothing, or gives no reason, still parsed."""
    parsed = parse(f"Implements: [[alpha]]\n{line}\n")
    assert (parsed.escapes, parsed.errors) == ((), (f"body line 2: {message}",))


def test_a_hidden_escape_does_not_count():
    """Kills: an escape hidden in a comment or quote unlocking paths."""
    parsed = parse("<!-- Cross-scope: [[gamma]] x -->\n> Cross-scope: ADR-0003 y\n")
    assert parsed.escapes == ()
