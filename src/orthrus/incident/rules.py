"""Incident rules over the tamper-evident log (ADR-0035 O1, O3, O4).

Five fixed rule kinds. Their severities, thresholds and caps are policy data
(``policy/incident/rules.yaml``). The scan is a pure function of the log entries, the split time,
the policy and the operator inputs: it reads no clock (§0.7).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from orthrus.discover.runtime.endpoints import normalise_host, normalise_source
from orthrus.errors import PolicyError
from orthrus.policy.loader import PolicySet
from orthrus.tlog.chain import entry_bytes

RULES_FILE = "incident/rules.yaml"
KINDS = (
    "scope_creep",
    "tool_not_allowlisted",
    "new_destination",
    "unexpected_credential_read",
    "burst",
)
SEVERITIES = ("low", "medium", "high")
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str
    severity: str
    max_findings: int
    min_actions: int = 0
    window_seconds: int = 0


@dataclass(frozen=True)
class Expectations:
    """The operator's expectations file (``incident-expect-v1``): approved tools and credentials."""

    tools: Mapping[str, frozenset[str]]
    credentials: Mapping[str, frozenset[str]]


@dataclass
class _Out:
    rule: Rule
    listed: list[dict[str, Any]] = field(default_factory=list)
    total: int = 0

    def add(self, finding: dict[str, Any]) -> None:
        self.total += 1
        if len(self.listed) < self.rule.max_findings:
            self.listed.append(finding)


def load_rules(policy: PolicySet) -> list[Rule]:
    """The five rules, one per kind, in rule-ID order. Anything else is a policy error."""
    rules = []
    for e in policy.get(RULES_FILE).entries:
        params = e.get("params", {})
        rules.append(
            Rule(
                id=str(e["id"]),
                kind=str(e["kind"]),
                severity=str(e["severity"]),
                max_findings=int(e["max_findings"]),
                min_actions=int(params.get("min_actions", 0)),
                window_seconds=int(params.get("window_seconds", 0)),
            )
        )
    kinds = sorted(r.kind for r in rules)
    if kinds != sorted(KINDS):
        raise PolicyError(f"{RULES_FILE}: needs exactly one rule of each kind {list(KINDS)}")
    return sorted(rules, key=lambda r: r.id)


def parse_ts(ts: str) -> dt.datetime:
    return dt.datetime.strptime(ts, TS_FORMAT).replace(tzinfo=dt.UTC)


def format_ts(when: dt.datetime) -> str:
    return when.astimezone(dt.UTC).strftime(TS_FORMAT)


def entry_hash(entry: Mapping[str, Any]) -> str:
    """SHA-256 of the entry's canonical bytes (RFC 8785), as the chain hashes it."""
    return hashlib.sha256(entry_bytes(entry)).hexdigest()


def destination(target: str) -> str:
    """The host of an outbound target: a URL's host, or the target itself, normalised."""
    raw = target.strip()
    if "://" in raw:
        host = urlsplit(raw).hostname
        raw = host if host else raw
    return normalise_host(raw) or normalise_source(raw)


def _excerpt(entry: Mapping[str, Any], checkpointed_through: int) -> dict[str, Any]:
    return {
        "seq": entry["seq"],
        "ts": entry["ts"],
        "agent_id": entry["agent_id"],
        "action": entry["action"],
        "target": entry["target"],
        "prev": entry["prev"],
        "entry_sha256": entry_hash(entry),
        "checkpointed": int(entry["seq"]) <= checkpointed_through,
    }


def _finding(
    rule: Rule, entry: Mapping[str, Any], reason: str, cp: int, **extra: Any
) -> dict[str, Any]:
    return {
        "rule": rule.id,
        "kind": rule.kind,
        "severity": rule.severity,
        "reason": reason,
        "agent_id": entry["agent_id"],
        "ts": entry["ts"],
        "seq": entry["seq"],
        "entry": _excerpt(entry, cp),
        **extra,
    }


