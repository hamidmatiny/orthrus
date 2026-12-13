"""DSSE envelope around an in-toto Statement v1 whose predicate is a manifest (ADR-0025 O2, O3).

The signature covers ``PAE(payloadType, payload)``; ``keyid`` is an unauthenticated hint that only
selects which trusted key to try. One valid signature from a trusted key, within its validity
window on ``--as-of``, makes the envelope good (t = 1).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from collections.abc import Mapping
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.identity.keys import TrustedKey, key_id
from orthrus.report.canonical_json import canonicalize

PAYLOAD_TYPE = "application/vnd.in-toto+json"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "https://github.com/hamidmatiny/orthrus/schemas/manifest-v1.schema.json"


def pae(payload_type: str, payload: bytes) -> bytes:
    """DSSE v1 pre-authentication encoding; lengths are ASCII decimal byte counts."""
    t = payload_type.encode("utf-8")
    return b"DSSEv1 %d %s %d %s" % (len(t), t, len(payload), payload)


def subject_digest(manifest: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonicalize(manifest["config_digests"])).hexdigest()


def statement(manifest: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "_type": STATEMENT_TYPE,
        "subject": [{"name": manifest["agent_id"], "digest": {"sha256": subject_digest(manifest)}}],
        "predicateType": PREDICATE_TYPE,
        "predicate": dict(manifest),
    }


def sign(manifest: Mapping[str, Any], key: Ed25519PrivateKey) -> dict[str, Any]:
    payload = canonicalize(statement(manifest))
    sig = key.sign(pae(PAYLOAD_TYPE, payload))
    return {
        "payloadType": PAYLOAD_TYPE,
        "payload": base64.b64encode(payload).decode("ascii"),
        "signatures": [
            {"keyid": key_id(key.public_key()), "sig": base64.b64encode(sig).decode("ascii")}
        ],
    }


def b64(value: str) -> bytes:
    """Standard or URL-safe base64, as DSSE allows; raises ValueError."""
    try:
        if "-" in value or "_" in value:
            return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        return base64.b64decode(value + "=" * (-len(value) % 4), validate=True)
    except binascii.Error as exc:
        raise ValueError("invalid base64") from exc


def check_signatures(
    envelope: Mapping[str, Any], payload: bytes, trusted: Mapping[str, TrustedKey], as_of: str
) -> tuple[str | None, list[str]]:
    """(key ID that verified, or None; the failure codes seen, sorted and de-duplicated).

    Every trusted key is tried against every signature, so a wrong or missing ``keyid`` hint
    cannot make a good signature fail, and a hint naming a trusted key cannot make a bad one pass.
    """
    message = pae(envelope["payloadType"], payload)
    codes: set[str] = set()
    for entry in envelope["signatures"]:
        try:
            sig = b64(entry["sig"])
        except ValueError:
            codes.add("signature_invalid")
            continue
        verified_by = None
        for kid in sorted(trusted):
            try:
                trusted[kid].public_key.verify(sig, message)
            except InvalidSignature:
                continue
            verified_by = kid
            break
        if verified_by is None:
            hint = entry.get("keyid", "")
            codes.add("signature_invalid" if hint in trusted else "key_unknown")
            continue
        window = trusted[verified_by].window(as_of)
        if window is None:
            return verified_by, []
        codes.add(window)
    return None, sorted(codes)
