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


def _parse_array_index(segment: str, where: str) -> int:
    """RFC 6901 array index: ``0`` or ``[1-9][0-9]*``. ``-`` and ``01`` are refused."""
    # RFC 6901 §4: array indices are non-negative integers represented
    # without leading zeros; ``-`` (append) is only meaningful in JSON
    # Patch, never for a read/write pointer. The data lane never appends
    # nor renumbers, so neither spelling is accepted.
    if segment == "-":
        raise DataReleaseError(
            f"{where}: RFC 6901 '-' (append) is not a valid array index here"
        )
    if segment != "0" and (
        not segment or not segment[0].isdigit() or segment[0] == "0"
    ):
        raise DataReleaseError(
            f"{where}: array index {segment!r} has a leading zero (RFC 6901)"
        )
    try:
        return int(segment)
    except ValueError as error:
        raise DataReleaseError(
            f"{where}: segment {segment!r} is not a valid array index"
        ) from error


def _descend_container(
    cursor: object, segment: str, path: Path, pointer: str
) -> object:
    """Advance one pointer segment into ``cursor`` (list or dict)."""
    if isinstance(cursor, list):
        index = _parse_array_index(segment, f"{path}#{pointer}")
        if not 0 <= index < len(cursor):
            raise DataReleaseError(f"{path}#{pointer}: index {index} out of range")
        return cursor[index]
    if isinstance(cursor, dict):
        if segment not in cursor:
            raise DataReleaseError(f"{path}#{pointer}: key {segment!r} not found")
        return cursor[segment]
    raise DataReleaseError(f"{path}#{pointer}: cannot descend into non-container")


def _no_duplicate_keys(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    """``object_pairs_hook`` that refuses duplicate keys at any level."""
    out: dict[str, object] = {}
    for key, value in pairs:
        if key in out:
            raise DataReleaseError(f"duplicate JSON key {key!r} is not allowed")
        out[key] = value
    return out


def _decode_source_text(path: Path) -> str:
    """Read ``path`` as UTF-8 or raise a :class:`DataReleaseError`."""
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise DataReleaseError(
            f"{path}: not valid UTF-8 ({error.reason} at byte {error.start})"
        ) from error


def _parse_source_json(path: Path, raw: str) -> object:
    """Parse ``raw`` as JSON, rejecting duplicate keys and trailing garbage."""
    decoder = json.JSONDecoder(object_pairs_hook=_no_duplicate_keys)
    try:
        obj, end = decoder.raw_decode(raw)
    except json.JSONDecodeError as error:
        raise DataReleaseError(
            f"{path}: not valid JSON ({error.msg} at line {error.lineno})"
        ) from error
    except DataReleaseError as error:
        raise DataReleaseError(f"{path}: {error}") from error
    # Trailing non-whitespace is a sign the file was hand-edited and we
    # would silently accept truncated content otherwise.
    trailing = raw[end:].strip()
    if trailing:
        raise DataReleaseError(
            f"{path}: trailing non-whitespace content after JSON root ({trailing[:32]!r})"
        )
    return obj


def read_json_pointer(path: Path, pointer: str) -> str:
    """Read the scalar string at ``pointer`` in the JSON file at ``path``."""
    if not path.exists():
        raise ConfigError(f"Source file does not exist: {path}")
    obj = _parse_source_json(path, _decode_source_text(path))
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
    target = _parse_array_index(segment, f"JSON pointer {pointer!r}")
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
    raw = _decode_source_text(path)
    # Run the parse validator (duplicate keys, trailing garbage) before
    # touching the file so the on-disk bytes stay unchanged on any refusal.
    _parse_source_json(path, raw)
    start, end = _locate_scalar(raw, pointer)
    # Must be a string scalar (quoted).
    if not (raw[start] == '"' and raw[end - 1] == '"'):
        raise DataReleaseError(
            f"{path}#{pointer}: refusing to rewrite non-string scalar "
            f"({raw[start:end]!r})"
        )
    new_text = raw[:start] + json.dumps(new_value) + raw[end:]
    path.write_bytes(new_text.encode("utf-8"))
