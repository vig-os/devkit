"""The PR body parser of ``harness prcheck`` (ADR-harness §5; test port 2-4).

Pure unit tests, in both directions: a visible declaration parses, and a hidden
one never counts as a declaration but still reads as Implements-like text, so
it ends the planning exemption. Each docstring names the bypass the case kills.
"""

from __future__ import annotations

import pytest
from vig_utils.harness.contract import validate_harness
from vig_utils.harness.errors import ConfigError
from vig_utils.harness.prbody import Escape, implements_like, parse_body


def parse(text: str):
    return parse_body(text, "ADR-")


# --- visible declarations parse -----------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "Implements: [[alpha]]",
        "   Implements: [[alpha]]",
        "- Implements: [[alpha]]",
        "* Implements: [[alpha]]",
        "- item\n  - Implements: [[alpha]]",
        "Intro\nImplements: [[alpha]]",
        "Use `<!--` to hide\nImplements: [[alpha]]",
        "> <!-- x\n\nImplements: [[alpha]]",
        "> quoted\n\nImplements: [[alpha]]",
        "```\ncode\n```\nImplements: [[alpha]]",
        "<!-- note -->\n\nImplements: [[alpha]]",
        "Implements: \\[\\[alpha]]",
        "Implements: [[alpha]]  \nnext line",
    ],
)
def test_a_visible_declaration_parses(body):
    """Kills: a real declaration missed after a code span, a quote or a comment."""
    parsed = parse(body)
    assert (parsed.declared, parsed.keys, parsed.errors) == (True, ("alpha",), ())


def test_lines_merge_keys_count_once_and_line_numbers_follow_the_source():
    """Kills: only the first line counting, or errors pointing at the wrong line."""
    body = (
        "- Implements: [[alpha]],[[beta]]\r\n"
        "* Implements:\t[[alpha]] , [[old-alpha]]   [[gamma]]\r\n"
        "\r\n"
        "Implements: [[delta]]\r\n"
        "\r\n"
        "Intro <!-- a\nb --> `c\nd`\nImplements: [[x]] oops\n"
    )
    parsed = parse(body)
    assert parsed.keys == ("alpha", "beta", "old-alpha", "gamma", "delta")
    assert parsed.errors == (
        "body line 9: Implements: holds text other than [[key]] references",
    )


# --- hidden forms never declare, but end the planning exemption ---------------


@pytest.mark.parametrize(
    "body",
    [
        "<!-- Implements: [[alpha]] -->",
        "<!--\nImplements: [[alpha]]\n-->",
        "<!-- x\n-->Implements: [[alpha]]",
        "<!--\nImplements: [[alpha]]",
        "Intro <!-- x\nImplements: [[alpha]] -->",
        "> Implements: [[alpha]]",
        "> quoted\nImplements: [[alpha]]",
        "- > Implements: [[alpha]]",
        "```\nImplements: [[alpha]]\n```",
        "```\nImplements: [[alpha]]\n",
        "   ```\nImplements: [[alpha]]\n```",
        "~~~~\nImplements: [[alpha]]\n~~~",
        "````\n```\nImplements: [[alpha]]\n````",
        "- item\n\n      ```\n      Implements: [[alpha]]\n      ```",
        "    Implements: [[alpha]]",
        "<pre>\nImplements: [[alpha]]\n</pre>",
        "`Implements: [[alpha]]`",
        "**Implements:** [[alpha]]",
        "# Implements: [[alpha]]",
        "+ Implements: [[alpha]]",
        "1. Implements: [[alpha]]",
        "implements: [[alpha]]",
        "IMPLEMENTS :: [[alpha]]",
        "Implements**: [[alpha]]",
        "-Implements: [[alpha]]",
        "> Impl&#101;ments: [[alpha]]",
        "<!-- Impl&#x65;ments&#58; [[alpha]] -->",
    ],
)
def test_a_hidden_or_non_prose_declaration_never_counts(body):
    """Kills: a declaration reviewers cannot see (or not prose) conferring scope."""
    parsed = parse(body)
    assert (parsed.declared, parsed.keys, parsed.loose) == (False, (), True)


