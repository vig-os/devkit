"""The error types of the harness: config, events and the fast judge."""

from __future__ import annotations


class HarnessError(Exception):
    """A finding list; ``errors`` holds every message, ``str()`` joins them."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


class ConfigError(HarnessError):
    """Config that cannot be read or is invalid; ``errors`` lists every finding.

    Every message names the file (or ref) it is about, so ``harness check`` can
    print them as they are. Callers fail closed on it.
    """


class EventError(HarnessError):
    """An event line that breaks event schema 1; ``errors`` lists every finding.

    Every message starts with the JSON path of the offending value, in the
    decoded form of :func:`vig_utils.harness.events.decode`.
    """


class JudgeError(HarnessError):
    """A ``harness judge`` call refused for its input; ``errors`` lists every reason.

    An unknown type, or an input that is missing, unknown, repeated, unreadable
    or over its ``max_chars``. The CLI exits 2.
    """
