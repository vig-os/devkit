"""The one error type of the harness config layer."""

from __future__ import annotations


class ConfigError(Exception):
    """Config that cannot be read or is invalid; ``errors`` lists every finding.

    Every message names the file (or ref) it is about, so ``harness check`` can
    print them as they are. Callers fail closed on it.
    """

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors
