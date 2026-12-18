"""The K6 detector (ADR-0032 O2, ADR-0033 O5)."""

from __future__ import annotations

import functools
from decimal import Decimal
from types import SimpleNamespace

import pytest

from orthrus.discover.runtime.endpoints import Matcher, load_matcher
from orthrus.discover.runtime.k6 import K6Rule, detect, load_rule
from orthrus.discover.runtime.parsers import Contact
from orthrus.errors import PolicyError
from orthrus.policy.loader import PolicySet, load_policy
from tests.conftest import REPO


@functools.cache
def policy() -> PolicySet:
    """Loaded on first use, so a broken loader fails tests, not collection."""
    return load_policy(REPO / "policy")


@functools.cache
def matcher() -> Matcher:
    return load_matcher(policy())


@functools.cache
def rule() -> K6Rule:
    return load_rule(policy())


def c(line: int, ts: str | None, host: str, source: str = "10.0.0.1") -> Contact:
    return Contact(line, Decimal(ts) if ts is not None else None, source, host)


def test_the_rule_comes_from_policy() -> None:
    assert K6Rule(min_contacts=2, window_seconds=600) == rule()


def test_two_contacts_exactly_600_seconds_apart_are_positive() -> None:
    (g,) = detect(
        [c(1, "1000", "api.openai.com"), c(2, "1600", "api.openai.com")], matcher(), rule()
    )
    assert g.positive and g.contacts == 2


def test_two_contacts_601_seconds_apart_are_not() -> None:
    (g,) = detect(
        [c(1, "1000", "api.openai.com"), c(2, "1601", "api.openai.com")], matcher(), rule()
    )
    assert not g.positive


def test_fractional_seconds_are_compared_exactly() -> None:
    near = [c(1, "1000.000001", "api.openai.com"), c(2, "1600.000002", "api.openai.com")]
    assert not detect(near, matcher(), rule())[0].positive


def test_any_close_pair_counts_even_out_of_line_order() -> None:
    contacts = [
        c(1, "5000", "api.openai.com"),
        c(2, "1000", "api.openai.com"),
        c(3, "4500", "api.openai.com"),
    ]
    (g,) = detect(contacts, matcher(), rule())
    assert g.positive and g.first_line == 1


def test_far_apart_contacts_in_reverse_line_order_are_not_positive() -> None:
    (g,) = detect(
        [c(1, "1601", "api.openai.com"), c(2, "1000", "api.openai.com")], matcher(), rule()
    )
    assert not g.positive


def test_one_untimed_contact_is_below_threshold() -> None:
    (g,) = detect([c(1, None, "api.anthropic.com.")], matcher(), rule())
    assert not g.positive


def test_a_single_contact_is_below_threshold() -> None:
    (g,) = detect([c(4, "1000", "mcp.linear.app")], matcher(), rule())
    assert not g.positive and g.endpoint_class == "mcp"


def test_a_file_without_timestamps_is_one_window() -> None:
    a_and_aaaa = [c(1, None, "api.anthropic.com."), c(2, None, "api.anthropic.com.")]
    (g,) = detect(a_and_aaaa, matcher(), rule())
    assert g.positive and g.contacts == 2


def test_classes_and_sources_are_separate_groups() -> None:
    contacts = [
        c(1, "1", "api.openai.com"),
        c(2, "2", "mcp.notion.com"),
        c(3, "3", "api.anthropic.com"),
        c(4, "4", "mcp.notion.com", source="10.0.0.2"),
    ]
    groups = detect(contacts, matcher(), rule())
    summary = [(g.source, g.endpoint_class, g.endpoints, g.positive) for g in groups]
    assert summary == [
        ("10.0.0.1", "llm", ("api.anthropic.com", "api.openai.com"), True),
        ("10.0.0.1", "mcp", ("mcp.notion.com",), False),
        ("10.0.0.2", "mcp", ("mcp.notion.com",), False),
    ]


def test_lookalikes_and_ip_literals_never_form_a_group() -> None:
    contacts = [
        c(1, "1", "api.openai.com.example.net"),
        c(2, "2", "api.openai.com.example.net"),
        c(3, "3", "198.51.100.7:443"),
        c(4, "4", "198.51.100.7:443"),
    ]
    assert detect(contacts, matcher(), rule()) == []


def test_sources_are_normalised_into_one_group() -> None:
    contacts = [
        c(1, None, "api.openai.com", "[2001:db8::14]:1"),
        c(2, None, "api.openai.com", "2001:DB8:0::14"),
    ]
    (g,) = detect(contacts, matcher(), rule())
    assert g.positive and g.source == "2001:db8::14"


def test_a_three_contact_rule_needs_three_in_the_window() -> None:
    rule = K6Rule(min_contacts=3, window_seconds=600)
    two_close = [
        c(1, "0", "api.openai.com"),
        c(2, "100", "api.openai.com"),
        c(3, "900", "api.openai.com"),
    ]
    assert not detect(two_close, matcher(), rule)[0].positive
    three = [*two_close, c(4, "500", "api.openai.com")]
    assert detect(three, matcher(), rule)[0].positive


def test_a_k6_policy_without_both_values_is_refused() -> None:
    """load_rule fails closed on its own, not only behind the schema."""
    entry = {"id": "min_contacts", "value": 2}
    policy = SimpleNamespace(get=lambda _rel: SimpleNamespace(entries=[entry]))
    with pytest.raises(PolicyError, match="window_seconds"):
        load_rule(policy)  # type: ignore[arg-type]
