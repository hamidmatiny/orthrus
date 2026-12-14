"""Verifying a log: the first failing index and its class (BUILD_PROMPT §7, ADR-0028 O5).

Three checks run over the whole log and the finding with the lowest index is reported; on a tie
the class order is reorder, deletion, edit, truncation, bad signature.

- **Sequence:** the first position ``p`` whose ``seq`` is not ``p`` is a reorder if ``seq = p``
  appears later, else a deletion at ``p``. An unreadable line is an edit at its position.
- **Links** over the intact prefix: ``A_0: e_1.prev = hex(h_0)`` and
  ``L_k: hex(H(unhex(e_k.prev) || JCS(e_k))) = e_{k+1}.prev``; for the last entry, the same link
  to a checkpoint's ``head``. At the first failing link ``k``, an edit at ``k + 1`` if the next
  link also fails (its ``prev`` was edited), else an edit at ``k``.
- **Checkpoints:** an untrusted key, a failing signature or another log's ID is a bad signature at
  ``n``; past the last entry, a truncation at the first missing index; a head that differs from
  the recomputed ``hex(h_n)``, an edit at ``n``.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping, Sequence
from typing import Any

from cryptography.exceptions import InvalidSignature

from orthrus.errors import ParseError
from orthrus.identity.keys import TrustedKey
from orthrus.safety.limits import Limits, load_json
from orthrus.tlog.chain import check as check_schema
from orthrus.tlog.chain import checkpoint_message, genesis, link

CLASSES = ("reorder", "deletion", "edit", "truncation", "bad_signature")  # tie order


def _read(line: bytes, limits: Limits, schema: str) -> dict[str, Any] | None:
    try:
        doc = load_json(line, limits)
        check_schema(doc, schema)
    except ParseError:
        return None
    return dict(doc)


def _signed(record: Mapping[str, Any], log_id: str, trusted: Mapping[str, TrustedKey]) -> bool:
    key = trusted.get(record["key_id"])
    if key is None or record["log_id"] != log_id:
        return False
    try:
        sig = base64.b64decode(record["sig"], validate=True)
        key.public_key.verify(sig, checkpoint_message(log_id, record["n"], record["head"]))
    except (InvalidSignature, binascii.Error, ValueError):
        return False
    return True


def verify(
    log_id: str,
    entry_lines: Sequence[bytes],
    checkpoint_lines: Sequence[bytes],
    trusted: Mapping[str, TrustedKey],
    limits: Limits,
) -> dict[str, Any]:
    """The verification result (``tlog-verify-v1``) for one log's lines."""
    found: list[tuple[int, int]] = []  # (index, class rank)

    def fail(index: int, cls: str) -> None:
        found.append((index, CLASSES.index(cls)))

    entries = [_read(x, limits, "tlog-entry-v1.schema.json") for x in entry_lines if x.strip()]
    total = len(entries)
    for pos, e in enumerate(entries, 1):
        if e is None:
            fail(pos, "edit")

    # Sequence: an unreadable line keeps its position.
    seqs = [e["seq"] if e is not None else pos for pos, e in enumerate(entries, 1)]
    intact = total
    for pos, seq in enumerate(seqs, 1):
        if seq != pos:
            fail(pos, "reorder" if pos in seqs[pos:] else "deletion")
            intact = pos - 1
            break

    # Recomputed heads over the readable intact prefix.
    heads = [genesis(log_id)]
    for e in entries[:intact]:
        if e is None:
            break
        heads.append(link(heads[-1], e))
    readable = len(heads) - 1

    # Checkpoints.
    cps = [
        _read(x, limits, "tlog-checkpoint-v1.schema.json") for x in checkpoint_lines if x.strip()
    ]
    head_ok: dict[int, bool] = {}  # the recomputed head matches the checkpoint
    local_ok: dict[int, bool] = {}  # H(unhex(e_n.prev) || JCS(e_n)) matches the checkpoint
    verified_through = 0
    for cp in cps:
        if cp is None:
            fail(0, "bad_signature")
            continue
        n = cp["n"]
        if not _signed(cp, log_id, trusted):
            fail(n, "bad_signature")
        elif n > total:
            fail(total + 1, "truncation")
        elif n <= readable:
            head_ok[n] = cp["head"] == heads[n].hex()
            last = entries[n - 1]
            assert last is not None
            local_ok[n] = link(bytes.fromhex(last["prev"]), last).hex() == cp["head"]
            if head_ok[n]:
                verified_through = max(verified_through, n)
            else:
                fail(n, "edit")

    # Links over the readable prefix.
    def ok(k: int) -> bool | None:
        """Check A_0 (k = 0) or L_k; for the last entry, its checkpoint if there is one."""
        if k == 0:
            first = entries[0]
            return first is not None and bool(first["prev"] == heads[0].hex())
        if k < readable:
            a, b = entries[k - 1], entries[k]
            assert a is not None and b is not None
            return bool(link(bytes.fromhex(a["prev"]), a).hex() == b["prev"])
        return local_ok.get(k)

    for k in range(readable):
        if ok(k) is False:
            fail(1 if k == 0 else k + 1 if ok(k + 1) is False else k, "edit")
            break

    failure = None
    if found:
        index, rank = min(found)
        failure = {"class": CLASSES[rank], "index": index}
    result = {
        "schema_version": "1",
        "log_id": log_id,
        "result": "tampered" if failure else "ok",
        "entries": total,
        "checkpoints": len(cps),
        "verified_through": 0 if failure else verified_through,
        "failure": failure,
    }
    check_schema(result, "tlog-verify-v1.schema.json")
    return result
