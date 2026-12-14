"""Writing a log: init, append, checkpoint and export (ADR-0028 O2, O3, O4).

A log is a directory with ``log.json`` (the log ID), ``entries.jsonl`` and ``checkpoints.jsonl``.
One writer at a time: ``append`` and ``checkpoint`` hold an exclusive lock on the entries file and
sync each write to disk. The clock is a parameter; only the CLI's sidecar entry point reads the
wall clock (§0.7).
"""

from __future__ import annotations

import base64
import datetime as dt
import fcntl
import os
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.errors import ParseError, UsageError
from orthrus.identity.keys import key_id, parse_trust
from orthrus.report.canonical_json import canonicalize
from orthrus.safety.limits import Limits, check_log_line, load_json
from orthrus.tlog.chain import check as check_schema
from orthrus.tlog.chain import checkpoint_message, entry_bytes, genesis, link

META = "log.json"
ENTRIES = "entries.jsonl"
CHECKPOINTS = "checkpoints.jsonl"
TRUST = "trust.json"
RECORD_KEYS = frozenset({"agent_id", "action", "target", "attrs"})

Clock = Callable[[], dt.datetime]


def timestamp(clock: Clock) -> str:
    """RFC 3339 UTC to the second, from the injected clock."""
    now = clock()
    if now.tzinfo is None:
        raise UsageError("the log clock must return a timezone-aware time")
    return now.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def lines(path: Path, limits: Limits) -> Iterator[bytes]:
    """The lines of a log file, without their newline. A line over the limit raises."""
    with path.open("rb") as fh:
        while True:
            line = fh.readline(limits.max_log_line_bytes + 2)
            if not line:
                return
            body = line[:-1] if line.endswith(b"\n") else line
            check_log_line(body, limits)  # an over-long line arrives as a chunk over the limit
            yield body


def _last(path: Path, limits: Limits) -> bytes | None:
    last = None
    for line in lines(path, limits):
        if line.strip():
            last = line
    return last


