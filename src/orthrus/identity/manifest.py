"""Agent manifests: build from a scan, and verify a signed one against what is deployed (ADR-0025).

``verify`` needs two independent signals: a trusted signature over the manifest, and today's
scan agreeing with every field it can observe. A field the scanner cannot observe yet (an owner
it cannot resolve, a model it cannot see, permissions before risk classification) is reported as
``unobserved``; it never counts as a mismatch and never as a match.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jsonschema
from referencing import Registry, Resource

from orthrus import __version__
from orthrus.discover.static.scan import ScanResult, build_inventory, to_agent
from orthrus.errors import CanonicalJSONError, ParseError, UsageError
from orthrus.identity.envelope import (
    PAYLOAD_TYPE,
    b64,
    check_signatures,
    statement,
)
from orthrus.identity.keys import TrustedKey
from orthrus.policy.loader import PolicySet
from orthrus.report.canonical_json import canonicalize
from orthrus.safety.limits import Limits, check_file_size, load_json
from orthrus.safety.validators import local_validator

JSON = dict[str, Any]
FIELDS = ("kind", "name", "owner", "model", "tools", "permissions", "config_digests")


class SchemaInvalid(UsageError):
    """A manifest, trust file or result does not match its schema."""


def _validator(
    schemas: Path, name: str, defs: str | None = None
) -> jsonschema.Draft202012Validator:
    schema = json.loads((schemas / name).read_text(encoding="utf-8"))
    if defs is None:
        return local_validator(schema)
    registry: Registry = Registry().with_resource(schema["$id"], Resource.from_contents(schema))
    return local_validator({"$ref": f"{schema['$id']}#/$defs/{defs}"}, registry=registry)


def validate(doc: Any, schemas: Path, name: str, defs: str | None = None) -> None:
    errors = sorted(_validator(schemas, name, defs).iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        e = errors[0]
        where = "/".join(str(p) for p in e.absolute_path) or "(root)"
        # Fixed text plus the JSON path only: validator messages can quote input values (S1).
        raise SchemaInvalid(f"{name}: invalid at {where} ({e.validator})")


def read_json_file(path: Path, limits: Limits) -> Any:
    if not path.is_file():
        raise UsageError(f"not a file: {path}")
    check_file_size(path.stat().st_size, limits)
    with path.open("rb") as fh:
        return load_json(fh.read(limits.max_file_bytes + 1), limits)


# ------------------------------------------------------------------- observed state


def observed_agents(
    result: ScanResult, policy: PolicySet, repo: str, as_of: str
) -> dict[str, JSON]:
    """Every agent the scan found, as manifest-shaped dicts keyed by agent ID."""
    digests: dict[str, set[tuple[str, str]]] = {}
    for f in result.findings:
        digests.setdefault(to_agent(f, repo).id, set()).add((f.file, f.config_sha256))
    inv = build_inventory(result, policy, repo, as_of)
    out: dict[str, JSON] = {}
    for a in inv.agents:
        d = a.to_dict()
        out[a.id] = {
            "schema_version": "1",
            "agent_id": a.id,
            "name": d["name"],
            "kind": d["kind"],
            "owner": d["owner"]["value"],
            "model": dict(d["model"]),
            "tools": [
                {
                    "name": t["name"],
                    "source": t["source"],
                    "permissions": sorted({p["class"] for p in t["permission_classes"]}),
                }
                for t in d["tools"]
            ],
            "config_digests": [
                {"file": file, "sha256": sha} for file, sha in sorted(digests.get(a.id, ()))
            ],
            "made_with": {
                "tool_version": __version__,
                "as_of": as_of,
                "policy_versions": dict(policy.versions()),
            },
            "_owner_resolved": d["owner"]["source"] != "none",
        }
    return out


def manifest_of(observed: Mapping[str, Any]) -> JSON:
    """An unsigned manifest pre-filled from what was observed; the owner edits it before signing."""
    return {k: v for k, v in observed.items() if not k.startswith("_")}


def file_name(agent_id: str) -> str:
    """``urn:orthrus:agent:static:0123…`` → ``static-0123….manifest.json``."""
    _, _, _, source, digest = agent_id.split(":")
    return f"{source}-{digest}.manifest.json"


def manifest_bytes(manifest: Mapping[str, Any]) -> bytes:
    return canonicalize(manifest) + b"\n"


# ------------------------------------------------------------------- comparison


def _tools(m: Mapping[str, Any]) -> list[list[str]]:
    return sorted([t["name"], t["source"]] for t in m["tools"])


def _perms(m: Mapping[str, Any]) -> list[list[Any]]:
    return sorted([t["name"], sorted(t["permissions"])] for t in m["tools"])


def _digests(m: Mapping[str, Any]) -> list[list[str]]:
    return sorted([d["file"], d["sha256"]] for d in m["config_digests"])


def compare(declared: Mapping[str, Any], observed: Mapping[str, Any]) -> list[JSON]:
    """One entry per field: ``match``, ``mismatch`` or ``unobserved``."""
    model_seen = observed["model"] != {"provider": "unknown", "model_id": "unknown"}
    perms_seen = any(t["permissions"] for t in observed["tools"])
    pairs: list[tuple[str, Any, Any, bool]] = [
        ("kind", declared["kind"], observed["kind"], True),
        ("name", declared["name"], observed["name"], True),
        ("owner", declared["owner"], observed["owner"], bool(observed.get("_owner_resolved"))),
        ("model", declared["model"], observed["model"], model_seen),
        ("tools", _tools(declared), _tools(observed), True),
        ("permissions", _perms(declared), _perms(observed), perms_seen),
        ("config_digests", _digests(declared), _digests(observed), True),
    ]
    out = []
    for name, want, got, seen in pairs:
        if not seen:
            status = "unobserved"
        elif want == got:
            status = "match"
        else:
            status = "mismatch"
        out.append({"field": name, "status": status, "declared": want, "observed": got})
    return out


# ------------------------------------------------------------------- verify


def open_envelope(envelope: Any, schemas: Path, limits: Limits) -> tuple[bytes, JSON]:
    """(payload bytes, manifest) or raise SchemaInvalid / ValueError for an invalid envelope."""
    validate(envelope, schemas, "dsse-envelope-v1.schema.json")
    if envelope["payloadType"] != PAYLOAD_TYPE:
        raise ValueError("unsupported payloadType")
    payload = b64(envelope["payload"])
    stmt = load_json(payload, limits)
    validate(stmt, schemas, "dsse-envelope-v1.schema.json", "statement")
    manifest = stmt["predicate"]
    validate(manifest, schemas, "manifest-v1.schema.json")
    if canonicalize(stmt) != canonicalize(statement(manifest)):
        # Covers the subject (agent ID and config digest) and any field added to the Statement.
        raise ValueError("statement does not match its manifest")
    return payload, manifest


def verify(
    envelope: Any,
    trusted: Mapping[str, TrustedKey],
    observed: Mapping[str, Mapping[str, Any]],
    as_of: str,
    current_policy: Mapping[str, str],
    schemas: Path,
    limits: Limits,
) -> JSON:
    codes: list[str] = []
    manifest: JSON | None = None
    key_id: str | None = None
    fields: list[JSON] = []
    try:
        payload, manifest = open_envelope(envelope, schemas, limits)
    except (SchemaInvalid, ValueError, ParseError, CanonicalJSONError):
        codes.append("envelope_invalid")
    else:
        key_id, sig_codes = check_signatures(envelope, payload, trusted, as_of)
        codes += sig_codes
        seen = observed.get(manifest["agent_id"])
        if seen is None:
            codes.append("agent_not_found")
        else:
            fields = compare(manifest, seen)
            if any(f["status"] == "mismatch" for f in fields):
                codes.append("field_mismatch")
    result = {
        "schema_version": "1",
        "result": "verified" if not codes and key_id is not None else "failed",
        "codes": sorted(set(codes)),
        "agent_id": manifest["agent_id"] if manifest is not None else None,
        "key_id": key_id,
        "fields": fields,
        "as_of": as_of,
        "policy_versions": {
            "manifest": manifest["made_with"]["policy_versions"] if manifest is not None else None,
            "current": dict(current_policy),
        },
    }
    validate(result, schemas, "verify-v1.schema.json")
    return result
