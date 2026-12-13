"""Configuration-fragment digests for manifests (ADR-0025 O4).

A digest is ``sha256(JCS({"kind", "fragment"}))`` of a fragment with secret values masked:
values under ``env``, ``environment`` and ``headers``, the ``value`` of a Kubernetes env entry,
and the value of any key the scope policy names as a credential become ``"<redacted>"``.
References (``${{ secrets.X }}``, ``${env:X}``, ``$X``) are kept. Non-JSON scalars are turned
into their string form, because JCS refuses floats.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
from collections.abc import Callable, Mapping
from typing import Any

from orthrus.report.canonical_json import canonicalize

REDACTED = "<redacted>"
_SECRET_CONTAINERS = frozenset({"env", "environment", "headers"})
_REF_MARKS = ("${{", "${", "$(", "{{")


def is_reference(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    v = value.strip()
    return v.startswith(_REF_MARKS) or (v.startswith("$") and v[1:].replace("_", "").isalnum())


def _scalar(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.isoformat()
    return str(value)


def _mask(value: Any) -> Any:
    """Inside a secret container: keep structure, names and references; redact every value."""
    if isinstance(value, Mapping):
        return {
            str(k): (_scalar(v) if str(k) == "name" and isinstance(v, str) else _mask(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_mask(v) for v in value]
    if is_reference(value) or value is None or isinstance(value, bool):
        return _scalar(value)
    return REDACTED


def mask(value: Any, is_credential: Callable[[str], bool]) -> Any:
    """A JSON-safe copy of ``value`` with secret values replaced by ``REDACTED``."""
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        is_env_entry = "name" in value and "value" in value
        for k, v in value.items():
            key = str(k)
            scalar = not isinstance(v, (Mapping, list, tuple))
            secret = (is_env_entry and key == "value") or (is_credential(key) and scalar)
            if key in _SECRET_CONTAINERS or secret:
                out[key] = _mask(v)
            else:
                out[key] = mask(v, is_credential)
        return out
    if isinstance(value, (list, tuple)):
        return [mask(v, is_credential) for v in value]
    return _scalar(value)


def span_text(text: str, line_start: int, line_end: int) -> str:
    """Lines ``line_start``..``line_end`` (1-based), line endings and trailing spaces normalised."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(x.rstrip() for x in lines[line_start - 1 : line_end])


def digest(kind: str, fragment: Any, is_credential: Callable[[str], bool]) -> str:
    body = {"kind": kind, "fragment": mask(fragment, is_credential)}
    return hashlib.sha256(canonicalize(body)).hexdigest()