def init_log(directory: Path, log_id: str) -> None:
    meta = {"schema_version": "1", "log_id": log_id}
    check_schema(meta, "tlog-meta-v1.schema.json")
    if directory.exists() and any(directory.iterdir()):
        raise UsageError(f"refusing to initialise a non-empty directory: {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / META).write_bytes(canonicalize(meta) + b"\n")
    (directory / ENTRIES).write_bytes(b"")
    (directory / CHECKPOINTS).write_bytes(b"")


def read_meta(directory: Path, limits: Limits) -> dict[str, Any]:
    path = directory / META
    if not path.is_file():
        raise UsageError(f"not a log directory (no {META}): {directory}")
    meta = load_json(path.read_bytes(), limits)
    check_schema(meta, "tlog-meta-v1.schema.json")
    return dict(meta)


@dataclass(frozen=True)
class Head:
    """The chain's end: the last ``seq`` and ``h_seq``."""

    seq: int
    hash: bytes


def head_of(directory: Path, meta: Mapping[str, Any], limits: Limits) -> Head:
    last = _last(directory / ENTRIES, limits)
    if last is None:
        return Head(0, genesis(meta["log_id"]))
    entry = load_json(last, limits)
    check_schema(entry, "tlog-entry-v1.schema.json")
    return Head(entry["seq"], link(bytes.fromhex(entry["prev"]), entry))


def _write(fh: IO[bytes], data: bytes) -> None:
    fh.write(data)
    fh.flush()
    os.fsync(fh.fileno())


def _sign(meta: Mapping[str, Any], head: Head, key: Ed25519PrivateKey, ts: str) -> dict[str, Any]:
    message = checkpoint_message(meta["log_id"], head.seq, head.hash.hex())
    record = {
        "log_id": meta["log_id"],
        "n": head.seq,
        "head": head.hash.hex(),
        "key_id": key_id(key.public_key()),
        "sig": base64.b64encode(key.sign(message)).decode("ascii"),
        "ts": ts,
    }
    check_schema(record, "tlog-checkpoint-v1.schema.json")
    return record


def _last_checkpoint(directory: Path, limits: Limits) -> tuple[int, str | None]:
    last = _last(directory / CHECKPOINTS, limits)
    if last is None:
        return 0, None
    record = load_json(last, limits)
    check_schema(record, "tlog-checkpoint-v1.schema.json")
    return record["n"], record["ts"]


def _seconds(start: str, end: str) -> float:
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return (dt.datetime.strptime(end, fmt) - dt.datetime.strptime(start, fmt)).total_seconds()


@dataclass(frozen=True)
class Appended:
    entries: int
    checkpoints: int
    last_seq: int


def append(
    directory: Path,
    records: Iterable[Mapping[str, Any]],
    clock: Clock,
    limits: Limits,
    key: Ed25519PrivateKey | None = None,
    every: int = 0,
    every_seconds: int = 0,
) -> Appended:
    """Append records (``agent_id``, ``action``, ``target``, optional ``attrs``); ORTHRUS sets
    ``seq``, ``prev`` and ``ts``. With a key, write a checkpoint after every ``every`` entries or
    once ``every_seconds`` have passed since the last checkpoint (§7)."""
    meta = read_meta(directory, limits)
    written = checkpoints = 0
    with (directory / ENTRIES).open("ab") as fh, (directory / CHECKPOINTS).open("ab") as cp:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        head = head_of(directory, meta, limits)
        last_n, last_ts = _last_checkpoint(directory, limits)
        for number, record in enumerate(records, 1):
            extra = sorted(set(record) - RECORD_KEYS)
            if extra:
                raise UsageError(f"record {number}: unexpected fields {extra}")
            ts = timestamp(clock)
            entry = {
                "seq": head.seq + 1,
                "prev": head.hash.hex(),
                "ts": ts,
                "agent_id": record.get("agent_id"),
                "action": record.get("action"),
                "target": record.get("target"),
                "attrs": record.get("attrs", {}),
            }
            try:
                check_schema(entry, "tlog-entry-v1.schema.json")
            except ParseError as exc:  # fixed text and the field path only (S1)
                raise UsageError(f"record {number}: {exc}") from exc
            data = entry_bytes(entry)
            check_log_line(data, limits)
            _write(fh, data + b"\n")
            head = Head(entry["seq"], link(head.hash, entry))
            written += 1
            last_ts = last_ts or ts
            due = (every and head.seq - last_n >= every) or (
                every_seconds and _seconds(last_ts, ts) >= every_seconds
            )
            if key is not None and due:
                _write(cp, canonicalize(_sign(meta, head, key, ts)) + b"\n")
                last_n, last_ts = head.seq, ts
                checkpoints += 1
    return Appended(written, checkpoints, head.seq)


def checkpoint(directory: Path, key: Ed25519PrivateKey, clock: Clock, limits: Limits) -> int:
    """Sign the current head; return its index. Refuses an empty log."""
    meta = read_meta(directory, limits)
    with (directory / ENTRIES).open("ab") as fh, (directory / CHECKPOINTS).open("ab") as cp:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        head = head_of(directory, meta, limits)
        if head.seq == 0:
            raise UsageError("refusing to checkpoint an empty log")
        _write(cp, canonicalize(_sign(meta, head, key, timestamp(clock))) + b"\n")
    return head.seq


def export(directory: Path, out: Path, trust: Mapping[str, Any], limits: Limits) -> int:
    """Copy the log byte for byte, with the trust entries of the keys that signed its
    checkpoints; return the number of keys exported."""
    read_meta(directory, limits)
    if out.exists() and any(out.iterdir()):
        raise UsageError(f"refusing to export into a non-empty directory: {out}")
    trusted = parse_trust(trust)
    used = set()
    for line in lines(directory / CHECKPOINTS, limits):
        if line.strip():
            record = load_json(line, limits)
            check_schema(record, "tlog-checkpoint-v1.schema.json")
            used.add(record["key_id"])
    missing = sorted(used - set(trusted))
    if missing:
        raise UsageError(f"the trust file has no entry for checkpoint keys {missing}")
    keys = [e for e in trust["keys"] if e["key_id"] in used]
    out.mkdir(parents=True, exist_ok=True)
    for name in (META, ENTRIES, CHECKPOINTS):
        (out / name).write_bytes((directory / name).read_bytes())
    doc = {"schema_version": "1", "keys": sorted(keys, key=lambda e: e["key_id"])}
    (out / TRUST).write_bytes(canonicalize(doc) + b"\n")
    return len(keys)


def verify_directory(directory: Path, trust: Mapping[str, Any], limits: Limits) -> dict[str, Any]:
    """Verify a log directory (or an export) against the keys of a trust file."""
    from orthrus.tlog.verify import verify

    meta = read_meta(directory, limits)
    return verify(
        meta["log_id"],
        list(lines(directory / ENTRIES, limits)),
        list(lines(directory / CHECKPOINTS, limits)),
        parse_trust(trust),
        limits,
    )
