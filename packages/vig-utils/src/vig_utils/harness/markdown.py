"""The Markdown that refcheck reads: references, links and anchors.

Files are parsed by markdown-it-py in CommonMark mode, so block structure,
code spans, escapes and raw HTML follow the spec rather than a lookalike regex.
Only rendered prose counts:

- ``[[name]]`` references are read from the ``text`` of inline content;
- link targets are the ``href`` of links and the ``src`` of images, which
  includes reference-style links (``[text][label]``) with a definition;
- nothing is read from inline code, indented or fenced code blocks, or raw HTML
  (blocks, inline tags and comments).

Line numbers are the 1-based line each reference or link is on.

A fence that is never closed runs to the end of the file, as CommonMark says.
:func:`unclosed_fence` reports where it opened, so refcheck fails on it rather
than silently skipping the rest of the file.

Known limits:

- a reference or link inside raw HTML is not checked, and neither is an
  ``href`` written as HTML;
- a reference definition that no link uses renders nothing, so its target is
  not checked; a broken reference-style link is reported at its use;
- an escaped bracket still renders a bracket, so ``\\[[name]]`` is read as a
  reference;
- anchors are GitHub's heading slugs (from the heading's rendered text and code;
  a repeated slug gets ``-1``, ``-2``, …) plus the ``id`` and ``name`` of
  elements in raw HTML.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from markdown_it import MarkdownIt

if TYPE_CHECKING:
    from collections.abc import Iterator

    from markdown_it.token import Token

_PARSER = MarkdownIt("commonmark")
_REFERENCE = re.compile(r"\[\[([^\[\]\n]+)\]\]")
_HTML_ID = re.compile(r"<[a-zA-Z][^>]*?\s(?:id|name)\s*=\s*[\"']([^\"']+)[\"']")
_BREAKS = ("softbreak", "hardbreak")
_HTML = ("html_block", "html_inline")


@dataclass(frozen=True)
class Link:
    """A link target as written, with the 1-based line it is on."""

    line: int
    target: str


@lru_cache(maxsize=64)
def _tokens(text: str) -> tuple[Token, ...]:
    return tuple(_PARSER.parse(text))


def _inline(text: str) -> Iterator[tuple[int, Token]]:
    """Every inline child token of prose, with the 1-based line it is on."""
    for block in _tokens(text):
        if block.type != "inline" or block.map is None:
            continue
        line = block.map[0] + 1
        for child in block.children or []:
            if child.type in _BREAKS:
                line += 1
            yield line, child


def references(text: str) -> list[tuple[int, str]]:
    """Every ``[[name]]`` in prose, as (line, name).

    Adjacent ``text`` tokens on one line are joined first, so a reference the
    parser splits (around an escape, say) is still read whole.
    """
    found, line, run = [], 0, []

    def flush() -> None:
        found.extend((line, m[1]) for m in _REFERENCE.finditer("".join(run)))
        run.clear()

    for at, child in _inline(text):
        if child.type != "text" or at != line:
            flush()
        line = at
        if child.type == "text":
            run.append(child.content)
    flush()
    return found


def links(text: str) -> list[Link]:
    """Every link and image target in prose, in file order."""
    found = []
    for line, child in _inline(text):
        target = child.attrs.get("href" if child.type == "link_open" else "src")
        if child.type in ("link_open", "image") and isinstance(target, str):
            found.append(Link(line, target))
    return found


def unclosed_fence(text: str) -> int | None:
    """The line a code fence that runs to the end without a closer opens on.

    A fence that its container (a blockquote or list item) ends early hides
    nothing after it, so only a fence running to the end of the file counts.
    """
    lines = text.replace("\r\n", "\n").splitlines()
    for token in _tokens(text):
        if token.type != "fence" or token.map is None:
            continue
        start, end = token.map
        if end < len(lines):
            continue
        marker = re.escape(token.markup[0]) + f"{{{len(token.markup)},}}"
        last = lines[end - 1] if end - 1 > start else ""
        if not re.fullmatch(rf"[ \t>]*{marker}[ \t]*", last):
            return start + 1
    return None


def _slug(heading: Token) -> str:
    text = "".join(
        child.content
        for child in heading.children or []
        if child.type in ("text", "code_inline")
    )
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def _html_ids(tokens: tuple[Token, ...]) -> set[str]:
    html = [token for token in tokens if token.type in _HTML]
    html += [
        child
        for token in tokens
        for child in token.children or []
        if child.type in _HTML
    ]
    return {name for token in html for name in _HTML_ID.findall(token.content)}


def anchors(text: str) -> set[str]:
    """The fragment ids a link may point at in this file."""
    tokens = _tokens(text)
    found, seen = _html_ids(tokens), {}
    for opening, inline in zip(tokens, tokens[1:], strict=False):
        if opening.type != "heading_open":
            continue
        slug = _slug(inline)
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(f"{slug}-{count}" if count else slug)
    return found
