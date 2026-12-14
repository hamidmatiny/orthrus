"""Writing and verifying a tamper-evident log (ADR-0028)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.errors import LimitExceeded, UsageError
from orthrus.tlog import log
from orthrus.tlog.chain import checkpoint_message, genesis
from orthrus.tlog.verify import verify
from tests.tlog.helpers import (
    LOG_ID,
    clock,
    key,
    limits,
    make_log,
    read_lines,
    record,
    trust_doc,
    trusted,
)


def _entries(d: Path) -> list[dict]:
    return [json.loads(x) for x in read_lines(d)[0]]


def _cps(d: Path) -> list[dict]:
    return [json.loads(x) for x in read_lines(d)[1]]


def test_known_answer_genesis_and_checkpoint_message() -> None:
    assert genesis("x") == hashlib.sha256(b"orthrus-tlog-v1\x00x").digest()
    assert checkpoint_message("x", 7, "ab") == b"orthrus-checkpoint-v1\nx\n7\nab"


def test_append_sets_seq_prev_and_ts_from_the_injected_clock(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 3)
    entries = _entries(d)
    assert [e["seq"] for e in entries] == [1, 2, 3]
    assert entries[0]["prev"] == genesis(LOG_ID).hex()
    assert [e["ts"] for e in entries] == [
        "2026-12-14T09:00:00Z",
        "2026-12-14T09:00:01Z",
        "2026-12-14T09:00:02Z",
    ]
    # Each line is the entry's canonical JSON.
    assert (d / log.ENTRIES).read_bytes().splitlines()[1] == json.dumps(
        entries[1], sort_keys=True, separators=(",", ":")
    ).encode()


def test_appending_continues_the_chain(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 2)
    log.append(d, [record(9)], clock(), limits())
    assert [e["seq"] for e in _entries(d)] == [1, 2, 3]
    assert verify(LOG_ID, *read_lines(d), trusted(), limits())["failure"] is None


def test_checkpoints_every_n_entries(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 7, every=3)
    assert [c["n"] for c in _cps(d)] == [3, 6]
    result = verify(LOG_ID, *read_lines(d), trusted(), limits())
    assert (result["result"], result["verified_through"], result["checkpoints"]) == ("ok", 6, 2)


def test_checkpoints_every_t_seconds(tmp_path: Path) -> None:
    log.init_log(tmp_path / "log", LOG_ID)
    log.append(
        tmp_path / "log", [record(i) for i in range(6)], clock(10), limits(), key(),
        every_seconds=25,
    )  # fmt: skip
    # Entries at 0, 10, 20, 30, 40, 50 s: the timer starts at the first entry.
    assert [c["n"] for c in _cps(tmp_path / "log")] == [4]


def test_no_key_means_no_checkpoints(tmp_path: Path) -> None:
    log.init_log(tmp_path / "log", LOG_ID)
    log.append(tmp_path / "log", [record(1)], clock(), limits(), None, every=1)
    assert _cps(tmp_path / "log") == []
    result = verify(LOG_ID, *read_lines(tmp_path / "log"), trusted(), limits())
    assert (result["result"], result["verified_through"]) == ("ok", 0)


def test_explicit_checkpoint_and_empty_log_refused(tmp_path: Path) -> None:
    log.init_log(tmp_path / "log", LOG_ID)
    with pytest.raises(UsageError, match="empty log"):
        log.checkpoint(tmp_path / "log", key(), clock(), limits())
    log.append(tmp_path / "log", [record(1), record(2)], clock(), limits())
    assert log.checkpoint(tmp_path / "log", key(), clock(), limits()) == 2


@pytest.mark.parametrize(
    ("rec", "match"),
    [
        ({**record(1), "seq": 5}, "unexpected fields"),
        ({**record(1), "action": "delete_db"}, "invalid at action"),
        ({**record(1), "attrs": {"x": 1.5}}, "invalid at attrs/x"),
        ({**record(1), "attrs": {"bad key": "v"}}, "invalid at attrs"),
        ({**record(1), "attrs": {"big": 2**60}}, "invalid at attrs/big"),
        ({**record(1), "target": ""}, "invalid at target"),
    ],
    ids=["caller-seq", "action", "float", "key", "big-int", "empty-target"],
)
def test_invalid_records_are_refused_without_quoting_values(rec: dict, match: str) -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / "log"
        log.init_log(d, LOG_ID)
        with pytest.raises(UsageError, match=match) as info:
            log.append(d, [rec], clock(), limits())
        assert "delete_db" not in str(info.value)
        assert read_lines(d)[0] == []


def test_an_entry_over_the_line_limit_is_refused(tmp_path: Path) -> None:
    log.init_log(tmp_path / "log", LOG_ID)
    # Schema-valid (no field over its own cap), but the canonical line is over the limit.
    n = limits().max_log_line_bytes // 1000 + 1
    big = {**record(1), "attrs": {"x": ["y" * 1000] * n}}
    with pytest.raises(LimitExceeded):
        log.append(tmp_path / "log", [big], clock(), limits())


def test_a_naive_clock_is_refused(tmp_path: Path) -> None:
    log.init_log(tmp_path / "log", LOG_ID)
    with pytest.raises(UsageError, match="timezone-aware"):
        log.append(tmp_path / "log", [record(1)], lambda: dt.datetime(2026, 1, 1), limits())


def test_init_refuses_a_non_empty_directory_and_a_bad_log_id(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "f").write_text("x")
    with pytest.raises(UsageError, match="non-empty"):
        log.init_log(tmp_path / "x", LOG_ID)
    with pytest.raises(Exception, match="log_id"):
        log.init_log(tmp_path / "y", "has\nnewline")


def test_reading_a_line_over_the_limit_raises(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 1)
    (d / log.ENTRIES).write_bytes(b"x" * (limits().max_log_line_bytes + 5) + b"\n")
    with pytest.raises(LimitExceeded):
        log.verify_directory(d, trust_doc(), limits())


# ---------------------------------------------------------------- verify edge cases
def test_an_untrusted_key_and_another_log_are_bad_signatures(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 4, every=2)
    other = Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))
    result = log.verify_directory(d, trust_doc(other), limits())
    assert result["failure"] == {"class": "bad_signature", "index": 2}
    entries, cps = read_lines(d)
    assert verify("example.org/other", entries, cps, trusted(), limits())["failure"]["class"] in (
        "edit",
        "bad_signature",
    )
    moved = [json.dumps({**json.loads(c), "log_id": "other"}).encode() for c in cps]
    assert verify(LOG_ID, entries, moved, trusted(), limits())["failure"] == {
        "class": "bad_signature",
        "index": 2,
    }


def test_unreadable_lines(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 4, every=2)
    entries, cps = read_lines(d)
    assert verify(LOG_ID, [entries[0], b"{not json", *entries[2:]], cps, trusted(), limits())[
        "failure"
    ] == {"class": "edit", "index": 2}
    assert verify(LOG_ID, entries, [b"[]", *cps], trusted(), limits())["failure"] == {
        "class": "bad_signature",
        "index": 0,
    }


def test_an_edit_after_the_last_checkpoint_is_not_detected(tmp_path: Path) -> None:
    """The documented limit (ADR-0028 Consequences): the tail is protected only by checkpoints."""
    d = make_log(tmp_path / "log", 4, every=3)
    entries, cps = read_lines(d)
    last = json.loads(entries[-1])
    last["target"] = "rewritten"
    entries[-1] = json.dumps(last, sort_keys=True, separators=(",", ":")).encode()
    assert verify(LOG_ID, entries, cps, trusted(), limits())["result"] == "ok"
    assert verify(LOG_ID, entries[:3], cps, trusted(), limits())["result"] == "ok"


# ---------------------------------------------------------------- export
def test_export_copies_the_log_and_the_signing_keys(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 5, every=2)
    extra = trust_doc(Ed25519PrivateKey.from_private_bytes(bytes(range(2, 34))))["keys"]
    trust = {**trust_doc(), "keys": [*trust_doc()["keys"], *extra]}
    assert log.export(d, tmp_path / "out", trust, limits()) == 1
    for name in (log.META, log.ENTRIES, log.CHECKPOINTS):
        assert (tmp_path / "out" / name).read_bytes() == (d / name).read_bytes()
    exported = json.loads((tmp_path / "out" / log.TRUST).read_text())
    assert [k["key_id"] for k in exported["keys"]] == [trust_doc()["keys"][0]["key_id"]]
    assert log.verify_directory(tmp_path / "out", exported, limits())["result"] == "ok"
    with pytest.raises(UsageError, match="non-empty"):
        log.export(d, tmp_path / "out", trust, limits())


def test_export_needs_every_checkpoint_key(tmp_path: Path) -> None:
    d = make_log(tmp_path / "log", 2, every=1)
    other = trust_doc(Ed25519PrivateKey.from_private_bytes(bytes(range(3, 35))))
    with pytest.raises(UsageError, match="no entry for checkpoint keys"):
        log.export(d, tmp_path / "out", other, limits())
