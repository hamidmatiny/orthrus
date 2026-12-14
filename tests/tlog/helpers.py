"""Shared helpers for tamper-evident log tests: a fixed clock, a key, a trust file and a log."""

from __future__ import annotations

import datetime as dt
import itertools
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.identity.keys import parse_trust, trust_entry
from orthrus.policy.loader import load_policy
from orthrus.safety.limits import Limits
from orthrus.tlog import log
from tests.conftest import REPO

LOG_ID = "example.org/agents"
START = dt.datetime(2026, 12, 14, 9, 0, 0, tzinfo=dt.UTC)


@cache
def limits() -> Limits:
    return load_policy(REPO / "policy").limits()


@cache
def key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


def trust_doc(k: Ed25519PrivateKey | None = None) -> dict[str, Any]:
    k = k or key()
    return {
        "schema_version": "1",
        "keys": [trust_entry(k.public_key(), "test", "2026-01-01", "2027-12-31")],
    }


def trusted() -> Any:
    return parse_trust(trust_doc())


def clock(step: int = 1) -> Callable[[], dt.datetime]:
    """A fixed clock that moves ``step`` seconds per reading."""
    ticks = itertools.count()
    return lambda: START + dt.timedelta(seconds=step * next(ticks))


def record(i: int) -> dict[str, Any]:
    return {
        "agent_id": "agent-1",
        "action": "tool_call",
        "target": f"search-{i}",
        "attrs": {"i": i},
    }


def make_log(directory: Path, n: int, every: int = 0, step: int = 1) -> Path:
    log.init_log(directory, LOG_ID)
    log.append(directory, [record(i) for i in range(n)], clock(step), limits(), key(), every)
    return directory


def read_lines(directory: Path) -> tuple[list[bytes], list[bytes]]:
    return (
        list(log.lines(directory / log.ENTRIES, limits())),
        list(log.lines(directory / log.CHECKPOINTS, limits())),
    )
