"""The harness glob dialect (ADR-harness §2).

``*`` matches within one path segment and ``**`` across segments: ``**/`` is zero
or more whole directories, and a trailing ``/**`` is everything beneath the
directory, but not the directory itself. Every other character is literal, so
``?`` and ``[ab]`` match only themselves. A glob matches the whole
repository-relative POSIX path.
"""

from __future__ import annotations

import re
from functools import cache

_TOKENS = re.compile(r"\*\*/|/\*\*$|\*\*|\*")
_REGEX = {"**/": "(?:.*/)?", "/**": "/.+", "**": ".*", "*": "[^/]*"}


@cache
def _compile(glob: str) -> re.Pattern[str]:
    parts, end = [], 0
    for token in _TOKENS.finditer(glob):
        parts += [re.escape(glob[end : token.start()]), _REGEX[token[0]]]
        end = token.end()
    parts.append(re.escape(glob[end:]))
    return re.compile("".join(parts), re.DOTALL)


def match(path: str, glob: str) -> bool:
    """Whether ``glob`` matches the whole of ``path``."""
    return _compile(glob).fullmatch(path) is not None


def match_any(path: str, globs: list[str] | tuple[str, ...]) -> bool:
    """Whether any of ``globs`` matches ``path``."""
    return any(match(path, glob) for glob in globs)
