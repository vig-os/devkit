"""Read a PR body for ``harness prcheck`` (ADR-harness §5).

The body is parsed as CommonMark by :mod:`.markdown`, the same parser refcheck
uses, and declarations are read only from its **prose lines**
(:func:`.markdown.prose_lines`): lines of a paragraph at top level or inside
``-`` or ``*`` bullet list items, outside any blockquote, holding only text.
So nothing in an HTML comment or other raw HTML (``<pre>`` included), a code
span, a fenced or indented code block (a fence nested in a list item too), a
heading, an ordered or ``+`` list, or a blockquote (its lazy continuation lines
included) is ever a declaration. A line that mixes text with code, HTML or
emphasis is not prose either. Line numbers are the source's, ``\\r\\n`` included.

On the prose lines:

- an **``Implements:`` line** starts with the case-sensitive ``Implements:``.
  After the colon it holds only ``[[key]]`` references, separated by commas,
  whitespace or both; any other text, or no key at all, is an error. Every
  line's keys merge into one set, in order. A paragraph line that starts with
  ``Implements:`` as text but also holds markup (code, raw HTML, emphasis or
  a link) is an error too, so a link reference definition ``[key]: url``, which
  turns ``[[key]]`` into a link, fails closed instead of dropping the key;
- a **``Cross-scope:`` line** is ``[[key]] <reason>`` or
  ``<adr.ref_prefix><number> <reason>``. Whether the key or ADR exists, is
  open or live, and spells the number as its file name does is prcheck's
  question, asked against the base. The prefix is never empty: the contract
  schema requires it.

An **approval marker** (``context.approval_marker``, ADR-harness §7) counts
only on a prose line whose rendered text starts with it, case-sensitively
(:func:`carries_marker`); markup may follow it (a link to the approval, say),
but nothing, not even emphasis, may precede it.

Independently, :func:`implements_like` (:attr:`Body.loose`) says whether the
**raw** body holds text that reads like an Implements declaration:
``implements\\W{0,4}:`` in any case, after HTML entity decoding
(``Impl&#101;ments&colon;``), NFKC normalisation, removal of
Unicode format characters (category Cf, such as zero-width spaces and soft
hyphens) and mapping of the Cyrillic and Greek letters that look like the
keyword's. Hidden, quoted, commented and look-alike forms therefore all match.
It revokes the planning-PR exemption; detection is looser than parsing, so it
fails closed. Known limit: a confusable outside that small table (a Latin
small capital, say) is not mapped.

The ``harness prcheck`` rules that consume this parser land in the next slice
of #2121 part 2.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass

from vig_utils.harness.markdown import prose_lines

_IMPLEMENTS = re.compile(r"Implements:(.*)")
_CROSS_SCOPE = re.compile(r"Cross-scope:(.*)")
_KEY = r"\[\[([a-z0-9][a-z0-9-]*)\]\]"
_KEYS = re.compile(rf"[\s,]*(?:{_KEY}[\s,]*)*")
_MARKUP = (
    "holds markup (code, HTML, a link or emphasis), not plain [[key]] "
    "references; a link reference definition such as [key]: url turns "
    "[[key]] into a link"
)
_LOOSE = re.compile(r"implements\W{0,4}:", re.IGNORECASE)
# Cyrillic and Greek letters NFKC leaves alone that look like a letter of
# "implements"; dotted and dotless i fold to i.
_CONFUSABLES = str.maketrans(
    "ІіΙιӀİı"  # I i Ι ι Ӏ İ ı
    "МмΜ"  # М м Μ
    "РрΡρ"  # Р р Ρ ρ
    "ӏ"  # ӏ
    "ЕеΕ"  # Е е Ε
    "Ν"  # Ν
    "ТтΤτ"  # Т т Τ τ
    "Ѕѕ",  # Ѕ ѕ
    "IiIiIIiMmMPpPplEeENTtTtSs",
)


@dataclass(frozen=True)
class Escape:
    """One ``Cross-scope:`` line: a key (``[[key]]``) or an ADR target, and why."""

    line: int
    key: str | None
    adr: str | None
    reason: str

    @property
    def target(self) -> str:
        return f"[[{self.key}]]" if self.key is not None else str(self.adr)


@dataclass(frozen=True)
class Body:
    """What prcheck reads from a body. ``declared``: any Implements line, valid or not."""

    keys: tuple[str, ...]
    declared: bool
    escapes: tuple[Escape, ...]
    errors: tuple[str, ...]
    loose: bool


def carries_marker(text: str, marker: str) -> bool:
    """Whether a prose line of ``text`` starts with ``marker`` as text."""
    return any(line.lead and line.text.startswith(marker) for line in prose_lines(text))


def implements_like(text: str) -> bool:
    """Whether raw text reads like an Implements declaration, in any form or case."""
    folded = unicodedata.normalize("NFKC", html.unescape(text))
    folded = "".join(c for c in folded if unicodedata.category(c) != "Cf")
    return _LOOSE.search(folded.translate(_CONFUSABLES)) is not None


def _escape(number: int, rest: str, adr_prefix: str) -> Escape | str:
    target = rf"\s*(?:{_KEY}|({re.escape(adr_prefix)}\S+))(?:\s+(.*))?"
    match = re.fullmatch(target, rest)
    if match is None:
        return (
            f"body line {number}: Cross-scope needs [[key]] or {adr_prefix}NNNN, "
            "then a reason"
        )
    escape = Escape(number, match[1], match[2], match[3] or "")
    if not escape.reason:
        return f"body line {number}: Cross-scope {escape.target} has no reason"
    return escape


def _keys(number: int, rest: str) -> tuple[list[str], str | None]:
    """The keys of one Implements line, or why the line is malformed."""
    where = f"body line {number}: Implements:"
    if _KEYS.fullmatch(rest) is None:
        return [], f"{where} holds text other than [[key]] references"
    found = re.findall(_KEY, rest)
    return found, None if found else f"{where} names no [[key]]"


def parse_body(text: str, adr_prefix: str) -> Body:
    """Parse the Implements and Cross-scope lines of a raw PR body."""
    keys: dict[str, None] = {}
    escapes, errors, declared = [], [], False
    for line in prose_lines(text):
        number = line.number
        if not line.plain:
            if line.lead and _IMPLEMENTS.match(line.text):
                declared = True
                errors.append(f"body line {number}: Implements: {_MARKUP}")
        elif implements := _IMPLEMENTS.fullmatch(line.text):
            declared = True
            found, error = _keys(number, implements[1])
            keys |= dict.fromkeys(found)
            errors += [error] if error else []
        elif cross := _CROSS_SCOPE.fullmatch(line.text):
            escape = _escape(number, cross[1], adr_prefix)
            (errors if isinstance(escape, str) else escapes).append(escape)
    loose = implements_like(text)
    return Body(tuple(keys), declared, tuple(escapes), tuple(errors), loose)
