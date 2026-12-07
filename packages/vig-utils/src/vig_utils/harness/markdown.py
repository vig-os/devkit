"""The Markdown that refcheck reads: references, links and anchors.

Only rendered prose counts. Fenced code blocks (backtick or tilde fences),
inline code spans and HTML comments are masked before anything is extracted,
so an example such as ```[[key]]``` or a commented-out link is not a reference.
Masking keeps every newline, so line numbers stay those of the file. CRLF line
endings are read as LF.

As in CommonMark, a code span never crosses a blank line, so a stray backtick
masks nothing beyond its own paragraph. A fence that is never closed runs to the
end of the file, as CommonMark says; :func:`unclosed_fence` reports where it
opened, so refcheck fails on it rather than silently skipping the rest.

Known limits, each a deliberate simplification of CommonMark:

- an indented (four-space) code block is read as prose;
- a link target is taken from ``](target)`` and from a reference definition
  (``[label]: target``, footnotes excluded); autolinks and HTML ``href``s are
  not links here;
- anchors are GitHub's heading slugs (ATX and setext headings; a repeated slug
  gets ``-1``, ``-2``, …) plus the ``id`` and ``name`` of HTML elements.
  Emphasis markers in a heading are dropped as punctuation, so ``_x_`` keeps
  its underscores.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_BLANK_LINE = re.compile(r"(\n[ \t]*\n)")
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)
_REFERENCE = re.compile(r"\[\[([^\[\]\n]+)\]\]")
_TARGET = r"(<[^<>\n]*>|[^\s()<>]*(?:\([^\s()]*\)[^\s()<>]*)*)"
_INLINE = re.compile(
    rf"\]\(\s*{_TARGET}(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?\s*\)"
)
_DEFINITION = re.compile(r"^ {0,3}\[(?!\^)[^\[\]\n]+\]:[ \t]*(<[^<>\n]*>|\S+)", re.M)
_ATX = re.compile(r" {0,3}#{1,6}(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*")
_SETEXT = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
_HTML_ID = re.compile(r"<[a-zA-Z][^>]*?\s(?:id|name)\s*=\s*[\"']([^\"']+)[\"']")
_LINK_TEXT = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")


@dataclass(frozen=True)
class Link:
    """A link target as written, with the 1-based line it starts on."""

    line: int
    target: str


def _blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match[0])


def _mask_fences(text: str) -> tuple[str, int | None]:
    """The text with fenced code masked, and the 1-based line of an unclosed fence."""
    lines, fence, opened_on = text.replace("\r\n", "\n").split("\n"), None, None
    for n, line in enumerate(lines):
        opened = _FENCE.match(line)
        if fence is None and opened:
            fence, opened_on = opened[1], n + 1
        elif fence is not None:
            closing = re.fullmatch(rf" {{0,3}}({re.escape(fence[0])}+)[ \t]*", line)
            if closing and len(closing[1]) >= len(fence):
                fence = None
        else:
            continue
        lines[n] = ""
    return "\n".join(lines), opened_on if fence is not None else None


def unclosed_fence(text: str) -> int | None:
    """The line a never-closed code fence opens on, or None."""
    return _mask_fences(text)[1]


def _blocks(text: str) -> str:
    """The text with fenced code and HTML comments masked."""
    return _COMMENT.sub(_blank, _mask_fences(text)[0])


def prose(text: str) -> str:
    """The text with fenced code, HTML comments and inline code masked.

    Code spans are matched within one paragraph: a blank line ends them.
    """
    parts = _BLANK_LINE.split(_blocks(text))
    return "".join(
        part if n % 2 else _CODE_SPAN.sub(_blank, part) for n, part in enumerate(parts)
    )


def _line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def references(text: str) -> list[tuple[int, str]]:
    """Every ``[[name]]`` in prose, as (line, name)."""
    masked = prose(text)
    return [(_line(masked, m.start()), m[1]) for m in _REFERENCE.finditer(masked)]


def links(text: str) -> list[Link]:
    """Every inline and reference-definition link target in prose, in file order."""
    masked = prose(text)
    found = [
        (m.start(1), m[1])
        for pattern in (_INLINE, _DEFINITION)
        for m in pattern.finditer(masked)
    ]
    return [Link(_line(masked, start), target) for start, target in sorted(found)]


def _slug(heading: str) -> str:
    text = _LINK_TEXT.sub(r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def _headings(lines: list[str]) -> list[str]:
    headings, previous = [], ""
    for line in lines:
        atx = _ATX.fullmatch(line)
        if atx:
            headings.append(atx[1] or "")
        elif (
            _SETEXT.fullmatch(line)
            and previous.strip()
            and not _ATX.fullmatch(previous)
        ):
            headings.append(previous.strip())
        previous = line
    return headings


def anchors(text: str) -> set[str]:
    """The fragment ids a link may point at in this file."""
    masked = _blocks(text)
    found, seen = set(_HTML_ID.findall(masked)), {}
    for heading in _headings(masked.split("\n")):
        slug = _slug(heading)
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(f"{slug}-{count}" if count else slug)
    return found
