"""The Markdown that refcheck and prcheck read: references, links, anchors and prose lines.

Files are parsed by markdown-it-py in CommonMark mode, so block structure,
code spans, escapes and raw HTML follow the spec rather than a lookalike regex.
Only rendered prose counts:

- ``[[name]]`` references are read from the ``text`` of inline content;
- link targets are the ``href`` of links and the ``src`` of images, which
  includes reference-style links (``[text][label]``) with a definition;
  :func:`resolve` turns one into a repository path;
- Claude Code ``@path`` imports are read from the ``text`` of inline content
  (:func:`imports`);
- nothing is read from inline code, indented or fenced code blocks, or raw HTML
  (blocks, inline tags and comments).

Line numbers are the 1-based line each reference or link is on. A line ends
where the parser ends one: at ``\\r\\n``, ``\\r`` or ``\\n`` only, never at a form
feed, vertical tab or Unicode line separator.

A fence that is never closed runs to the end of the file, as CommonMark says.
Whether a fence was closed is the parser's own CommonMark decision: a closer
uses the opener's character, is at least as long, is indented at most 3 spaces
and has only spaces or tabs after it.
:func:`unterminated_block` reports where it opened, so refcheck fails on it
rather than silently skipping the rest of the file. The same holds for an HTML
block of CommonMark types 1–5 (``<pre``, ``<script``, ``<style``,
``<textarea``, ``<!--``, ``<?``, ``<!X`` declarations and ``<![CDATA[``) whose
end condition never comes.

:func:`prose_lines` gives the source lines of the paragraphs at top level or
inside bullet list items, outside any blockquote, each marked plain when it
holds only text. prcheck reads PR body declarations from them.

A code span or inline HTML tag may span lines; the lines it covers are counted,
so later references and links keep their own line.

Known limits:

- a reference or link inside raw HTML is not checked, and neither is an
  ``href`` written as HTML;
- a reference definition that no link uses renders nothing, so its target is
  not checked; a broken reference-style link is reported at its use;
- an escaped bracket still renders a bracket, so ``\\[[name]]`` is read as a
  reference;
- ``[[label]]`` is a link, not a reference, when a definition ``[label]: url``
  exists, so it is checked by R2 rather than R1;
- the alt text of an image is not scanned for references;
- anchors are GitHub's heading slugs (from the heading's rendered text and code;
  a repeated slug gets ``-1``, ``-2``, …) plus the ``id`` and ``name`` of
  elements in raw HTML.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module
from typing import TYPE_CHECKING
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.rules_inline import backtick

if TYPE_CHECKING:
    from collections.abc import Iterator

    from markdown_it.rules_inline import StateInline
    from markdown_it.token import Token

_PARSER = MarkdownIt("commonmark")
# The (opener, end condition) pairs of CommonMark HTML block types 1-5, taken
# from the parser itself so this check can never disagree with how it parses.
# The package re-exports the rule function under the module's name, hence
# import_module. Types 6 and 7 end at a blank line and cannot run on unseen.
_HTML_BLOCK_ENDS = tuple(
    (opener, ending)
    for opener, ending, _ in import_module(
        "markdown_it.rules_block.html_block"
    ).HTML_SEQUENCES[:5]
)
# The line breaks markdown-it splits on (its NEWLINES_RE). str.splitlines() also
# splits on \v, \f, \x1c-\x1e, \x85, U+2028 and U+2029, which would count more
# lines than the token maps and hide a block that runs to the end.
# The canonical opener reported for each of those types; None: the matched tag.
_HTML_BLOCK_OPENERS = (None, "<!--", "<?", "<!", "<![CDATA[")
_LINE_BREAK = re.compile(r"\r\n?|\n")
_REFERENCE = re.compile(r"\[\[([^\[\]\n]+)\]\]")
_HTML_ID = re.compile(r"<[a-zA-Z][^>]*?\s(?:id|name)\s*=\s*[\"']([^\"']+)[\"']")
_BREAKS = ("softbreak", "hardbreak")
_IMPORT = re.compile(r"(?:^|(?<=\s))@([^\s\0]+)")
_EXTERNAL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//")
_HTML = ("html_block", "html_inline")


@dataclass(frozen=True)
class Link:
    """A link target as written, with the 1-based line it is on."""

    line: int
    target: str


def _backticks(state: StateInline, silent: bool) -> bool:  # noqa: FBT001 - rule API
    """The CommonMark code-span rule, recording the newlines the span covers.

    The rule turns a span's line endings into spaces, so the count is kept in
    ``meta`` for :func:`_inline`'s line tracking.
    """
    start, count = state.pos, len(state.tokens)
    if not backtick(state, silent):
        return False
    if not silent and len(state.tokens) > count:
        state.tokens[-1].meta["newlines"] = state.src.count("\n", start, state.pos)
    return True


_PARSER.inline.ruler.at("backticks", _backticks)


@lru_cache(maxsize=64)
def _tokens(text: str) -> tuple[Token, ...]:
    return tuple(_PARSER.parse(text))


def _covered_newlines(child: Token) -> int:
    if child.type == "code_inline":
        return child.meta.get("newlines", 0)
    return child.content.count("\n") if child.type == "html_inline" else 0


def _paragraphs(text: str) -> Iterator[list[tuple[int, Token]]]:
    """The inline children of each prose block, with the 1-based line each is on."""
    for block in _tokens(text):
        if block.type != "inline" or block.map is None:
            continue
        line, children = block.map[0] + 1, []
        for child in block.children or []:
            if child.type in _BREAKS:
                line += 1
            children.append((line, child))
            line += _covered_newlines(child)
        yield children


def _inline(text: str) -> Iterator[tuple[int, Token]]:
    """Every inline child token of prose, with the 1-based line it is on."""
    for children in _paragraphs(text):
        yield from children


@dataclass(frozen=True)
class CodeSpan:
    """An inline code span: its line, its content, and the inline siblings after it.

    ``after`` holds up to three following tokens of the same block as
    (type, content) pairs, such as ``("text", " (default ")``. A soft or hard
    line break followed by text reads as that text after one space, as the
    break renders.
    """

    line: int
    content: str
    after: tuple[tuple[str, str], ...]


def code_spans(text: str) -> list[CodeSpan]:
    """Every inline code span in prose, in file order (never code blocks)."""
    found = []
    for children in _paragraphs(text):
        for n, (line, child) in enumerate(children):
            if child.type == "code_inline":
                after = _joined([token for _, token in children[n + 1 : n + 5]])
                found.append(CodeSpan(line, child.content, after[:3]))
    return found


def _joined(tokens: list[Token]) -> tuple[tuple[str, str], ...]:
    """(type, content) pairs, with a line break before text read as one space."""
    if len(tokens) > 1 and tokens[0].type in _BREAKS and tokens[1].type == "text":
        first = ("text", " " + tokens[1].content)
        return (first, *((t.type, t.content) for t in tokens[2:]))
    return tuple((t.type, t.content) for t in tokens)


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


def links(text: str, kinds: tuple[str, ...] = ("link_open", "image")) -> list[Link]:
    """Every link and image target in prose, in file order.

    ``kinds`` narrows the tokens read: ``("image",)`` gives the images alone.
    """
    found = []
    for line, child in _inline(text):
        target = child.attrs.get("href" if child.type == "link_open" else "src")
        if child.type in kinds and isinstance(target, str):
            found.append(Link(line, target))
    return found


def imports(text: str) -> list[Link]:
    """Every Claude Code ``@path`` import in prose, in file order.

    An import is ``@`` at the start of a line or after whitespace, followed by
    the path up to the next whitespace. Only text counts: a code span, raw HTML
    or any other inline token in between breaks the run, so ``me@x``,
    ``**b**@x`` and `` `@x` `` import nothing, and neither does a code block.
    """
    found = []
    for children in _paragraphs(text):
        runs: dict[int, list[str]] = {}
        for line, child in children:
            if child.type not in _BREAKS:
                part = child.content if child.type == "text" else "\0"
                runs.setdefault(line, []).append(part)
        for line, parts in runs.items():
            found += [Link(line, m[1]) for m in _IMPORT.finditer("".join(parts))]
    return found


@dataclass(frozen=True)
class ProseLine:
    """One source line of a paragraph (:func:`prose_lines`).

    ``text`` joins the line's text tokens. ``plain``: the line holds nothing
    else. ``lead``: its first token is text, so ``text`` starts where the
    rendered line does even when markup (code, raw HTML, a link) follows.
    """

    number: int
    text: str
    plain: bool
    lead: bool


def _paragraph_lines(inline: Token) -> Iterator[ProseLine]:
    """Every line of a paragraph.

    A token that spans lines (a code span, inline HTML) makes the line it
    opens on and the line it closes on non-plain; lines wholly inside it yield
    nothing, and the closing line leads with text when text follows the token.
    """
    line, parts, plain, lead = inline.map[0] + 1, [], True, None
    for child in [*(inline.children or []), None]:
        if child is None or child.type in _BREAKS:
            yield ProseLine(line, "".join(parts), plain, bool(lead))
            line, parts, plain, lead = line + 1, [], True, None
        elif child.type == "text":
            parts.append(child.content)
            lead = True if lead is None and child.content else lead
        else:
            plain, lead = False, bool(lead)
            covered = _covered_newlines(child)
            if covered:
                yield ProseLine(line, "".join(parts), plain, lead)
                line, parts, lead = line + covered, [], None


def prose_lines(text: str, bullets: str = "-*") -> list[ProseLine]:
    """Every line of the eligible paragraphs, in file order.

    An eligible paragraph sits at top level or inside list items whose every
    enclosing list is a bullet list marked with one of ``bullets``, outside any
    blockquote. Code, raw HTML, comments, headings, blockquotes (lazy
    continuation lines included) and ordered lists never yield a line. A line
    is plain prose when :attr:`ProseLine.plain` holds (escapes and entities
    rendered, leading and trailing whitespace trimmed).
    """
    found, quoted, lists, previous = [], 0, [], None
    for token in _tokens(text):
        kind = token.type
        if kind == "blockquote_open":
            quoted += 1
        elif kind == "blockquote_close":
            quoted -= 1
        elif kind in ("bullet_list_open", "ordered_list_open"):
            lists.append(kind == "bullet_list_open" and token.markup in bullets)
        elif kind in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif (
            kind == "inline"
            and previous == "paragraph_open"
            and not quoted
            and all(lists)
            and token.map is not None
        ):
            found += _paragraph_lines(token)
        previous = kind
    return found


def source_lines(text: str) -> list[str]:
    """The raw lines of ``text``, split where the parser splits them."""
    return _lines(text)


def _lines(text: str) -> list[str]:
    """The lines of ``text`` as the parser counts them, so they index its maps."""
    lines = _LINE_BREAK.split(text)
    if lines[-1] == "":
        lines.pop()
    return lines


def _unclosed_fence(token: Token) -> bool:
    """Whether the parser found no closer for this fence.

    markdown-it applies the CommonMark closer rule (same character as the
    opener, at least as long, at most 3 spaces of indent past the container,
    nothing but spaces or tabs after it) and spans a closed fence over its
    opener, its content lines and its closer. So the fence is unclosed exactly
    when its span is no more than the opener and the content.
    """
    start, end = token.map
    content = token.content
    content_lines = content.count("\n") + (bool(content) and content[-1] != "\n")
    return end - start < content_lines + 2


def _unclosed_html(token: Token) -> str | None:
    """The canonical opener of a type 1-5 HTML block that lacks its end, or None.

    Type 1 names its tag (``<pre``, ``<script``, …); the others are ``<!--``,
    ``<?``, ``<!`` (a declaration) and ``<![CDATA[``.
    """
    content = token.content.lstrip(" ")
    for (opener, ending), canonical in zip(
        _HTML_BLOCK_ENDS, _HTML_BLOCK_OPENERS, strict=True
    ):
        found = opener.search(content)
        if found:
            if ending.search(content):
                return None
            return canonical or f"<{found[1].lower()}"
    return None


def unterminated_block(text: str) -> tuple[int, str] | None:
    """A block that runs to the end of the file without its closer, else None.

    Returns the 1-based line it opens on and what it is: ``code fence`` or
    ``HTML block <opener>``. A block that its container (a blockquote or list
    item) ends early hides nothing after it, so only one running to the end of
    the file counts.
    """
    lines = _lines(text)
    for token in _tokens(text):
        if token.map is None or token.map[1] < len(lines):
            continue
        if token.type == "fence" and _unclosed_fence(token):
            return token.map[0] + 1, "code fence"
        opener = _unclosed_html(token) if token.type == "html_block" else None
        if opener:
            return token.map[0] + 1, f"HTML block {opener}"
    return None


def headings(text: str) -> list[tuple[int, int]]:
    """Every heading (ATX or setext), as (1-based first line, level)."""
    return [
        (token.map[0] + 1, int(token.tag[1:]))
        for token in _tokens(text)
        if token.type == "heading_open" and token.map is not None
    ]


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


@dataclass(frozen=True)
class Target:
    """A resolved link: ``path`` ("" is the root) or ``error``, plus its fragment."""

    path: str | None
    fragment: str
    error: str | None = None


def resolve(origin: str, written: str) -> Target | None:
    """Resolve a link written in ``origin``; None for an external link."""
    if written.startswith("<") and written.endswith(">"):
        written = written[1:-1]
    if _EXTERNAL.match(written):
        return None
    target, _, fragment = written.partition("#")
    target, fragment = unquote(target.split("?", 1)[0]), unquote(fragment)
    if not target:
        return Target(origin, fragment)
    base = "" if target.startswith("/") else posixpath.dirname(origin)
    joined = posixpath.normpath(posixpath.join(base, target.lstrip("/")))
    if joined == ".." or joined.startswith("../"):
        return Target(None, fragment, f"link target {target} leaves the repository")
    return Target("" if joined == "." else joined, fragment)
