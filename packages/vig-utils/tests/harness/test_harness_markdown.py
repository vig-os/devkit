"""What refcheck reads from Markdown (CommonMark): references, links, anchors.

Each case names the bypass or false positive it kills. A bypass is prose that a
looser reader masks, so a dangling reference or link silently passes.
"""

from __future__ import annotations

import pytest
from vig_utils.harness.markdown import anchors, links, references, unclosed_fence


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
    assert unclosed_fence("x\n\n```sh\n[[a]]\n") == 3
    assert unclosed_fence("```\na\n```\n") is None
    assert unclosed_fence("> ```\n> a\n\nafter\n") is None


def test_heading_anchors_use_the_rendered_text():
    """Kills: a link to a heading whose code or link text changes the slug."""
    text = "# A `B` [C](x.md) D!\n## Dup\n## Dup\n<span id='pin'></span>\n"
    assert anchors(text) == {"a-b-c-d", "dup", "dup-1", "pin"}
