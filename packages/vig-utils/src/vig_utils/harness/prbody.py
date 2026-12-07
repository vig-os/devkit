"""Read a PR body for ``harness prcheck`` (ADR-harness §5).

The body is **cleaned** before parsing (:func:`clean`), line by line, so every
line keeps its number:

- an HTML comment ``<!-- … -->`` is dropped. On the line where a comment that
  spans lines ends, the rest of the line is dropped too, and a comment that is
  never closed hides the rest of the body;
- a fenced code block (CommonMark: three or more backticks or tildes, indented
  at most three spaces, closed by a fence of the same character at least as
  long) is dropped, fences included; an unclosed fence hides the rest;
- a quoted line (``>`` after at most three spaces) is dropped.

Then, on the cleaned lines:

- an **``Implements:`` line** is optionally indented, optionally bulleted with
  ``-`` or ``*``, and starts with the case-sensitive ``Implements:``. After the
  colon it holds only ``[[key]]`` references, separated by commas, whitespace
  or both; any other text, or no key at all, is an error. Every line's keys
  merge into one set;
- a **``Cross-scope:`` line** (same prefix rules) is ``[[key]] <reason>`` or
  ``<adr.ref_prefix><number> <reason>``. Whether the key or ADR is valid is
  prcheck's question, asked against the base.

Independently, :attr:`Body.loose` says whether the **raw** body holds text that
reads like an Implements declaration (``implements\\W{0,4}:``, any case),
hidden, quoted and commented forms included. It revokes the planning-PR
exemption; detection is looser than parsing, so it fails closed.

The ``harness prcheck`` rules that consume this parser land in the next slice
of #2121 part 2.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_QUOTE = re.compile(r" {0,3}>")
_PREFIX = r"\s*(?:[-*]\s+)?"
_IMPLEMENTS = re.compile(_PREFIX + r"Implements:(.*)")
_CROSS_SCOPE = re.compile(_PREFIX + r"Cross-scope:(.*)")
_KEY = r"\[\[([a-z0-9][a-z0-9-]*)\]\]"
_KEYS = re.compile(rf"[\s,]*(?:{_KEY}[\s,]*)*")
_LOOSE = re.compile(r"implements\W{0,4}:", re.IGNORECASE)
_OPEN, _CLOSE = "<!--", "-->"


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


def _uncomment(line: str, in_comment: bool) -> tuple[str, bool]:
    """Drop the comments of one line; return the kept text and the open state."""
    if in_comment:
        if _CLOSE not in line:
            return "", True
        return "", False  # the rest of a line ending a multi-line comment is dropped
    kept = ""
    while _OPEN in line:
        before, after = line.split(_OPEN, 1)
        kept += before
        if _CLOSE not in after:
            return kept, True
        line = after.split(_CLOSE, 1)[1]
    return kept + line, False


def clean(text: str) -> str:
    """Blank comments, fenced code and quoted lines; keep every line's number."""
    lines, fence, in_comment = [], None, False
    for line in text.split("\n"):
        opener = _FENCE.match(line)
        if fence is not None:
            closer = re.fullmatch(
                rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}\s*", line
            )
            fence = None if closer else fence
            lines.append("")
        elif in_comment or opener is None:
            kept, in_comment = _uncomment(line, in_comment)
            lines.append("" if _QUOTE.match(kept) else kept)
        else:
            fence = opener[1]
            lines.append("")
    return "\n".join(lines)


def _escape(number: int, rest: str, adr_prefix: str) -> Escape | str:
    match = re.fullmatch(
        rf"\s*(?:{_KEY}|({re.escape(adr_prefix)}\S+))(?:\s+(.*?))?\s*", rest
    )
    if match is None:
        return (
            f"body line {number}: Cross-scope needs [[key]] or {adr_prefix}NNNN, "
            "then a reason"
        )
    escape = Escape(number, match[1], match[2], match[3] or "")
    if not escape.reason:
        return f"body line {number}: Cross-scope {escape.target} has no reason"
    return escape


def implements_like(text: str) -> bool:
    """Whether raw text reads like an Implements declaration, in any form or case."""
    return _LOOSE.search(text) is not None


def parse_body(text: str, adr_prefix: str) -> Body:
    """Parse the Implements and Cross-scope lines of a raw PR body."""
    keys: dict[str, None] = {}
    escapes, errors, declared = [], [], False
    for number, line in enumerate(clean(text).split("\n"), 1):
        if implements := _IMPLEMENTS.fullmatch(line):
            declared = True
            rest = implements[1]
            if _KEYS.fullmatch(rest) is None:
                errors.append(
                    f"body line {number}: Implements: holds text other than "
                    "[[key]] references"
                )
            elif not (found := re.findall(_KEY, rest)):
                errors.append(f"body line {number}: Implements: names no [[key]]")
            else:
                keys |= dict.fromkeys(found)
        elif cross := _CROSS_SCOPE.fullmatch(line):
            escape = _escape(number, cross[1], adr_prefix)
            (errors if isinstance(escape, str) else escapes).append(escape)
    loose = implements_like(text)
    return Body(tuple(keys), declared, tuple(escapes), tuple(errors), loose)
