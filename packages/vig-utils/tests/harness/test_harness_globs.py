"""Ownership-style globs (ADR-harness §2): ``*`` within a segment, ``**`` across."""

from __future__ import annotations

import pytest
from vig_utils.harness.globs import match, match_any


@pytest.mark.parametrize(
    ("glob", "path", "expected"),
    [
        ("**/*.md", "README.md", True),
        ("**/*.md", "docs/a b/ü.md", True),
        ("docs/*.md", "docs/sub/a.md", False),
        ("docs/*", "docs/a.md", True),
        ("probes/**", "probes/a/b.py", True),
        ("probes/**", "probes", False),
        ("probes/**", "probesx/a", False),
        ("src/**/test_*.py", "src/test_a.py", True),
        ("src/**/test_*.py", "src/x/y/test_a.py", True),
        ("CHANGELOG.md", "docs/CHANGELOG.md", False),
        ("a.md", "aXmd", False),
        ("[ab].md", "a.md", False),
        ("[ab].md", "[ab].md", True),
    ],
)
def test_star_stays_in_its_segment_and_double_star_crosses(glob, path, expected):
    """Kills: ``*`` crossing ``/``, ``**/`` needing a directory, regex leaking."""
    assert match(path, glob) is expected


def test_match_any():
    assert match_any("docs/a.md", ["x/**", "docs/*"])
    assert not match_any("docs/a.md", [])
