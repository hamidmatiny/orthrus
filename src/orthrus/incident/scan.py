"""`orthrus incident scan` and `incident report`: inputs, verification and the output document
(ADR-0035 O1, O2, O4, O5).

The log is verified first. Only its readable, intact prefix is scanned; a finding is marked
``checkpointed`` when a verified signed checkpoint covers its entry. No clock is read (§0.7).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orthrus.errors import CanonicalJSONError, OrthrusError, ParseError, UsageError
from orthrus.identity.envelope import check_signatures
from orthrus.identity.keys import TrustedKey
from orthrus.identity.manifest import SchemaInvalid, open_envelope, read_json_file, validate
from orthrus.incident.rules import Expectations, format_ts, load_rules, parse_ts, run_rules
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import Limits, check_file_size, load_json, load_yaml
from orthrus.tlog.chain import check as check_entry
from orthrus.tlog.log import CHECKPOINTS, ENTRIES, META, lines, read_meta
from orthrus.tlog.verify import verify

SCHEMA_VERSION = "1"
MAX_WINDOW_HOURS = 720
CUTOFF_OPERATIONS = ("cutoff_apply", "cutoff_revert")


@dataclass(frozen=True)
class Manifests:
    tools: Mapping[str, frozenset[str]]
    files: list[dict[str, str]]
    trust_sha256: str


@dataclass(frozen=True)
class Expect:
    expectations: Expectations
    sha256: str


def parse_window(value: str) -> int:
    """``<n>h`` -> hours, 1 to 720."""
    digits = value[:-1]
    if not value.endswith("h") or not digits.isascii() or not digits.isdigit():
        raise UsageError("--window must look like 48h")
    hours = int(digits)
    if not 1 <= hours <= MAX_WINDOW_HOURS:
        raise UsageError(f"--window must be between 1h and {MAX_WINDOW_HOURS}h")
    return hours


def start_of(as_of: str) -> dt.datetime:
    """``YYYY-MM-DD`` -> that day at 00:00:00 UTC."""
    return dt.datetime.strptime(as_of, "%Y-%m-%d").replace(tzinfo=dt.UTC)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_manifests(
    directory: Path,
    trusted: Mapping[str, TrustedKey],
    trust_sha256: str,
    as_of: str,
    schemas: Path,
    limits: Limits,
) -> Manifests:
    """Agent ID -> declared tool names, from every ``*.json`` envelope. Any failure refuses (O1)."""
    if not directory.is_dir():
        raise UsageError(f"not a directory: {directory}")
    tools: dict[str, frozenset[str]] = {}
    files: list[dict[str, str]] = []
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            raise UsageError(f"{path.name}: not a regular file")
        try:
            envelope = read_json_file(path, limits)
            payload, manifest = open_envelope(envelope, schemas, limits)
        except (SchemaInvalid, ValueError, ParseError, CanonicalJSONError):
            raise UsageError(f"{path.name}: not a valid signed manifest") from None
        key, codes = check_signatures(envelope, payload, trusted, as_of)
        if key is None:
            raise UsageError(f"{path.name}: signature not verified ({', '.join(codes)})")
        agent = str(manifest["agent_id"])
        if agent in tools:
            raise UsageError(f"{path.name}: a second manifest for {agent}")
        tools[agent] = frozenset(str(t["name"]) for t in manifest["tools"])
        files.append({"file": path.name, "sha256": sha256_file(path), "agent_id": agent})
    if not files:
        raise UsageError(f"no signed manifests (*.json) in {directory}")
    return Manifests(tools=tools, files=files, trust_sha256=trust_sha256)


def load_expectations(path: Path, schemas: Path, limits: Limits) -> Expect:
    """The operator's expectations file (YAML), read under the limits and validated."""
    if not path.is_file():
        raise UsageError(f"not a file: {path}")
    check_file_size(path.stat().st_size, limits)
    data = path.read_bytes()
    doc = load_yaml(data, limits)
    validate(doc, schemas, "incident-expect-v1.schema.json")
    tools: dict[str, frozenset[str]] = {}
    creds: dict[str, frozenset[str]] = {}
    for agent in doc["agents"]:
        agent_id = str(agent["agent_id"])
        if agent_id in tools:
            raise UsageError(f"the expectations file lists {agent_id} more than once")
        tools[agent_id] = frozenset(agent.get("tools", []))
        creds[agent_id] = frozenset(agent.get("credentials", []))
    return Expect(Expectations(tools=tools, credentials=creds), hashlib.sha256(data).hexdigest())


