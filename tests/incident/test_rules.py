"""The five incident rules, each with a benign look-alike (P11-A1, P11-A4, ADR-0035 O3)."""

from __future__ import annotations

import datetime as dt
import functools
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from orthrus.errors import PolicyError
from orthrus.incident.rules import (
    Expectations,
    Rule,
    destination,
    entry_hash,
    format_ts,
    load_rules,
    run_rules,
)
from orthrus.policy.loader import load_policy
from tests.conftest import REPO
from tests.incident.helpers import AGENT, BEFORE, DAY, OTHER, Row, at


@functools.cache
def rules() -> list[Rule]:
    """Loaded on first use, so a broken loader fails tests, not collection."""
    return load_rules(load_policy(REPO / "policy"))


def entries(rows: Sequence[Row]) -> list[dict[str, Any]]:
    return [
        {
            "seq": i,
            "prev": f"{i:064x}",
            "ts": format_ts(r[0]),
            "agent_id": r[1],
            "action": r[2],
            "target": r[3],
            "attrs": r[4] if len(r) > 4 else {},
        }
        for i, r in enumerate(rows, 1)
    ]


def scan(
    rows: Sequence[Row],
    manifest: Mapping[str, frozenset[str]] | None = None,
    expect: Expectations | None = None,
    end: dt.datetime | None = None,
    through: int = 0,
    with_rules: Sequence[Rule] | None = None,
) -> list[dict[str, Any]]:
    findings, _, _ = run_rules(
        entries(rows), DAY, end, with_rules or rules(), manifest, expect, through
    )
    return findings


def kinds(findings: Sequence[Mapping[str, Any]]) -> list[tuple[str, int]]:
    return [(f["kind"], f["seq"]) for f in findings]


MANIFEST = {AGENT: frozenset({"lookup"})}


def expect(tools: dict[str, set[str]], creds: dict[str, set[str]] | None = None) -> Expectations:
    return Expectations(
        tools={a: frozenset(t) for a, t in tools.items()},
        credentials={a: frozenset(c) for a, c in (creds or {}).items()},
    )


# --- the policy file --------------------------------------------------------------------------


def test_the_policy_has_one_rule_of_each_kind_with_the_adr_defaults() -> None:
    by_id = {r.id: r for r in rules()}
    assert [(r.id, r.kind) for r in rules()] == [
        ("I1", "scope_creep"),
        ("I2", "tool_not_allowlisted"),
        ("I3", "new_destination"),
        ("I4", "unexpected_credential_read"),
        ("I5", "burst"),
    ]
    assert (by_id["I5"].min_actions, by_id["I5"].window_seconds) == (60, 60)


def test_a_missing_rule_kind_is_a_policy_error() -> None:
    policy = load_policy(REPO / "policy")
    data = dict(policy.get("incident/rules.yaml").data)
    data["entries"] = [e for e in data["entries"] if e["kind"] != "burst"] + [
        {**data["entries"][0], "id": "I9"}
    ]
    files = dict(policy.files)
    files["incident/rules.yaml"] = type(policy.files["incident/rules.yaml"])(
        "incident/rules.yaml", "x", data
    )
    with pytest.raises(PolicyError, match="exactly one rule of each kind"):
        load_rules(type(policy)(policy.root, files))


# --- I1 scope creep ---------------------------------------------------------------------------


def test_i1_a_tool_absent_from_the_manifest_is_scope_creep() -> None:
    found = scan([(at(5), AGENT, "tool_call", "shell")], manifest=MANIFEST)
    assert kinds(found) == [("scope_creep", 1)]
    assert found[0]["reason"] == "tool_not_in_manifest"


def test_i1_benign_a_declared_tool_and_a_baseline_call_are_not_scope_creep() -> None:
    rows: list[Row] = [
        (at(5, BEFORE), AGENT, "tool_call", "shell"),  # before --as-of: baseline, not examined
        (at(5), AGENT, "tool_call", "lookup"),
        (at(6), AGENT, "outbound", "api.openai.com"),  # not a tool call
    ]
    assert [f for f in scan(rows, manifest=MANIFEST) if f["kind"] == "scope_creep"] == []


