"""Runtime label kinds K6 and K7 in the label format (ADR-0032)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from bench.labels import _schema_validator, check_semantics


def _positive() -> dict[str, Any]:
    return {
        "id": "L0001",
        "file": "squid/access.log",
        "line_start": 4,
        "line_end": 4,
        "anchor_line": 4,
        "anchor": "1796115601.120    812 10.0.1.15",
        "polarity": "positive",
        "kind": "runtime_observed",
        "attributes": {
            "source": "10.0.1.15",
            "endpoint_class": "llm",
            "endpoints": ["api.anthropic.com", "api.openai.com"],
        },
        "rule": "D1.K6",
    }


def _doc(*labels: dict[str, Any]) -> dict[str, Any]:
    return {"corpus": "runtime/dev", "labels": list(labels)}


def _problems(label: dict[str, Any]) -> list[str]:
    return check_semantics(_doc(label), "runtime/dev")


def test_a_runtime_positive_is_valid() -> None:
    assert list(_schema_validator().iter_errors(_doc(_positive()))) == []
    assert _problems(_positive()) == []


@pytest.mark.parametrize("missing", ["source", "endpoint_class", "endpoints"])
def test_a_runtime_positive_needs_every_runtime_attribute(missing: str) -> None:
    label = _positive()
    del label["attributes"][missing]
    assert any(f"runtime_observed needs attributes ['{missing}']" in p for p in _problems(label))


def test_runtime_attributes_belong_to_runtime_labels_only() -> None:
    label = _positive()
    label |= {"kind": "framework_agent", "rule": "D1.K1"}
    assert any("only for runtime_observed" in p for p in _problems(label))


def test_endpoints_must_be_sorted() -> None:
    label = _positive()
    label["attributes"]["endpoints"] = ["api.openai.com", "api.anthropic.com"]
    assert any("attributes.endpoints must be sorted" in p for p in _problems(label))


def test_a_runtime_positive_cites_k6() -> None:
    label = _positive() | {"rule": "D1.K1"}
    assert any("must cite D1.K6" in p for p in _problems(label))
    card = _positive() | {"kind": "wellknown_card", "rule": "D1.K6"}
    del card["attributes"]
    assert any("must cite D1.K7" in p for p in check_semantics(_doc(card), "runtime/dev"))


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("attributes", "endpoints"), ["API.OpenAI.com"]),  # not normalised
        (("attributes", "endpoints"), ["api.openai.com:443"]),  # port
        (("attributes", "endpoints"), ["api.openai.com."]),  # trailing dot
        (("attributes", "endpoints"), []),
        (("attributes", "endpoint_class"), "a2a"),
        (("attributes", "source"), "10.0.1.15:5123 "),
        (("rule",), "D1.K8"),
        (("kind",), "runtime"),
    ],
)
def test_schema_rejects_malformed_runtime_labels(path: tuple[str, ...], value: Any) -> None:
    label = copy.deepcopy(_positive())
    target = label
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert list(_schema_validator().iter_errors(_doc(label)))
