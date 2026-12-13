"""Local Ed25519 keys and the trust file (ADR-0025 O1, O3, O5). Keys are ephemeral, in tmp_path."""

from __future__ import annotations

import base64
import hashlib
import stat
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.identity.keys import (
    KeyFileError,
    contains_private_key,
    keygen,
    load_private,
    parse_trust,
)
from orthrus.report.canonical_json import canonicalize
from orthrus.safety.limits import BOOTSTRAP, load_json
from tests.identity.helpers import kid, trust_doc

ENV = {"ORTHRUS_TEST_PASS": "correct horse battery staple"}


def _gen(tmp_path: Path, **kw) -> tuple[Path, Path, str]:
    priv, trust = tmp_path / "k.pem", tmp_path / "trust.json"
    key = keygen(priv, trust, "ci", "2026-01-01", "2027-01-01", **kw)
    return priv, trust, key


def test_keygen_writes_a_private_key_readable_only_by_its_owner(tmp_path: Path) -> None:
    priv, trust, key_id = _gen(tmp_path)
    assert stat.S_IMODE(priv.stat().st_mode) == 0o600
    loaded = load_private(priv)
    assert kid(loaded) == key_id
    keys = parse_trust(load_json(trust.read_bytes(), BOOTSTRAP))
    assert list(keys) == [key_id] and keys[key_id].name == "ci"


def test_keygen_never_overwrites(tmp_path: Path) -> None:
    priv, _, _ = _gen(tmp_path)
    before = hashlib.sha256(priv.read_bytes()).hexdigest()
    with pytest.raises(KeyFileError, match="refusing to overwrite"):
        keygen(priv, tmp_path / "t2.json", "ci", "2026-01-01", "2027-01-01")
    assert hashlib.sha256(priv.read_bytes()).hexdigest() == before


def test_keygen_refuses_a_path_inside_a_git_work_tree(tmp_path: Path) -> None:
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "sub").mkdir()
    with pytest.raises(KeyFileError, match="git work tree"):
        keygen(
            tmp_path / "repo" / "sub" / "k.pem",
            tmp_path / "t.json",
            "ci",
            "2026-01-01",
            "2027-01-01",
        )
    assert not (tmp_path / "repo" / "sub" / "k.pem").exists()
    assert not (tmp_path / "t.json").exists()


def test_a_trust_file_may_live_in_a_repository(tmp_path: Path) -> None:
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    keygen(tmp_path / "k.pem", tmp_path / "repo" / "trust.json", "ci", "2026-01-01", "2027-01-01")
    assert (tmp_path / "repo" / "trust.json").exists()


def test_a_passphrase_encrypts_the_private_key(tmp_path: Path) -> None:
    priv, _, key_id = _gen(tmp_path, passphrase_env="ORTHRUS_TEST_PASS", environ=ENV)  # noqa: S106 - a variable name
    # Booleans and hashes only in assertions: a failure message must never quote key material.
    encrypted = b"ENCRYPTED" in priv.read_bytes()
    assert encrypted, "the private key was written unencrypted"
    assert kid(load_private(priv, "ORTHRUS_TEST_PASS", ENV)) == key_id
    with pytest.raises(KeyFileError, match="cannot load private key"):
        load_private(priv, "ORTHRUS_TEST_PASS", {"ORTHRUS_TEST_PASS": "wrong"})
    with pytest.raises(KeyFileError, match="cannot load private key"):
        load_private(priv)


def test_a_missing_passphrase_variable_is_a_usage_error(tmp_path: Path) -> None:
    with pytest.raises(KeyFileError, match="ORTHRUS_NOPE is not set"):
        _gen(tmp_path, passphrase_env="ORTHRUS_NOPE", environ={})  # noqa: S106 - a variable name
    assert not (tmp_path / "k.pem").exists()


def test_a_validity_window_that_ends_before_it_starts_is_refused(tmp_path: Path) -> None:
    with pytest.raises(KeyFileError, match="before"):
        keygen(tmp_path / "k.pem", tmp_path / "t.json", "ci", "2027-01-01", "2026-01-01")


def test_a_non_ed25519_key_is_refused(tmp_path: Path) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    (tmp_path / "ec.pem").write_bytes(pem)
    with pytest.raises(KeyFileError, match="not an Ed25519 private key"):
        load_private(tmp_path / "ec.pem")


def test_a_trust_entry_whose_key_id_does_not_match_its_key_is_refused() -> None:
    a, b = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    doc = trust_doc(a)
    doc["keys"][0]["key_id"] = kid(b)
    with pytest.raises(KeyFileError, match="does not match"):
        parse_trust(doc)


def test_a_key_listed_twice_is_refused() -> None:
    a = Ed25519PrivateKey.generate()
    doc = trust_doc(a, a)
    with pytest.raises(KeyFileError, match="twice"):
        parse_trust(doc)


def test_a_public_key_of_the_wrong_length_is_refused() -> None:
    doc = trust_doc(Ed25519PrivateKey.generate())
    doc["keys"][0]["public_key"] = base64.b64encode(b"\1" * 31).decode()
    with pytest.raises(KeyFileError, match="invalid public key"):
        parse_trust(doc)


def test_the_trust_file_is_canonical_json(tmp_path: Path) -> None:
    _, trust, _ = _gen(tmp_path)
    doc = load_json(trust.read_bytes(), BOOTSTRAP)
    assert trust.read_bytes() == canonicalize(doc) + b"\n"


def test_the_private_key_detector_recognises_every_pem_private_key_form(tmp_path: Path) -> None:
    from cryptography.hazmat.primitives import serialization

    k = Ed25519PrivateKey.generate()
    forms = [
        k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc)
        for enc in (serialization.NoEncryption(), serialization.BestAvailableEncryption(b"pw"))
    ] + [
        k.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        )
    ]
    found = [contains_private_key(b"prefix\n" + pem + b"suffix\n") for pem in forms]
    assert found == [True, True, True]
    public = k.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    assert not contains_private_key(public)
    assert not contains_private_key(b"PRIVATE KEY")
