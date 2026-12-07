"""Byte-preserving JSON pointer read/write (RFC 6901).

``read_json_pointer`` returns the string scalar at a pointer. The lane's
real workhorse is :func:`write_json_pointer`, which rewrites *only* the
scalar's token span so indentation, key order, trailing newlines and
CRLF line endings survive the edit byte for byte. A failure before the
write leaves the file untouched.

Refs: #1754
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from .calver import parse_calver
from .errors import ConfigError, DataReleaseError

if TYPE_CHECKING:
    from pathlib import Path


def _unescape_pointer_segment(segment: str) -> str:
    """RFC 6901: ``~1`` -> ``/``, ``~0`` -> ``~``, in that order."""
    return segment.replace("~1", "/").replace("~0", "~")


def _parse_pointer(pointer: str) -> list[str]:
    """RFC 6901: '' is the root; '/a/b' -> ['a', 'b']; escapes decoded."""
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise ConfigError(
            f"Invalid JSON pointer {pointer!r}: must start with '/' (RFC 6901)"
        )
    return [_unescape_pointer_segment(s) for s in pointer[1:].split("/")]


def _descend_container(
    cursor: object, segment: str, path: Path, pointer: str
) -> object:
    """Advance one pointer segment into ``cursor`` (list or dict)."""
    if isinstance(cursor, list):
        try:
            index = int(segment)
        except ValueError as error:
            raise DataReleaseError(
                f"{path}#{pointer}: segment {segment!r} is not a valid array index"
            ) from error
        if not 0 <= index < len(cursor):
            raise DataReleaseError(f"{path}#{pointer}: index {index} out of range")
        return cursor[index]
    if isinstance(cursor, dict):
        if segment not in cursor:
            raise DataReleaseError(f"{path}#{pointer}: key {segment!r} not found")
        return cursor[segment]
    raise DataReleaseError(f"{path}#{pointer}: cannot descend into non-container")


def read_json_pointer(path: Path, pointer: str) -> str:
    """Read the scalar string at ``pointer`` in the JSON file at ``path``."""
    if not path.exists():
        raise ConfigError(f"Source file does not exist: {path}")
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise DataReleaseError(
            f"{path}: not valid JSON ({error.msg} at line {error.lineno})"
        ) from error
    cursor: object = obj
    for segment in _parse_pointer(pointer):
        cursor = _descend_container(cursor, segment, path, pointer)
    if not isinstance(cursor, str):
        raise DataReleaseError(
            f"{path}#{pointer}: value is {type(cursor).__name__}, not a string"
        )
    return cursor


def _skip_ws(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t\n\r":
        i += 1
    return i


def _find_object_value_start(text: str, start: int, segment: str, pointer: str) -> int:
    """Given ``text[start] == '{'``, return the start offset of segment's value."""
    decoder = json.JSONDecoder()
    i = _skip_ws(text, start + 1)
    while i < len(text) and text[i] != "}":
        if text[i] != '"':
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: expected string key at position "
                f"{i}, saw {text[i]!r}"
            )
        key, i = json.decoder.scanstring(text, i + 1)
        i = _skip_ws(text, i)
        if i >= len(text) or text[i] != ":":
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: expected ':' at position {i}"
            )
        i = _skip_ws(text, i + 1)
        if key == segment:
            return i
        _, i = decoder.raw_decode(text, i)
        i = _skip_ws(text, i)
        if i < len(text) and text[i] == ",":
            i = _skip_ws(text, i + 1)
    raise DataReleaseError(
        f"JSON pointer {pointer!r}: key {segment!r} not found in object"
    )


def _find_array_value_start(
    text: str,
    start: int,
    segment: str,
    pointer: str,
    decoder: json.JSONDecoder,
) -> int:
    """Given ``text[start] == '['``, return the start offset of index segment."""
    try:
        target = int(segment)
    except ValueError as error:
        raise DataReleaseError(
            f"JSON pointer {pointer!r}: segment {segment!r} is not an array index"
        ) from error
    i = _skip_ws(text, start + 1)
    for _ in range(target):
        if i >= len(text) or text[i] == "]":
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: array index {target} out of range"
            )
        _, i = decoder.raw_decode(text, i)
        i = _skip_ws(text, i)
        if i < len(text) and text[i] == ",":
            i = _skip_ws(text, i + 1)
    if i >= len(text) or text[i] == "]":
        raise DataReleaseError(
            f"JSON pointer {pointer!r}: array index {target} out of range"
        )
    return i


def _locate_scalar(text: str, pointer: str) -> tuple[int, int]:
    """Return the ``(start, end)`` byte offsets of the scalar at ``pointer``.

    We parse one JSON token at a time (whitespace, strings, brackets) and
    descend through the pointer, using ``json.JSONDecoder.raw_decode`` to
    skip over values whose shape we do not need to inspect. The returned
    span is the whole scalar token (quotes included for strings); the
    rewrite replaces exactly those bytes.
    """
    decoder = json.JSONDecoder()
    segments = _parse_pointer(pointer)
    i = _skip_ws(text, 0)
    for segment in segments:
        if i >= len(text):
            raise DataReleaseError(f"JSON pointer {pointer!r}: ran off end of document")
        if text[i] == "{":
            i = _find_object_value_start(text, i, segment, pointer)
        elif text[i] == "[":
            i = _find_array_value_start(text, i, segment, pointer, decoder)
        else:
            raise DataReleaseError(
                f"JSON pointer {pointer!r}: expected container at position "
                f"{i}, saw {text[i]!r}"
            )
        i = _skip_ws(text, i)
    value_start = i
    try:
        _, value_end = decoder.raw_decode(text, i)
    except json.JSONDecodeError as error:
        raise DataReleaseError(
            f"JSON pointer {pointer!r}: could not parse value at position "
            f"{i} ({error.msg})"
        ) from error
    return value_start, value_end


def write_json_pointer(path: Path, pointer: str, new_value: str) -> None:
    """Rewrite only the scalar at ``pointer`` in ``path``.

    The new value is validated as CalVer first (so we never leave the file
    in an inconsistent state), then the token span is located in the raw
    text and those bytes are replaced. Everything else -- indentation,
    key order, trailing newline, CRLF line endings, extra whitespace -- is
    preserved byte for byte. A failure before the write leaves the file
    untouched.
    """
    try:
        parse_calver(new_value)  # may raise DataReleaseError; file untouched
    except DataReleaseError as error:
        raise ConfigError(str(error)) from error
    if not path.exists():
        raise ConfigError(f"Source file does not exist: {path}")
    # Read / write the raw bytes so that CRLF, trailing newlines and other
    # whitespace survive the rewrite byte-for-byte. ``Path.read_text``
    # with the default ``newline=None`` translates ``\r\n`` to ``\n``.
    raw_bytes = path.read_bytes()
    raw = raw_bytes.decode("utf-8")
    start, end = _locate_scalar(raw, pointer)
    # Must be a string scalar (quoted).
    if not (raw[start] == '"' and raw[end - 1] == '"'):
        raise DataReleaseError(
            f"{path}#{pointer}: refusing to rewrite non-string scalar "
            f"({raw[start:end]!r})"
        )
    new_text = raw[:start] + json.dumps(new_value) + raw[end:]
    path.write_bytes(new_text.encode("utf-8"))
