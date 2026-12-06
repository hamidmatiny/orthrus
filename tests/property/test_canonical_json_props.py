"""Property tests for canonical JSON (BUILD_PROMPT §0.7)."""

from __future__ import annotations

import json
import random
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from orthrus.report.canonical_json import MAX_SAFE_INTEGER, canonicalize

text = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=12)
leaves = st.none() | st.booleans() | st.integers(-MAX_SAFE_INTEGER, MAX_SAFE_INTEGER) | text
values = st.recursive(
    leaves,
    lambda children: st.lists(children, max_size=4) | st.dictionaries(text, children, max_size=4),
    max_leaves=20,
)


def _shuffled(value: Any, rng: random.Random) -> Any:
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {k: _shuffled(v, rng) for k, v in items}
    if isinstance(value, list):
        return [_shuffled(v, rng) for v in value]
    return value


@settings(max_examples=200, deadline=None)
@given(values)
def test_output_parses_back_to_the_same_value(value: Any) -> None:
    assert json.loads(canonicalize(value).decode("utf-8")) == value


@settings(max_examples=200, deadline=None)
@given(values)
def test_canonicalisation_is_idempotent(value: Any) -> None:
    once = canonicalize(value)
    assert canonicalize(json.loads(once.decode("utf-8"))) == once


@settings(max_examples=200, deadline=None)
@given(values, st.integers(0, 2**32))
def test_key_insertion_order_does_not_matter(value: Any, seed: int) -> None:
    assert canonicalize(_shuffled(value, random.Random(seed))) == canonicalize(value)
