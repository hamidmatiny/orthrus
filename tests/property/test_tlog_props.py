"""S3: random logs with one random edit, deletion, swap, truncation or checkpoint tamper before
the last checkpoint; verify reports the right class and index (BUILD_PROMPT §9, ADR-0028 O5).
M04 (the hash link omits prev) and M05 (checkpoint signatures not checked) must be caught here."""

from __future__ import annotations

import base64
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from orthrus.report.canonical_json import canonicalize
from orthrus.tlog.chain import ACTIONS
from orthrus.tlog.verify import verify
from tests.tlog.helpers import LOG_ID, limits, make_log, read_lines, trusted

SETTINGS = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _log(n: int, every: int) -> tuple[list[bytes], list[bytes]]:
    with tempfile.TemporaryDirectory() as d:
        return read_lines(make_log(Path(d) / "log", n, every))


def _check(entries: list[bytes], cps: list[bytes]) -> Any:
    return verify(LOG_ID, entries, cps, trusted(), limits())


def _last_cp(cps: list[bytes]) -> int:
    return max(json.loads(c)["n"] for c in cps)


logs = st.integers(2, 24).flatmap(
    lambda n: st.tuples(st.just(n), st.integers(1, n))  # every <= n: at least one checkpoint
)


@SETTINGS
@given(logs)
def test_an_untouched_log_verifies_through_its_last_checkpoint(log: tuple[int, int]) -> None:
    entries, cps = _log(*log)
    result = _check(entries, cps)
    assert (result["result"], result["failure"]) == ("ok", None)
    assert result["verified_through"] == _last_cp(cps)


def _changed(field: str, entry: dict[str, Any], seed: int) -> Any:
    if field == "prev":
        return hashlib.sha256(entry["prev"].encode() + bytes([seed % 256])).hexdigest()
    if field == "ts":
        return "2030-01-01T00:00:00Z"
    if field == "action":
        return next(a for a in ACTIONS if a != entry["action"])
    if field == "attrs":
        return {"tampered": seed}
    return entry[field] + "-x"


@SETTINGS
@given(logs, st.data())
def test_an_edit_is_reported_at_its_entry(log: tuple[int, int], data: st.DataObject) -> None:
    entries, cps = _log(*log)
    i = data.draw(st.integers(1, _last_cp(cps)), label="index")
    field = data.draw(st.sampled_from(["prev", "ts", "agent_id", "action", "target", "attrs"]))
    entry = json.loads(entries[i - 1])
    entry[field] = _changed(field, entry, i)
    entries[i - 1] = canonicalize(entry)
    assert _check(entries, cps)["failure"] == {"class": "edit", "index": i}


@SETTINGS
@given(logs, st.data())
def test_a_deletion_is_reported_at_the_missing_seq(
    log: tuple[int, int], data: st.DataObject
) -> None:
    entries, cps = _log(*log)
    i = data.draw(st.integers(1, len(entries) - 1), label="index")
    del entries[i - 1]
    assert _check(entries, cps)["failure"] == {"class": "deletion", "index": i}


@SETTINGS
@given(logs, st.data())
def test_a_swap_is_reported_as_a_reorder(log: tuple[int, int], data: st.DataObject) -> None:
    entries, cps = _log(*log)
    i = data.draw(st.integers(1, len(entries) - 1), label="index")
    entries[i - 1], entries[i] = entries[i], entries[i - 1]
    assert _check(entries, cps)["failure"] == {"class": "reorder", "index": i}


@SETTINGS
@given(logs, st.data())
def test_a_cut_before_the_last_checkpoint_is_a_truncation(
    log: tuple[int, int], data: st.DataObject
) -> None:
    entries, cps = _log(*log)
    keep = data.draw(st.integers(0, _last_cp(cps) - 1), label="kept")
    assert _check(entries[:keep], cps)["failure"] == {"class": "truncation", "index": keep + 1}


@SETTINGS
@given(logs, st.data())
def test_a_tampered_checkpoint_is_a_bad_signature(
    log: tuple[int, int], data: st.DataObject
) -> None:
    entries, cps = _log(*log)
    j = data.draw(st.integers(0, len(cps) - 1), label="checkpoint")
    field = data.draw(st.sampled_from(["head", "n", "sig"]))
    cp = json.loads(cps[j])
    if field == "head":
        cp["head"] = hashlib.sha256(cp["head"].encode()).hexdigest()
    elif field == "n":
        cp["n"] = data.draw(st.integers(1, 40).filter(lambda n: n != cp["n"]), label="n")
    else:
        raw = bytearray(base64.b64decode(cp["sig"]))
        raw[data.draw(st.integers(0, 63), label="byte")] ^= 1
        cp["sig"] = base64.b64encode(bytes(raw)).decode()
    cps[j] = canonicalize(cp)
    assert _check(entries, cps)["failure"] == {"class": "bad_signature", "index": cp["n"]}


# ---------------------------------------------------------------- the chain is §7's formula (M04)
@SETTINGS
@given(st.integers(1, 20))
def test_the_chain_is_the_spec_formula(n: int) -> None:
    entries, _cps = _log(n, n)
    h = hashlib.sha256(b"orthrus-tlog-v1\x00" + LOG_ID.encode()).digest()
    for line in entries:
        entry = json.loads(line)
        assert entry["prev"] == h.hex()
        h = hashlib.sha256(h + line).digest()


texts = st.text(st.characters(exclude_categories=("Cs",)), min_size=1, max_size=40)
attr_values = st.one_of(
    texts,
    st.integers(-(2**53) + 1, 2**53 - 1),
    st.booleans(),
    st.none(),
    st.lists(texts, max_size=4),
)
entries_st = st.fixed_dictionaries(
    {
        "seq": st.integers(1, 2**53 - 1),
        "prev": st.text("0123456789abcdef", min_size=64, max_size=64),
        "ts": st.just("2026-12-14T09:00:00Z"),
        "agent_id": texts,
        "action": st.sampled_from(ACTIONS),
        "target": texts,
        "attrs": st.dictionaries(
            st.from_regex(r"\A[A-Za-z0-9_.-]{1,64}\Z"), attr_values, max_size=6
        ),
    }
)


@SETTINGS
@given(entries_st)
def test_jcs_equals_sorted_compact_json_within_the_entry_limits(entry: dict[str, Any]) -> None:
    """ADR-0028 O4: what lets the standalone verifier hash entries with json.dumps."""
    expected = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert canonicalize(entry) == expected.encode("utf-8")
