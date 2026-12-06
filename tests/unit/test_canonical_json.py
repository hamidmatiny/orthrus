"""JCS (RFC 8785) restricted to integers (ADR-0001). Vectors: tests/vectors/jcs/SOURCE.md."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orthrus.errors import CanonicalJSONError
from orthrus.report import canonical_json as cj
from orthrus.report.canonical_json import MAX_SAFE_INTEGER, canonicalize

VECTORS = Path(__file__).resolve().parents[1] / "vectors" / "jcs"
ACCEPTED = ["arrays", "french", "structures", "unicode", "weird"]
REJECTED = ["values"]  # holds non-integer numbers and 1e30


@pytest.mark.parametrize("name", ACCEPTED)
def test_reference_vector_reproduced_byte_for_byte(name: str) -> None:
    value = json.loads((VECTORS / "input" / f"{name}.json").read_text(encoding="utf-8"))
    expected = (VECTORS / "output" / f"{name}.json").read_bytes()
    assert canonicalize(value) == expected


@pytest.mark.parametrize("name", REJECTED)
def test_reference_vector_with_non_integers_is_rejected(name: str) -> None:
    value = json.loads((VECTORS / "input" / f"{name}.json").read_text(encoding="utf-8"))
    with pytest.raises(CanonicalJSONError):
        canonicalize(value)


def test_every_vector_file_is_classified() -> None:
    names = sorted(p.stem for p in (VECTORS / "input").glob("*.json"))
    assert names == sorted(ACCEPTED + REJECTED)


def test_keys_sort_by_utf16_code_units_not_code_points() -> None:
    # U+1F600 is D83D DE00 in UTF-16, which sorts before U+FB33; by code point it sorts after.
    assert canonicalize({"דּ": 1, "\U0001f600": 2}) == '{"\U0001f600":2,"דּ":1}'.encode()


def test_string_escapes_match_ecmascript() -> None:
    assert canonicalize('\u000f\n\t"\\/\u2028') == b'"\\u000f\\n\\t\\"\\\\/\xe2\x80\xa8"'


def test_literals_and_bool_is_not_integer() -> None:
    assert canonicalize([True, False, None, 1, 0]) == b"[true,false,null,1,0]"


def test_integral_float_written_as_integer() -> None:
    assert canonicalize(56.0) == b"56"


@pytest.mark.parametrize("bad", [1.5, float("nan"), float("inf"), 1e30])
def test_non_integer_or_unsafe_float_rejected(bad: float) -> None:
    with pytest.raises(CanonicalJSONError):
        canonicalize(bad)


def test_integer_range_boundary() -> None:
    assert canonicalize(MAX_SAFE_INTEGER) == str(MAX_SAFE_INTEGER).encode()
    assert canonicalize(-MAX_SAFE_INTEGER) == str(-MAX_SAFE_INTEGER).encode()
    with pytest.raises(CanonicalJSONError):
        canonicalize(MAX_SAFE_INTEGER + 1)


def test_lone_surrogate_rejected() -> None:
    with pytest.raises(CanonicalJSONError):
        canonicalize("\ud800")
    with pytest.raises(CanonicalJSONError):
        canonicalize({"\udfff": 1})


def test_string_guard_alone_rejects_lone_surrogate() -> None:
    """Guard 1 of 2 (M20): the explicit code-point check in _string."""
    with pytest.raises(CanonicalJSONError, match="lone surrogate"):
        cj._string("\ud800")


def test_encode_guard_alone_rejects_lone_surrogate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guard 2 of 2 (M21): strict UTF-8 encoding, with guard 1 removed."""
    monkeypatch.setattr(cj, "_string", lambda s: '"' + s + '"')
    with pytest.raises(CanonicalJSONError, match="not valid Unicode"):
        cj.canonicalize("\ud800")


def test_non_string_key_and_unknown_type_rejected() -> None:
    with pytest.raises(CanonicalJSONError):
        canonicalize({1: "x"})
    with pytest.raises(CanonicalJSONError):
        canonicalize({"a": {1, 2}})
    with pytest.raises(CanonicalJSONError):
        canonicalize(b"bytes")
