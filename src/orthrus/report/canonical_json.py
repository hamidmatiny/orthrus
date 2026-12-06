"""RFC 8785 JSON Canonicalization Scheme (JCS), restricted to integer numbers.

ADR-0001 O2: anything ORTHRUS canonicalises must hold only integer-valued numbers within
the IEEE-754 exact-integer range, so ECMAScript number formatting is never needed. An
integral float such as ``56.0`` (which JSON parsers produce) is accepted and written as
``56``. Anything else numeric is rejected rather than approximated.

Object keys are sorted by their UTF-16 code units (RFC 8785 §3.2.3). Strings are written
as ECMAScript ``JSON.stringify`` writes them: only ``"``, ``\\`` and U+0000..U+001F are
escaped; everything else is emitted as UTF-8. Lone surrogates are rejected.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from orthrus.errors import CanonicalJSONError

MAX_SAFE_INTEGER = 2**53 - 1

_SHORT_ESCAPES = {
    0x08: "\\b",
    0x09: "\\t",
    0x0A: "\\n",
    0x0C: "\\f",
    0x0D: "\\r",
    0x22: '\\"',
    0x5C: "\\\\",
}


def _utf16_key(s: str) -> bytes:
    return s.encode("utf-16-be", errors="strict")


def _string(s: str) -> str:
    out: list[str] = ['"']
    for ch in s:
        cp = ord(ch)
        if 0xD800 <= cp <= 0xDFFF:
            raise CanonicalJSONError("lone surrogate in string")
        esc = _SHORT_ESCAPES.get(cp)
        if esc is not None:
            out.append(esc)
        elif cp < 0x20:
            out.append(f"\\u{cp:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _number(n: int | float) -> str:
    if isinstance(n, float):
        if not n.is_integer():
            raise CanonicalJSONError(f"non-integer number {n!r} is not allowed")
        n = int(n)
    if not -MAX_SAFE_INTEGER <= n <= MAX_SAFE_INTEGER:
        raise CanonicalJSONError(f"integer {n} outside the exact IEEE-754 range")
    return str(n)


def _emit(value: Any, parts: list[str]) -> None:
    if value is None:
        parts.append("null")
    elif value is True:
        parts.append("true")
    elif value is False:
        parts.append("false")
    elif isinstance(value, int | float):
        parts.append(_number(value))
    elif isinstance(value, str):
        parts.append(_string(value))
    elif isinstance(value, Mapping):
        for key in value:
            if not isinstance(key, str):
                raise CanonicalJSONError(f"object key {key!r} is not a string")
        keys = sorted(value, key=_utf16_key)
        parts.append("{")
        for i, key in enumerate(keys):
            if i:
                parts.append(",")
            parts.append(_string(key))
            parts.append(":")
            _emit(value[key], parts)
        parts.append("}")
    elif isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        parts.append("[")
        for i, item in enumerate(value):
            if i:
                parts.append(",")
            _emit(item, parts)
        parts.append("]")
    else:
        raise CanonicalJSONError(f"type {type(value).__name__} cannot be canonicalised")


def canonicalize(value: Any) -> bytes:
    """Return the JCS encoding of ``value`` as UTF-8 bytes."""
    parts: list[str] = []
    try:
        _emit(value, parts)
        return "".join(parts).encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise CanonicalJSONError("string is not valid Unicode") from exc
