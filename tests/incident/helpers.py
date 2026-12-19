"""Shared fixtures for the incident tests: a log written with chosen timestamps, a signed
manifest, an expectations file and a CLI runner (ADR-0035)."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus import cli
from orthrus.identity.envelope import sign
from orthrus.tlog import log
from tests.identity.helpers import make_repo, manifest_for
from tests.tlog.helpers import LOG_ID, key, limits, trust_doc

AS_OF = "2026-12-14"
DAY = dt.datetime(2026, 12, 14, tzinfo=dt.UTC)
BEFORE = DAY - dt.timedelta(days=1)  # baseline time
AGENT = "agent-a"
OTHER = "agent-b"

Row = tuple[dt.datetime, str, str, str] | tuple[dt.datetime, str, str, str, dict[str, Any]]


def at(seconds: int, base: dt.datetime = DAY) -> dt.datetime:
    return base + dt.timedelta(seconds=seconds)


def write_log(directory: Path, rows: Sequence[Row], checkpoint: bool = True) -> Path:
    """A log whose entries carry exactly the given times; one checkpoint over all of them."""
    times: Iterator[dt.datetime] = iter([r[0] for r in rows])
    records = [
        {"agent_id": r[1], "action": r[2], "target": r[3], "attrs": r[4] if len(r) > 4 else {}}
        for r in rows
    ]
    log.init_log(directory, LOG_ID)
    if records:
        log.append(directory, records, lambda: next(times), limits())
    if checkpoint and records:
        log.checkpoint(directory, key(), lambda: rows[-1][0], limits())
    return directory


def write_trust(path: Path, k: Ed25519PrivateKey | None = None) -> Path:
    path.write_text(json.dumps(trust_doc(k)), encoding="utf-8")
    return path


def signed_manifest(tmp: Path, tools: Sequence[str], signer: Ed25519PrivateKey) -> tuple[Path, str]:
    """(directory holding one signed manifest, its agent ID); the manifest declares ``tools``."""
    manifest = manifest_for(make_repo(tmp / "repo"), "support")
    manifest["tools"] = [{"name": t, "source": "function", "permissions": []} for t in tools]
    out = tmp / "manifests"
    out.mkdir()
    (out / "support.json").write_text(json.dumps(sign(manifest, signer)), encoding="utf-8")
    return out, str(manifest["agent_id"])


def write_expect(path: Path, agents: dict[str, dict[str, list[str]]]) -> Path:
    doc = {"schema_version": "1", "agents": [{"agent_id": a, **v} for a, v in agents.items()]}
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def run(capsys: pytest.CaptureFixture[str], args: list[str]) -> tuple[int, str, str]:
    code = cli.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err
