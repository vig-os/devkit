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
    "text",
    [
        "````\n```sh\nx\n```\n````\n",
        "```\nx\n`````\n",
        "~~~\n```\nx\n~~~\n",
        "```\nx\n   ```\n",
        "```\nx\n```\t \n",
        "```\r\nx\r\n```\r\n",
        "```\nx\n```",
        "> ```\n> x\n> ```\n",
        "- ```\n  x\n  ```\n",
    ],
    ids=[
        "longer-fence-wraps-shorter",
        "longer-closer",
        "backticks-inside-tildes",
        "closer-indented-3",
        "closer-trailing-blanks",
        "crlf-closer",
        "closer-without-newline",
        "closer-in-blockquote",
        "closer-in-list-item",
    ],
)
def test_a_commonmark_closer_closes_the_fence(text):
    """Kills: a false "never closed" on a fence CommonMark closes."""
    assert unterminated_block(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "````\nx\n```\n",
        "```\n~~~\n",
        "~~~\n```\n",
        "```\nx\n``` x\n",
        "```\nx\n    ```\n",
        "```\nx\n\t```\n",
        "  ```\nx\n     ```\n",
        "- ```\n  x\n      ```\n",
        "```\nx\n\n",
        "```\nx",
    ],
    ids=[
        "shorter-closer",
        "tildes-inside-backticks",
        "backticks-inside-tildes",
        "closer-with-trailing-text",
        "closer-indented-4",
        "closer-indented-by-tab",
        "closer-indented-4-under-indented-opener",
        "closer-indented-4-in-list-item",
        "trailing-blank-line",
        "no-final-newline",
    ],
)
def test_a_non_closer_leaves_the_fence_open(text):
    """Kills: a lookalike closer (indented 4+ spaces, shorter, other character,
    trailing text) taken as one, so the rest of the file goes unchecked."""
    assert unterminated_block(text) == (1, "code fence")


@pytest.mark.parametrize(
    ("opener", "closer", "canonical"),
    [
        ("<!-- open", "-->", "<!--"),
        ("<pre class='x'>", "</pre>", "<pre"),
        ("<SCRIPT>", "</script>", "<script"),
        ("<style>", "</style>", "<style"),
        ("<textarea>", "</textarea>", "<textarea"),
        ("<?php", "?>", "<?"),
        ("<!DOCTYPE", ">", "<!"),
        ("<![CDATA[", "]]>", "<![CDATA["),
    ],
)
def test_an_unclosed_html_block_is_reported(opener, closer, canonical):
    """Kills: an HTML block of types 1-5 without its end hiding the rest."""
    text = f"text\n\n{opener}\n\n[[hidden]]\n[l](missing.md)\n"
    assert unterminated_block(text) == (3, f"HTML block {canonical}")
    closed = f"text\n\n{opener}\n{closer}\n\n[[seen]]\n"
    assert unterminated_block(closed) is None
    assert references(closed) == [(6, "seen")]


@pytest.mark.parametrize(
    "separator", ["\x0c", "\x0b", "\u2028"], ids=["form-feed", "vertical-tab", "u2028"]
)
@pytest.mark.parametrize(
    ("block", "what"),
    [("<!--", "HTML block <!--"), ("```", "code fence")],
    ids=["comment", "fence"],
)
def test_only_parser_line_breaks_count_as_lines(separator, block, what):
    """Kills: str.splitlines() seeing more lines than the parser, so the block
    seems to end before the file does and the check silently passes."""
    text = f"{block}\nfoo{separator}bar\n[[a]]\n[x](missing.md)\n"
    assert unterminated_block(text) == (1, what)


def test_a_form_feed_in_a_file_with_closed_blocks_passes():
    """Kills: a false failure when the odd separator sits between closed blocks."""
    text = "<!-- a\x0cb -->\n\n```\nc\x0cd\n```\n\n[[seen]] e\x0cf\n"
    assert unterminated_block(text) is None
    assert references(text) == [(7, "seen")]


@pytest.mark.parametrize("newline", ["\r\n", "\r"], ids=["crlf", "cr"])
def test_cr_line_endings_count_as_the_parser_counts_them(newline):
    """Kills: a lone CR file read as one line, hiding an unclosed block."""
    text = newline.join(["text", "", "```", "[[a]]", ""])
    assert unterminated_block(text) == (3, "code fence")


def test_multi_line_code_and_html_spans_keep_later_lines_right():
    """Kills: line drift after a code span or inline tag that spans lines."""
    assert references("a `code\nspan` b\n[[after]]\n") == [(3, "after")]
    assert references("a <span\nid='x'> b\n[[after]]\n") == [(3, "after")]
    assert links("a ``x\ny\nz`` [l](b.md)\n") == [Link(3, "b.md")]


def test_heading_anchors_use_the_rendered_text():
    """Kills: a link to a heading whose code or link text changes the slug."""
    text = "# A `B` [C](x.md) D!\n## Dup\n## Dup\n<span id='pin'></span>\n"
    assert anchors(text) == {"a-b-c-d", "dup", "dup-1", "pin"}
