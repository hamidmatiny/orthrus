"""Local Ed25519 keys and the trust file (ADR-0025 O1, O3, O5).

Private keys are PKCS#8 PEM, created exclusively with mode 0600, optionally encrypted with a
passphrase taken from a named environment variable, and never inside a git work tree. Only keys
listed in an operator-supplied trust file verify; the envelope's ``keyid`` is a hint.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from orthrus.errors import UsageError
from orthrus.report.canonical_json import canonicalize


class KeyFileError(UsageError):
    """A key or trust file cannot be used."""


# Built from parts so this source file is not itself flagged by the check it implements.
_PEM_PRIVATE = re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE " + rb"KEY-----")


def contains_private_key(data: bytes) -> bool:
    """True if ``data`` holds a PEM private-key block of any kind (PKCS#8, encrypted, OpenSSH)."""
    return _PEM_PRIVATE.search(data) is not None


def raw_public(key: Ed25519PublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def key_id(key: Ed25519PublicKey) -> str:
    """SHA-256 of the raw 32-byte public key, hex."""
    return hashlib.sha256(raw_public(key)).hexdigest()


def inside_git_work_tree(path: Path) -> bool:
    return any((p / ".git").exists() for p in path.resolve().parents)


def _passphrase(env_name: str | None, environ: Mapping[str, str]) -> bytes | None:
    if env_name is None:
        return None
    value = environ.get(env_name)
    if not value:
        raise KeyFileError(f"passphrase variable {env_name} is not set or empty")
    return value.encode("utf-8")


def _write_exclusive(path: Path, data: bytes, mode: int) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    except FileExistsError as exc:
        raise KeyFileError(f"refusing to overwrite {path}") from exc
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


@dataclass(frozen=True)
class TrustedKey:
    key_id: str
    name: str
    public_key: Ed25519PublicKey
    not_before: str
    not_after: str

    def window(self, as_of: str) -> str | None:
        """None when valid on ``as_of``; else ``key_not_yet_valid`` or ``key_expired``."""
        if as_of < self.not_before:
            return "key_not_yet_valid"
        if as_of > self.not_after:
            return "key_expired"
        return None


def trust_entry(
    key: Ed25519PublicKey, name: str, not_before: str, not_after: str
) -> dict[str, Any]:
    return {
        "key_id": key_id(key),
        "name": name,
        "public_key": base64.b64encode(raw_public(key)).decode("ascii"),
        "not_before": not_before,
        "not_after": not_after,
    }


def keygen(
    private_path: Path,
    trust_path: Path,
    name: str,
    not_before: str,
    not_after: str,
    passphrase_env: str | None = None,
    environ: Mapping[str, str] = os.environ,
) -> str:
    """Create a key pair; return its key ID. Refuses any path inside a git work tree."""
    if inside_git_work_tree(private_path):
        raise KeyFileError(
            f"refusing to write a private key inside a git work tree: {private_path}"
        )
    if not_after < not_before:
        raise KeyFileError("--not-after is before --not-before")
    secret = _passphrase(passphrase_env, environ)
    key = Ed25519PrivateKey.generate()
    encryption: serialization.KeySerializationEncryption = (
        serialization.BestAvailableEncryption(secret)
        if secret is not None
        else serialization.NoEncryption()
    )
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption
    )
    trust = {
        "schema_version": "1",
        "keys": [trust_entry(key.public_key(), name, not_before, not_after)],
    }
    _write_exclusive(private_path, pem, 0o600)
    _write_exclusive(trust_path, canonicalize(trust) + b"\n", 0o644)
    return key_id(key.public_key())


def load_private(
    path: Path, passphrase_env: str | None = None, environ: Mapping[str, str] = os.environ
) -> Ed25519PrivateKey:
    try:
        key = serialization.load_pem_private_key(
            path.read_bytes(), password=_passphrase(passphrase_env, environ)
        )
    except (ValueError, TypeError) as exc:
        raise KeyFileError(f"cannot load private key {path}: {type(exc).__name__}") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise KeyFileError(f"{path} is not an Ed25519 private key")
    return key


def parse_trust(doc: Mapping[str, Any]) -> dict[str, TrustedKey]:
    """Trusted keys by key ID; each entry's key ID must match its public key."""
    out: dict[str, TrustedKey] = {}
    for e in doc["keys"]:
        try:
            raw = base64.b64decode(e["public_key"], validate=True)
            pub = Ed25519PublicKey.from_public_bytes(raw)
        except (binascii.Error, ValueError) as exc:
            raise KeyFileError(f"trust entry {e['name']!r} has an invalid public key") from exc
        if key_id(pub) != e["key_id"]:
            raise KeyFileError(f"trust entry {e['name']!r}: key_id does not match its public key")
        if e["key_id"] in out:
            raise KeyFileError(f"trust file lists key {e['key_id']} twice")
        out[e["key_id"]] = TrustedKey(e["key_id"], e["name"], pub, e["not_before"], e["not_after"])
    return out