@pytest.mark.parametrize(
    "body",
    [
        "Implements： [[alpha]]",  # fullwidth colon
        "Imple​ments: [[alpha]]",  # zero-width space (Cf)
        "Imple­ments: [[alpha]]",  # soft hyphen (Cf)
        "Implеments: [[alpha]]",  # Cyrillic e
        "Іmplеmеntѕ: [[alpha]]",  # Cyrillic I, e, s
        "Ｉｍｐｌｅｍｅｎｔｓ: [[alpha]]",
        "\U0001d408mplements: [[alpha]]",  # mathematical bold I
        "Imрlements: [[alpha]]",  # Cyrillic p
        "İmplements: [[alpha]]",  # dotted capital I
    ],
)
def test_confusables_end_the_planning_exemption(body):
    """Kills: a confusable or invisible character dodging the loose detector."""
    parsed = parse(body)
    assert (parsed.declared, parsed.loose) == (False, True)


@pytest.mark.parametrize(
    "body",
    ["This PR implements [[alpha]].", "Implements [[alpha]]", "Refs #1"],
)
def test_a_mention_without_a_colon_is_neither_declared_nor_loose(body):
    """Kills: the loose detector firing on prose, revoking every planning PR."""
    parsed = parse(body)
    assert (parsed.declared, parsed.loose) == (False, False)
    assert implements_like(body) is False


# --- errors on a visible Implements line --------------------------------------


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
    parsed = parse(f"Intro\n\n{line}\n")
    assert parsed.errors == (f"body line 3: Implements: {message}",)
    assert (parsed.declared, parsed.keys) == (True, ())


# --- Cross-scope: -------------------------------------------------------------


def test_escapes_are_parsed_with_their_target_and_reason():
    """Kills: a bulleted escape ignored, or its reason truncated."""
    parsed = parse(
        "- Cross-scope: [[gamma]] shared fixture\n"
        "* Cross-scope: ADR-0003  needs a hook \n"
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
    "prefix",
    [
        {"adr": {"ref_prefix": ""}},
        {"refcheck": {"settings": {"file": "s.toml", "ref_prefix": ""}}},
    ],
)
def test_an_empty_reference_prefix_is_a_config_error(prefix):
    """Kills: an empty prefix making every bare word an ADR escape target."""
    with pytest.raises(ConfigError, match="ref_prefix"):
        validate_harness({"contract": 1, "version": "1.0.0", **prefix})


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
    parsed = parse(f"Implements: [[alpha]]\n\n{line}\n")
    assert (parsed.escapes, parsed.errors) == ((), (f"body line 3: {message}",))


@pytest.mark.parametrize(
    "body",
    [
        "<!-- Cross-scope: [[gamma]] x -->",
        "> Cross-scope: ADR-0003 y",
        "> q\nCross-scope: ADR-0003 y",
        "    Cross-scope: ADR-0003 y",
        "`Cross-scope: ADR-0003 y`",
        "1. Cross-scope: ADR-0003 y",
    ],
)
def test_a_hidden_escape_does_not_count(body):
    """Kills: an escape hidden in a comment, quote or code unlocking paths."""
    parsed = parse(body)
    assert (parsed.escapes, parsed.errors) == ((), ())


MARKUP = (
    "holds markup (code, HTML, a link or emphasis), not plain [[key]] "
    "references; a link reference definition such as [key]: url turns "
    "[[key]] into a link"
)


@pytest.mark.parametrize(
    ("body", "line"),
    [
        ("[alpha]: https://example.com\n\nImplements: [[alpha]]", 3),
        ("Implements: <!-- note --> [[alpha]]", 1),
        ("Implements: `[[alpha]]`", 1),
        ("Implements: [[alpha]] *now*", 1),
        ("Implements: [[alpha]] <!-- a\nb -->", 1),
        ("Intro <!-- a\nb -->Implements: [[alpha]]", 2),
    ],
)
def test_an_implements_line_with_markup_fails_closed(body, line):
    """Kills: markup (a link definition, say) silently dropping a declared key."""
    parsed = parse(body)
    assert parsed.errors == (f"body line {line}: Implements: {MARKUP}",)
    assert (parsed.declared, parsed.keys) == (True, ())


def test_entities_are_decoded_before_the_loose_fold():
    """Kills: ``Impl&#101;ments:`` dodging the loose detector in hidden text."""
    assert implements_like("Impl&#101;ments&colon; [[a]]") is True
    assert implements_like("Impl&amp;ements: [[a]]") is False


# --- mutation-found cases (#2121 slice 5d) --------------------------------------


def test_every_bad_escape_line_is_reported():
    """Kills: a later line clearing the errors before it: a valid Implements:
    line after bad Cross-scope lines dropping their errors."""
    body = "Cross-scope: [[a]]\n\nCross-scope: ADR-0001\n\nImplements: [[a]]\n"
    assert list(parse(body).errors) == [
        "body line 1: Cross-scope [[a]] has no reason",
        "body line 3: Cross-scope ADR-0001 has no reason",
    ]