def run_rules(
    entries: Sequence[Mapping[str, Any]],
    start: dt.datetime,
    end: dt.datetime | None,
    rules: Sequence[Rule],
    manifest_tools: Mapping[str, frozenset[str]] | None,
    expect: Expectations | None,
    checkpointed_through: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """(findings, per-rule summaries, rules not run). Entries before ``start`` are the baseline."""
    baseline = [e for e in entries if parse_ts(str(e["ts"])) < start]
    examined = [
        e
        for e in entries
        if parse_ts(str(e["ts"])) >= start and (end is None or parse_ts(str(e["ts"])) < end)
    ]
    cp = checkpointed_through
    outs = {r.kind: _Out(r) for r in rules}
    not_run: list[dict[str, Any]] = []
    by_kind = {r.kind: r for r in rules}

    # I1 scope creep: tools absent from the agent's verified manifest.
    if manifest_tools is None:
        not_run.append({"rule": by_kind["scope_creep"].id, "why": "no --manifests given"})
    else:
        reported_unmanifested: set[str] = set()
        for e in examined:
            agent = str(e["agent_id"])
            if agent not in manifest_tools:
                if agent not in reported_unmanifested:
                    reported_unmanifested.add(agent)
                    outs["scope_creep"].add(_finding(by_kind["scope_creep"], e, "no_manifest", cp))
            elif e["action"] == "tool_call" and str(e["target"]) not in manifest_tools[agent]:
                outs["scope_creep"].add(
                    _finding(by_kind["scope_creep"], e, "tool_not_in_manifest", cp)
                )

    # I2 and I4: the operator's expectations file.
    if expect is None:
        for kind in ("tool_not_allowlisted", "unexpected_credential_read"):
            not_run.append({"rule": by_kind[kind].id, "why": "no --expect given"})
    else:
        for e in examined:
            agent, target = str(e["agent_id"]), str(e["target"])
            if e["action"] == "tool_call" and target not in expect.tools.get(agent, frozenset()):
                outs["tool_not_allowlisted"].add(
                    _finding(by_kind["tool_not_allowlisted"], e, "tool_not_allowlisted", cp)
                )
            if e["action"] == "credential_read" and target not in expect.credentials.get(
                agent, frozenset()
            ):
                outs["unexpected_credential_read"].add(
                    _finding(
                        by_kind["unexpected_credential_read"], e, "credential_not_expected", cp
                    )
                )

    # I3 new destinations: not reached by any agent in the baseline.
    seen = {destination(str(e["target"])) for e in baseline if e["action"] == "outbound"}
    first: dict[str, Mapping[str, Any]] = {}
    reached: dict[str, set[str]] = {}
    for e in examined:
        if e["action"] != "outbound":
            continue
        dest = destination(str(e["target"]))
        if dest in seen:
            continue
        first.setdefault(dest, e)
        reached.setdefault(dest, set()).add(str(e["agent_id"]))
    for dest in sorted(first, key=lambda d: (int(first[d]["seq"]), d)):
        outs["new_destination"].add(
            _finding(
                by_kind["new_destination"],
                first[dest],
                "destination_not_in_baseline",
                cp,
                destination=dest,
                agents=sorted(reached[dest]),
            )
        )

    # I5 bursts: maximal runs of at least min_actions entries by one agent within the window.
    burst = by_kind["burst"]
    per_agent: dict[str, list[Mapping[str, Any]]] = {}
    for e in examined:
        per_agent.setdefault(str(e["agent_id"]), []).append(e)
    for agent in sorted(per_agent):
        for run in _bursts(per_agent[agent], burst.min_actions, burst.window_seconds):
            outs["burst"].add(
                _finding(
                    burst,
                    run[0],
                    "burst",
                    cp,
                    actions=len(run),
                    first_seq=run[0]["seq"],
                    last_seq=run[-1]["seq"],
                    window_seconds=burst.window_seconds,
                )
            )

    findings = sorted(
        (f for o in outs.values() for f in o.listed),
        key=lambda f: (f["ts"], f["seq"], f["rule"]),
    )
    summaries = [
        {
            "rule": r.id,
            "kind": r.kind,
            "severity": r.severity,
            "found": outs[r.kind].total,
            "listed": len(outs[r.kind].listed),
        }
        for r in rules
    ]
    return findings, summaries, sorted(not_run, key=lambda n: n["rule"])


def _bursts(
    entries: Sequence[Mapping[str, Any]], min_actions: int, window: int
) -> list[list[Mapping[str, Any]]]:
    """Maximal runs in which every ``min_actions`` consecutive entries span at most ``window``
    seconds. Entries are in ``seq`` order; ``ts`` is the caller's clock and may go backwards, so
    a span is the latest minus the earliest time, not the last minus the first.
    """
    times = [parse_ts(str(e["ts"])) for e in entries]

    def fits(k: int) -> bool:  # the min_actions entries ending at index k
        span = times[k - min_actions + 1 : k + 1]
        return (max(span) - min(span)).total_seconds() <= window

    runs: list[list[Mapping[str, Any]]] = []
    k = min_actions - 1
    while k < len(entries):
        if not fits(k):
            k += 1
            continue
        first = k - min_actions + 1
        while k + 1 < len(entries) and fits(k + 1):
            k += 1
        runs.append(list(entries[first : k + 1]))
        k += min_actions  # the next run shares no entry with this one
    return runs
