"""The hash chain and the checkpoint message, exactly as BUILD_PROMPT §7 defines them.

h_0 = SHA-256("orthrus-tlog-v1\\0" || log_id)
h_i = SHA-256(h_{i-1} || JCS(e_i))
checkpoint message = "orthrus-checkpoint-v1\\n" || log_id || "\\n" || n || "\\n" || hex(h_n)
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from functools import cache
from typing import Any

from jsonschema import Draft202012Validator

from orthrus.errors import ParseError
from orthrus.report.canonical_json import canonicalize
from orthrus.resources import schemas_dir
from orthrus.safety.limits import BOOTSTRAP, load_json
from orthrus.safety.validators import local_validator

GENESIS = b"orthrus-tlog-v1\x00"
CHECKPOINT = b"orthrus-checkpoint-v1\n"
ACTIONS = ("tool_call", "outbound", "file_write", "credential_read", "approval")


def genesis(log_id: str) -> bytes:
    return hashlib.sha256(GENESIS + log_id.encode("utf-8")).digest()


def entry_bytes(entry: Mapping[str, Any]) -> bytes:
    """RFC 8785 canonical JSON of one entry: the bytes that are hashed and written."""
    return canonicalize(dict(entry))


def link(prev: bytes, entry: Mapping[str, Any]) -> bytes:
    return hashlib.sha256(prev + entry_bytes(entry)).digest()


def checkpoint_message(log_id: str, n: int, head_hex: str) -> bytes:
    return CHECKPOINT + f"{log_id}\n{n}\n{head_hex}".encode()


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = load_json((schemas_dir() / name).read_bytes(), BOOTSTRAP)
    return local_validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def check(doc: Any, name: str) -> None:
    """Raise ParseError (fixed text, never the value: S1) if ``doc`` does not match ``name``."""
    error = next(iter(sorted(_validator(name).iter_errors(doc), key=lambda e: list(e.path))), None)
    if error is not None:
        where = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise ParseError(f"{name}: invalid at {where} ({error.validator})")