def readable(raw: Sequence[bytes], limits: Limits) -> list[Mapping[str, Any]]:
    """Entries up to the first line that is not a valid entry."""
    out: list[Mapping[str, Any]] = []
    for line in raw:
        if not line.strip():
            continue
        try:
            entry = load_json(line, limits)
            check_entry(entry, "tlog-entry-v1.schema.json")
        except (OrthrusError, ValueError):
            break
        out.append(entry)
    return out


def intact_prefix(
    entries: Sequence[Mapping[str, Any]], failure: Mapping[str, Any] | None
) -> Sequence[Mapping[str, Any]]:
    """All entries if the log verified; else those before the first failure's index (O4).

    Index 0 is an unreadable checkpoint line, which says nothing about the entries.
    """
    if failure is None or failure["index"] == 0:
        return entries
    return entries[: max(0, min(len(entries), int(failure["index"]) - 1))]


def _str_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def cutoffs(
    entries: Sequence[Mapping[str, Any]], start: dt.datetime, end: dt.datetime | None
) -> list[dict[str, Any]]:
    """Cut-off apply and revert entries in the examined period (ADR-0030 O5)."""
    out = []
    for e in entries:
        attrs = e["attrs"]
        if e["action"] != "file_write" or attrs.get("operation") not in CUTOFF_OPERATIONS:
            continue
        when = parse_ts(str(e["ts"]))
        if when < start or (end is not None and when >= end):
            continue
        out.append(
            {
                "seq": e["seq"],
                "ts": e["ts"],
                "operation": attrs["operation"],
                "file": e["target"],
                "agent_id": _str_or_none(attrs.get("agent_id")),
                "before_sha256": _str_or_none(attrs.get("before_sha256")),
                "after_sha256": _str_or_none(attrs.get("after_sha256")),
            }
        )
    return out


def _affected(findings: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    agents: dict[str, dict[str, Any]] = {}
    for f in findings:
        a = agents.setdefault(
            f["agent_id"],
            {"agent_id": f["agent_id"], "rules": {}, "first_ts": f["ts"], "last_ts": f["ts"]},
        )
        a["rules"][f["rule"]] = a["rules"].get(f["rule"], 0) + 1
        a["first_ts"] = min(a["first_ts"], f["ts"])
        a["last_ts"] = max(a["last_ts"], f["ts"])
    return [agents[k] for k in sorted(agents)]


def incident_doc(
    log_dir: Path,
    trusted: Mapping[str, TrustedKey],
    trust_sha256: str,
    as_of: str,
    window_hours: int | None,
    policy: PolicySet,
    manifests: Manifests | None,
    expect: Expect | None,
    tool_version: str,
    schemas: Path,
) -> dict[str, Any]:
    """The ``incident-v1`` document. ``window_hours`` None is a scan, with no end."""
    limits = policy.limits()
    meta = read_meta(log_dir, limits)
    raw = list(lines(log_dir / ENTRIES, limits))
    result = verify(
        meta["log_id"], raw, list(lines(log_dir / CHECKPOINTS, limits)), trusted, limits
    )
    total = sum(1 for x in raw if x.strip())
    scanned = intact_prefix(readable(raw, limits), result["failure"])
    start = start_of(as_of)
    end = None if window_hours is None else start + dt.timedelta(hours=window_hours)
    findings, summaries, not_run = run_rules(
        scanned,
        start,
        end,
        load_rules(policy),
        None if manifests is None else manifests.tools,
        None if expect is None else expect.expectations,
        int(result["verified_through"]),
    )
    doc = {
        "schema_version": SCHEMA_VERSION,
        "kind": "scan" if window_hours is None else "report",
        "log_id": meta["log_id"],
        "as_of": as_of,
        "window": {
            "start": format_ts(start),
            "end": None if end is None else format_ts(end),
            "hours": window_hours,
        },
        "verification": dict(result),
        "entries": {"total": total, "scanned": len(scanned), "left_out": total - len(scanned)},
        "rules": summaries,
        "not_run": not_run,
        "findings": findings,
        "affected_agents": _affected(findings),
        "cutoffs": cutoffs(scanned, start, end),
        "inputs": {
            "log": {
                "meta_sha256": sha256_file(log_dir / META),
                "entries_sha256": sha256_file(log_dir / ENTRIES),
                "checkpoints_sha256": sha256_file(log_dir / CHECKPOINTS),
            },
            "trust_sha256": trust_sha256,
            "manifest_trust_sha256": None if manifests is None else manifests.trust_sha256,
            "manifests": [] if manifests is None else manifests.files,
            "expect_sha256": None if expect is None else expect.sha256,
        },
        "policy_versions": policy.versions(),
        "tool_version": tool_version,
    }
    validate(doc, schemas, "incident-v1.schema.json")
    return doc
