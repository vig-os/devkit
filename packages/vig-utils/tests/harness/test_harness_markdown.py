"""What refcheck reads from Markdown (CommonMark): references, links, anchors.

Each case names the bypass or false positive it kills. A bypass is prose that a
looser reader masks, so a dangling reference or link silently passes.
"""

from __future__ import annotations

import pytest
from vig_utils.harness.markdown import (
    Link,
    anchors,
    links,
    references,
    unterminated_block,
)


@pytest.mark.parametrize(
    "text",
    [
        "write `<!--` to open\n\n[[missing]]\n\n## H\n\nand `-->` closes\n",
        "> a ` tick\n>\n> [[missing]]\n>\n> another ` tick\n",
        "a ` tick\n# [[missing]]\nanother ` tick\n",
        "a ` tick\n- [[missing]]\n- another ` tick\n",
        "an escaped \\` tick\n[[missing]] and \\` again\n",
        "``a ` span`` then [[missing]] ```b `` c```\n",
    ],
    ids=[
        "comment-opener-in-code-span",
        "blockquote-blank-line",
        "heading-interrupts-paragraph",
        "list-item-interrupts-paragraph",
        "escaped-backtick",
        "backtick-runs-of-different-lengths",
    ],
)
def test_prose_between_lookalike_markers_is_still_read(text):
    """Kills: a code-span or comment lookalike masking the reference after it."""
    assert [name for _, name in references(text)] == ["missing"]


@pytest.mark.parametrize(
    "text",
    [
        "    [[indented]] [x](gone.md)\n",
        "``a [[span]] [x](gone.md)``\n",
        "<!-- [[comment]]\n\n[x](gone.md) -->\n",
        '<div title="[[html]]">\n[x](gone.md)\n</div>\n',
        "~~~\n[[fence]] [x](gone.md)\n~~~\n",
    ],
    ids=["indented-code", "code-span", "comment", "html-block", "fence"],
)
def test_code_and_raw_html_are_not_prose(text):
    """Kills: false failures on examples in code or raw HTML."""
    assert (references(text), links(text)) == ([], [])


def test_links_and_images_carry_the_line_they_are_on():
    """Kills: every link of a paragraph reported at its first line."""
    text = "a [x](one.md)\nb ![y](two.png) [r][ref]\n\n[ref]: three.md\n"
    found = [(link.line, link.target) for link in links(text)]
    assert found == [(1, "one.md"), (2, "two.png"), (2, "three.md")]


def test_an_unclosed_fence_is_reported_only_when_it_runs_to_the_end():
    """Kills: a missing closer hiding the file; a false hit when a quote ends it."""
    assert unterminated_block("x\n\n```sh\n[[a]]\n") == (3, "code fence")
    assert unterminated_block("```\na\n```\n") is None
    assert unterminated_block("> ```\n> a\n\nafter\n") is None


@pytest.mark.parametrize(
    ("opener", "closer"),
    [
        ("<!-- open", "-->"),
        ("<pre>", "</pre>"),
        ("<script>", "</script>"),
        ("<style>", "</style>"),
        ("<textarea>", "</textarea>"),
        ("<?php", "?>"),
        ("<!DOCTYPE", ">"),
        ("<![CDATA[", "]]>"),
    ],
)
def test_an_unclosed_html_block_is_reported(opener, closer):
    """Kills: an HTML block of types 1-5 without its end hiding the rest."""
    text = f"text\n\n{opener}\n\n[[hidden]]\n[l](missing.md)\n"
    assert unterminated_block(text) == (3, f"HTML block {opener.split()[0]}")
    closed = f"text\n\n{opener}\n{closer}\n\n[[seen]]\n"
    assert unterminated_block(closed) is None
    assert references(closed) == [(6, "seen")]


def test_multi_line_code_and_html_spans_keep_later_lines_right():
    """Kills: line drift after a code span or inline tag that spans lines."""
    assert references("a `code\nspan` b\n[[after]]\n") == [(3, "after")]
    assert references("a <span\nid='x'> b\n[[after]]\n") == [(3, "after")]
    assert links("a ``x\ny\nz`` [l](b.md)\n") == [Link(3, "b.md")]


def test_heading_anchors_use_the_rendered_text():
    """Kills: a link to a heading whose code or link text changes the slug."""
    text = "# A `B` [C](x.md) D!\n## Dup\n## Dup\n<span id='pin'></span>\n"
    assert anchors(text) == {"a-b-c-d", "dup", "dup-1", "pin"}