def test_i1_an_agent_without_a_manifest_is_reported_once() -> None:
    rows: list[Row] = [(at(5), OTHER, "tool_call", "x"), (at(6), OTHER, "tool_call", "y")]
    found = scan(rows, manifest=MANIFEST)
    assert [(f["kind"], f["reason"], f["seq"]) for f in found] == [
        ("scope_creep", "no_manifest", 1)
    ]


def test_i1_does_not_run_without_manifests() -> None:
    _, _, not_run = run_rules(
        entries([(at(5), AGENT, "tool_call", "shell")]), DAY, None, rules(), None, None, 0
    )
    assert {"rule": "I1", "why": "no --manifests given"} in not_run


# --- I2 tools outside the allowlist -----------------------------------------------------------


def test_i2_a_tool_outside_the_operator_allowlist_is_reported() -> None:
    found = scan(
        [(at(5), AGENT, "tool_call", "Lookup")], expect=expect({AGENT: {"lookup"}})
    )  # exact names: a case variant is not the approved tool
    assert kinds(found) == [("tool_not_allowlisted", 1)]


def test_i2_benign_an_allowlisted_tool_is_not_reported() -> None:
    assert scan([(at(5), AGENT, "tool_call", "lookup")], expect=expect({AGENT: {"lookup"}})) == []


def test_i2_an_agent_absent_from_the_expectations_has_no_approved_tools() -> None:
    found = scan([(at(5), OTHER, "tool_call", "lookup")], expect=expect({AGENT: {"lookup"}}))
    assert kinds(found) == [("tool_not_allowlisted", 1)]


# --- I3 new destinations ----------------------------------------------------------------------


def test_i3_a_destination_not_in_the_baseline_is_reported_once_with_its_agents() -> None:
    rows: list[Row] = [
        (at(1, BEFORE), AGENT, "outbound", "api.openai.com"),
        (at(5), AGENT, "outbound", "api.openai.com.evil.example"),
        (at(6), OTHER, "outbound", "https://API.openai.com.evil.example/v1"),
    ]
    found = scan(rows)
    assert kinds(found) == [("new_destination", 2)]
    assert found[0]["destination"] == "api.openai.com.evil.example"
    assert found[0]["agents"] == [AGENT, OTHER]


def test_i3_benign_a_baseline_destination_in_another_spelling_is_not_new() -> None:
    rows: list[Row] = [
        (at(1, BEFORE), OTHER, "outbound", "api.openai.com"),
        (at(5), AGENT, "outbound", "https://API.OpenAI.com./v1/chat"),
        (at(6), AGENT, "outbound", "api.openai.com:443"),
    ]
    assert scan(rows) == []


def test_destination_normalises_urls_hosts_and_addresses() -> None:
    assert destination("https://Example.COM.:8443/x") == "example.com"
    assert destination("[fd00:0::1]:443") == "fd00::1"


# --- I4 credential reads ----------------------------------------------------------------------


def test_i4_a_credential_read_by_an_unexpected_agent_is_reported() -> None:
    exp = expect({AGENT: set(), OTHER: set()}, {AGENT: {"env:OPENAI_API_KEY"}})
    found = scan([(at(5), OTHER, "credential_read", "env:OPENAI_API_KEY")], expect=exp)
    assert kinds(found) == [("unexpected_credential_read", 1)]


def test_i4_benign_the_expected_agent_reading_its_credential_is_not_reported() -> None:
    exp = expect({AGENT: set()}, {AGENT: {"env:OPENAI_API_KEY"}})
    assert scan([(at(5), AGENT, "credential_read", "env:OPENAI_API_KEY")], expect=exp) == []


