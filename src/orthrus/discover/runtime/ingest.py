"""`orthrus runtime ingest`: parse allowlisted logs and report K6 findings (ADR-0033 O6).

The caller checks the allowlist before any file is opened; this module only parses what it is
given and builds the ``runtime-v1`` document.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orthrus.discover.runtime.endpoints import Matcher, load_matcher
from orthrus.discover.runtime.k6 import K6Rule, detect, group_doc, load_rule
from orthrus.discover.runtime.parsers import detect_format, parse_log
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import Limits

SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class LogInput:
    relpath: str  # as shown in the output: root-relative, POSIX separators
    path: Path  # resolved, already allowlisted
    fmt: str | None  # None: detect


def ingest_one(
    item: LogInput, matcher: Matcher, rule: K6Rule, limits: Limits
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    fmt = item.fmt or detect_format(item.path, limits)
    parsed = parse_log(item.path, fmt, limits)
    groups = detect(parsed.contacts, matcher, rule)
    summary = {
        "file": item.relpath,
        "format": fmt,
        "lines": parsed.lines,
        "lines_unparsed": parsed.lines_unparsed,
        "lines_too_long": parsed.lines_too_long,
        "contacts": len(parsed.contacts),
        "timestamps": parsed.timestamps,
    }
    findings = [dict(group_doc(g, item.relpath)) for g in groups if g.positive]
    below = [dict(group_doc(g, item.relpath)) for g in groups if not g.positive]
    return summary, findings, below


def ingest(items: Sequence[LogInput], policy: PolicySet, tool_version: str) -> dict[str, Any]:
    limits = policy.limits()
    matcher = load_matcher(policy)
    rule = load_rule(policy)
    files: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    below: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda i: i.relpath):
        summary, found, low = ingest_one(item, matcher, rule, limits)
        files.append(summary)
        findings.extend(found)
        below.extend(low)
    order = lambda d: (d["file"], d["line"], d["source"], d["endpoint_class"])  # noqa: E731
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": tool_version,
        "policy_versions": policy.versions(),
        "rule": {"min_contacts": rule.min_contacts, "window_seconds": rule.window_seconds},
        "files": files,
        "findings": sorted(findings, key=order),
        "below_threshold": sorted(below, key=order),
    }
