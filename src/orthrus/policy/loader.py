"""Load and validate policy files. Any problem raises PolicyError and the tool refuses to run.

Two independent checks run on every file (ADR-0006 O1):

1. the file's own JSON Schema, found by path convention (ADR-0006 O2);
2. a generic envelope check: ``policy_version`` present and well-formed, ``entries`` a
   non-empty list, every entry has a unique ``id`` and a well-formed ``source``.

The second check means a carelessly written schema cannot drop the source requirement.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from orthrus.errors import OrthrusError, PolicyError
from orthrus.safety.limits import BOOTSTRAP, Limits, load_json, load_yaml
from orthrus.safety.validators import local_validator

_VERSION_RE = re.compile(r"^[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]+$")
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_ADR_RE = re.compile(r"^ADR-[0-9]{4}$")


@dataclass(frozen=True)
class PolicyFile:
    relpath: str
    version: str
    data: Mapping[str, Any]

    @property
    def entries(self) -> list[Mapping[str, Any]]:
        return list(self.data["entries"])


@dataclass(frozen=True)
class PolicySet:
    root: Path
    files: Mapping[str, PolicyFile]

    def versions(self) -> dict[str, str]:
        return {k: self.files[k].version for k in sorted(self.files)}

    def get(self, relpath: str) -> PolicyFile:
        try:
            return self.files[relpath]
        except KeyError:
            raise PolicyError(f"required policy file {relpath} is missing") from None

    def limits(self) -> Limits:
        try:
            return Limits.from_entries(self.get("limits.yaml").entries)
        except ValueError as exc:
            raise PolicyError(str(exc)) from exc


def schema_path_for(policy_dir: Path, relpath: str) -> Path:
    """``surfaces/mcp_clients.yaml`` -> ``schema/surfaces.mcp_clients.schema.json``."""
    stem = relpath.rsplit(".", 1)[0].replace("/", ".")
    return policy_dir / "schema" / f"{stem}.schema.json"


def check_source(source: Any, where: str) -> None:
    if not isinstance(source, Mapping):
        raise PolicyError(f"{where}: source must be a mapping")
    if set(source) == {"adr"}:
        if not isinstance(source["adr"], str) or not _ADR_RE.match(source["adr"]):
            raise PolicyError(f"{where}: source.adr must look like ADR-NNNN")
        return
    if set(source) == {"url", "accessed"}:
        url, accessed = source["url"], source["accessed"]
        if not isinstance(url, str) or not url.startswith("https://"):
            raise PolicyError(f"{where}: source.url must be an https URL")
        if not isinstance(accessed, str) or not _DATE_RE.match(accessed):
            raise PolicyError(f"{where}: source.accessed must be YYYY-MM-DD")
        return
    raise PolicyError(f"{where}: source must be {{adr}} or {{url, accessed}}")


def check_envelope(data: Any, relpath: str) -> None:
    if not isinstance(data, Mapping):
        raise PolicyError(f"{relpath}: top level must be a mapping")
    version = data.get("policy_version")
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        raise PolicyError(f"{relpath}: policy_version must look like YYYY.MM.DD-N")
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        raise PolicyError(f"{relpath}: entries must be a non-empty list")
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        where = f"{relpath}: entries[{i}]"
        if not isinstance(entry, Mapping):
            raise PolicyError(f"{where} must be a mapping")
        entry_id = entry.get("id")
        if not isinstance(entry_id, str) or not entry_id:
            raise PolicyError(f"{where} has no id")
        if entry_id in seen:
            raise PolicyError(f"{where}: duplicate id {entry_id!r}")
        seen.add(entry_id)
        if "source" not in entry:
            raise PolicyError(f"{where} ({entry_id}) has no source")
        check_source(entry["source"], f"{where} ({entry_id})")


def _validate_schema(data: Any, schema_file: Path, relpath: str) -> None:
    if not schema_file.is_file():
        raise PolicyError(f"{relpath}: no schema at {schema_file.name}")
    schema = load_json(schema_file.read_bytes(), BOOTSTRAP)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise PolicyError(f"{schema_file.name} is not a valid JSON Schema: {exc.message}") from exc
    validator = local_validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        loc = "/".join(str(p) for p in first.absolute_path) or "(root)"
        raise PolicyError(f"{relpath}: schema violation at {loc}: {first.message}")


def load_policy_file(policy_dir: Path, relpath: str) -> PolicyFile:
    path = policy_dir / relpath
    try:
        data = load_yaml(path.read_bytes(), BOOTSTRAP)
    except PolicyError:
        raise
    except OrthrusError as exc:
        raise PolicyError(f"{relpath}: {exc}") from exc
    except OSError as exc:
        raise PolicyError(f"{relpath}: cannot read: {exc}") from exc
    try:
        _validate_schema(data, schema_path_for(policy_dir, relpath), relpath)
    except PolicyError:
        raise
    except OrthrusError as exc:
        raise PolicyError(f"{relpath}: schema file: {exc}") from exc
    check_envelope(data, relpath)
    return PolicyFile(relpath=relpath, version=str(data["policy_version"]), data=data)


def load_policy(policy_dir: Path) -> PolicySet:
    """Load every ``*.yaml``/``*.yml`` under ``policy_dir`` (except ``schema/``). Fail closed."""
    if not policy_dir.is_dir():
        raise PolicyError(f"policy directory not found: {policy_dir}")
    relpaths = sorted(
        p.relative_to(policy_dir).as_posix()
        for p in policy_dir.rglob("*")
        if p.suffix in {".yaml", ".yml"}
        and p.is_file()
        and p.relative_to(policy_dir).parts[0] != "schema"
    )
    if not relpaths:
        raise PolicyError(f"no policy files in {policy_dir}")
    files = {rel: load_policy_file(policy_dir, rel) for rel in relpaths}
    policy = PolicySet(root=policy_dir, files=files)
    policy.limits()  # limits.yaml is mandatory and complete
    return policy
