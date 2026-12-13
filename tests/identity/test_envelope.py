"""DSSE envelope and in-toto Statement (ADR-0025 O2)."""

from __future__ import annotations

import base64
import hashlib
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.identity.envelope import (
    PAYLOAD_TYPE,
    PREDICATE_TYPE,
    STATEMENT_TYPE,
    b64,
    pae,
    sign,
    subject_digest,
)
from orthrus.report.canonical_json import canonicalize
from tests.identity.helpers import kid

MANIFEST = {
    "agent_id": "urn:orthrus:agent:static:0123456789abcdef",
    "config_digests": [{"file": "a.py", "sha256": "0" * 64}],
}


def test_pae_matches_the_dsse_test_vector() -> None:
    """protocol.md: PAE("http://example.com/HelloWorld", "hello world")."""
    got = pae("http://example.com/HelloWorld", b"hello world")
    assert got == b"DSSEv1 29 http://example.com/HelloWorld 11 hello world"


def test_pae_lengths_count_bytes_not_characters() -> None:
    assert pae("é", "é".encode()) == b"DSSEv1 2 \xc3\xa9 2 \xc3\xa9"


def test_the_payload_is_a_jcs_in_toto_statement_over_the_manifest() -> None:
    env = sign(MANIFEST, Ed25519PrivateKey.generate())
    assert env["payloadType"] == PAYLOAD_TYPE == "application/vnd.in-toto+json"
    payload = base64.b64decode(env["payload"])
    stmt = json.loads(payload)
    assert payload == canonicalize(stmt)
    assert stmt["_type"] == STATEMENT_TYPE == "https://in-toto.io/Statement/v1"
    assert stmt["predicateType"] == PREDICATE_TYPE
    assert stmt["predicate"] == MANIFEST
    digest = hashlib.sha256(canonicalize(MANIFEST["config_digests"])).hexdigest()
    assert subject_digest(MANIFEST) == digest
    assert stmt["subject"] == [{"name": MANIFEST["agent_id"], "digest": {"sha256": digest}}]


def test_the_signature_covers_the_pae_and_the_keyid_is_the_public_key_hash() -> None:
    key = Ed25519PrivateKey.generate()
    env = sign(MANIFEST, key)
    sig = base64.b64decode(env["signatures"][0]["sig"])
    key.public_key().verify(sig, pae(PAYLOAD_TYPE, base64.b64decode(env["payload"])))
    assert env["signatures"][0]["keyid"] == kid(key)


def test_signing_is_deterministic_for_a_key() -> None:
    """RFC 8032 §8.2: Ed25519 signatures are deterministic, so envelopes are byte-identical."""
    key = Ed25519PrivateKey.generate()
    assert canonicalize(sign(MANIFEST, key)) == canonicalize(sign(MANIFEST, key))


def test_base64_accepts_standard_and_url_safe_and_rejects_junk() -> None:
    raw = bytes(range(250, 256)) * 3
    assert b64(base64.b64encode(raw).decode()) == raw
    assert b64(base64.urlsafe_b64encode(raw).decode().rstrip("=")) == raw
    for junk in ("not*base64", "@@@@"):
        with pytest.raises(ValueError):
            b64(junk)
