"""Agent records and the inventory document (schemas/inventory-v1.schema.json).

``to_dict`` always emits collections in the sort order declared in ADR-0006, whatever order
the record was built in, so serialisation is deterministic (BUILD_PROMPT §0.7).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from orthrus.report.canonical_json import canonicalize

JSON = dict[str, Any]


@dataclass(frozen=True)
class StaticLocation:
    file: str
    line_start: int
    line_end: int
    anchor: str

    def sort_key(self) -> tuple[Any, ...]:
        return (0, self.file, self.line_start, self.line_end, self.anchor, "", "")

    def to_dict(self) -> JSON:
        return {
            "file": self.file,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "anchor": self.anchor,
        }


@dataclass(frozen=True)
class RuntimeLocation:
    log_source: str
    first_seen: str
    last_seen: str

    def sort_key(self) -> tuple[Any, ...]:
        return (1, "", 0, 0, "", self.log_source, self.first_seen)

    def to_dict(self) -> JSON:
        return {
            "log_source": self.log_source,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
        }


Location = StaticLocation | RuntimeLocation


def _location_from(d: Mapping[str, Any]) -> Location:
    if "file" in d:
        return StaticLocation(d["file"], int(d["line_start"]), int(d["line_end"]), d["anchor"])
    return RuntimeLocation(d["log_source"], d["first_seen"], d["last_seen"])


@dataclass(frozen=True)
class Framework:
    name: str
    version_constraint: str | None = None

    def to_dict(self) -> JSON:
        return {"name": self.name, "version_constraint": self.version_constraint}


@dataclass(frozen=True)
class Model:
    provider: str = "unknown"
    model_id: str = "unknown"

    def to_dict(self) -> JSON:
        return {"provider": self.provider, "model_id": self.model_id}


@dataclass(frozen=True)
class PermissionClass:
    cls: str  # exec | fs_write | net | secrets | msg | pay | cloud
    evidence: str  # confirmed | possible

    def to_dict(self) -> JSON:
        return {"class": self.cls, "evidence": self.evidence}


@dataclass(frozen=True)
class Tool:
    name: str
    source: str  # mcp_server | function | builtin
    permission_classes: tuple[PermissionClass, ...] = ()

    def to_dict(self) -> JSON:
        perms = sorted(self.permission_classes, key=lambda p: (p.cls, p.evidence))
        return {
            "name": self.name,
            "source": self.source,
            "permission_classes": [p.to_dict() for p in perms],
        }


@dataclass(frozen=True)
class Credential:
    """A reference to a credential by name. Never a value, hash or prefix (BUILD_PROMPT §4)."""

    ref: str
    ref_kind: str  # env | ci_secret | k8s_secret | file | other
    inline_secret_present: bool = False

    def to_dict(self) -> JSON:
        return {
            "ref": self.ref,
            "ref_kind": self.ref_kind,
            "inline_secret_present": self.inline_secret_present,
        }


@dataclass(frozen=True)
class Owner:
    value: str = "unresolved"
    source: str = "none"  # codeowners | label | manifest | none

    def to_dict(self) -> JSON:
        return {"value": self.value, "source": self.source}


@dataclass(frozen=True)
class ManifestRef:
    ref: str
    status: str  # unverified | verified | mismatch | invalid

    def to_dict(self) -> JSON:
        return {"ref": self.ref, "status": self.status}


@dataclass(frozen=True)
class Risk:
    score: str  # fixed 1-dp decimal string, e.g. "42.5"
    band: str  # low | medium | high | critical

    def to_dict(self) -> JSON:
        return {"score": self.score, "band": self.band}


@dataclass(frozen=True)
class Agent:
    id: str
    kind: str
    origin: str
    name: str
    locations: tuple[Location, ...]
    description: str = ""
    framework: Framework | None = None
    model: Model = field(default_factory=Model)
    tools: tuple[Tool, ...] = ()
    credentials: tuple[Credential, ...] = ()
    autonomy: str = "interactive"
    hitl_gates: tuple[str, ...] = ()
    owner: Owner = field(default_factory=Owner)
    manifest: ManifestRef | None = None
    risk: Risk | None = None

    def to_dict(self) -> JSON:
        locations = sorted(self.locations, key=lambda loc: loc.sort_key())
        tools = sorted(self.tools, key=lambda t: (t.name, t.source))
        creds = sorted(self.credentials, key=lambda c: (c.ref, c.ref_kind))
        return {
            "id": self.id,
            "kind": self.kind,
            "origin": self.origin,
            "name": self.name,
            "description": self.description,
            "locations": [loc.to_dict() for loc in locations],
            "framework": self.framework.to_dict() if self.framework else None,
            "model": self.model.to_dict(),
            "tools": [t.to_dict() for t in tools],
            "credentials": [c.to_dict() for c in creds],
            "autonomy": self.autonomy,
            "hitl": {"gates": sorted(self.hitl_gates)},
            "owner": self.owner.to_dict(),
            "manifest": self.manifest.to_dict() if self.manifest else None,
            "risk": self.risk.to_dict() if self.risk else None,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Agent:
        fw = d["framework"]
        man = d["manifest"]
        risk = d["risk"]
        return cls(
            id=d["id"],
            kind=d["kind"],
            origin=d["origin"],
            name=d["name"],
            description=d["description"],
            locations=tuple(_location_from(x) for x in d["locations"]),
            framework=Framework(fw["name"], fw["version_constraint"]) if fw else None,
            model=Model(d["model"]["provider"], d["model"]["model_id"]),
            tools=tuple(
                Tool(
                    t["name"],
                    t["source"],
                    tuple(
                        PermissionClass(p["class"], p["evidence"]) for p in t["permission_classes"]
                    ),
                )
                for t in d["tools"]
            ),
            credentials=tuple(
                Credential(c["ref"], c["ref_kind"], bool(c["inline_secret_present"]))
                for c in d["credentials"]
            ),
            autonomy=d["autonomy"],
            hitl_gates=tuple(d["hitl"]["gates"]),
            owner=Owner(d["owner"]["value"], d["owner"]["source"]),
            manifest=ManifestRef(man["ref"], man["status"]) if man else None,
            risk=Risk(risk["score"], risk["band"]) if risk else None,
        )


@dataclass(frozen=True, order=True)
class Skipped:
    """A file the scan did not read, with a fixed-text reason (ADR-0011). Never file content."""

    path: str
    reason: str

    def to_dict(self) -> JSON:
        return {"path": self.path, "reason": self.reason}


@dataclass(frozen=True)
class Inventory:
    tool_version: str
    as_of: str  # YYYY-MM-DD, supplied by the caller (never read from the clock here)
    policy_versions: Mapping[str, str]
    agents: Sequence[Agent] = ()
    skipped: Sequence[Skipped] = ()

    def __post_init__(self) -> None:
        ids = [a.id for a in self.agents]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate agent ids: {dupes}")

    def to_dict(self) -> JSON:
        return {
            "schema_version": "1",
            "tool_version": self.tool_version,
            "as_of": self.as_of,
            "policy_versions": {k: self.policy_versions[k] for k in sorted(self.policy_versions)},
            "agents": [a.to_dict() for a in sorted(self.agents, key=lambda a: a.id)],
            "skipped": [s.to_dict() for s in sorted(set(self.skipped))],
        }

    def to_canonical_bytes(self) -> bytes:
        return canonicalize(self.to_dict())

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Inventory:
        return cls(
            tool_version=d["tool_version"],
            as_of=d["as_of"],
            policy_versions=dict(d["policy_versions"]),
            agents=tuple(Agent.from_dict(a) for a in d["agents"]),
            skipped=tuple(Skipped(s["path"], s["reason"]) for s in d["skipped"]),
        )