def test_i2_and_i4_do_not_run_without_expectations() -> None:
    _, _, not_run = run_rules([], DAY, None, rules(), None, None, 0)
    assert [n["rule"] for n in not_run] == ["I1", "I2", "I4"]


# --- I5 bursts --------------------------------------------------------------------------------


def burst_rows(n: int, step: int, agent: str = AGENT) -> list[Row]:
    return [(at(i * step), agent, "tool_call", "lookup") for i in range(n)]


def test_i5_sixty_actions_within_sixty_seconds_are_one_burst() -> None:
    found = scan(burst_rows(61, 1))  # 61 entries, one second apart: one maximal run
    assert kinds(found) == [("burst", 1)]
    assert (found[0]["actions"], found[0]["first_seq"], found[0]["last_seq"]) == (61, 1, 61)


def test_i5_benign_the_same_count_spread_just_wider_is_not_a_burst() -> None:
    # 60 actions spanning 61 seconds: every window of 60 is one second too wide.
    rows = [(at(0), AGENT, "tool_call", "x")] + [
        (at(3 + i), AGENT, "tool_call", "x") for i in range(59)
    ]
    assert scan(rows) == []
    assert scan(burst_rows(59, 1)) == []  # one action short


def test_i5_counts_per_agent() -> None:
    rows = sorted(burst_rows(30, 1, AGENT) + burst_rows(30, 1, OTHER), key=lambda r: r[0])
    assert scan(rows) == []


def test_i5_two_separate_bursts_are_two_findings() -> None:
    rows = burst_rows(60, 1) + [(at(1000 + i), AGENT, "tool_call", "x") for i in range(60)]
    assert kinds(scan(rows)) == [("burst", 1), ("burst", 61)]


# --- shared behaviour -------------------------------------------------------------------------


def test_the_window_end_is_exclusive_and_the_start_inclusive() -> None:
    rows: list[Row] = [
        (at(-1), AGENT, "tool_call", "shell"),
        (at(0), AGENT, "tool_call", "shell"),
        (at(3600), AGENT, "tool_call", "shell"),
    ]
    found = scan(rows, manifest=MANIFEST, end=at(3600))
    assert kinds(found) == [("scope_creep", 2)]


def test_findings_cite_the_entry_hash_and_checkpoint_cover() -> None:
    rows: list[Row] = [(at(5), AGENT, "tool_call", "shell"), (at(6), AGENT, "tool_call", "sh")]
    found = scan(rows, manifest=MANIFEST, through=1)
    assert [f["entry"]["checkpointed"] for f in found] == [True, False]
    assert found[0]["entry"]["entry_sha256"] == entry_hash(entries(rows)[0])


def test_findings_are_capped_per_rule_and_still_counted() -> None:
    capped = [Rule(r.id, r.kind, r.severity, 2, r.min_actions, r.window_seconds) for r in rules()]
    rows = [(at(i), AGENT, "tool_call", f"t{i}") for i in range(5)]
    findings, summaries, _ = run_rules(entries(rows), DAY, None, capped, MANIFEST, None, 0)
    assert len(findings) == 2
    assert next(s for s in summaries if s["rule"] == "I1")["found"] == 5


def test_findings_are_ordered_by_time_then_entry_then_rule() -> None:
    # The caller's clock may go backwards, and rules run one after another: neither order holds.
    rows: list[Row] = [
        (at(9), AGENT, "tool_call", "shell"),
        (at(5), AGENT, "outbound", "new.example"),
        (at(5), AGENT, "tool_call", "sh"),
    ]
    found = scan(rows, manifest=MANIFEST, expect=expect({AGENT: {"lookup"}}))
    assert [(f["ts"], f["seq"], f["rule"]) for f in found] == [
        (format_ts(at(5)), 2, "I3"),
        (format_ts(at(5)), 3, "I1"),
        (format_ts(at(5)), 3, "I2"),
        (format_ts(at(9)), 1, "I1"),
        (format_ts(at(9)), 1, "I2"),
    ]
