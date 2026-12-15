"""`orthrus cutoff`: plan, apply and revert for MCP server entries (ADR-0030 O3 to O5).

Deny by default (§0.10): ``apply`` and ``revert`` touch a file only if the allowlist names it,
both paths resolve inside the root, and they are the same file on disk. Every change is backed up
byte for byte first and recorded in a tamper-evident log.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orthrus.discover.static.mcp import ClientSpec, strip_jsonc
from orthrus.errors import PathEscape, UsageError
from orthrus.safety.limits import Limits, check_file_size, load_json
from orthrus.safety.paths import resolve_within

WILDCARDS = ("*", "?", "[")


@dataclass(frozen=True)
class Allowlist:
    files: tuple[str, ...]

    @classmethod
    def from_doc(cls, doc: Mapping[str, Any]) -> Allowlist:
        files = tuple(str(f) for f in doc.get("files", []))
        if any(w in f for f in files for w in WILDCARDS):
            raise UsageError("allowlist entries must be exact paths: wildcards are not allowed")
        return cls(files)


def allowed(root: Path, allow: Allowlist, relpath: str) -> Path:
    """The resolved target if ``relpath`` is allowlisted; raise otherwise (S2, M02, M03)."""
    if not allow.files:
        raise UsageError("the allowlist names no files: nothing may be changed")
    target = resolve_within(root, relpath)
    if (root / relpath).is_symlink() or not target.is_file():
        raise PathEscape(f"{relpath!r} is not a regular file inside the root")
    for entry in allow.files:
        try:
            listed = resolve_within(root, entry)
        except PathEscape:
            continue
        if (root / entry).is_symlink():
            continue  # list the real file, not a link to it
        if listed.is_file() and listed.samefile(target):
            return target
    raise UsageError(f"{relpath!r} is not in the allowlist")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Edit:
    file: str  # root-relative
    server: str
    operation: str  # set_disabled | remove_entry | none (already cut off)
    before: bytes
    after: bytes


def _spec_for(relpath: str, specs: Sequence[ClientSpec]) -> ClientSpec:
    spec = next((s for s in specs if s.matches(relpath)), None)
    if spec is None:
        raise UsageError(f"{relpath!r} is not a known MCP client configuration file")
    return spec


def _toml_dump(data: Mapping[str, Any]) -> str:
    """A minimal TOML writer for MCP client files: tables of scalars and arrays of scalars."""

    def scalar(v: Any) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, int):
            return str(v)
        if isinstance(v, str):
            return json.dumps(v, ensure_ascii=False)
        if isinstance(v, list) and all(not isinstance(x, (dict, list)) for x in v):
            return "[" + ", ".join(scalar(x) for x in v) + "]"
        raise UsageError("this TOML file holds values cut-off cannot rewrite; edit it by hand")

    lines: list[str] = []

    def table(prefix: str, d: Mapping[str, Any]) -> None:
        plain = {k: v for k, v in d.items() if not isinstance(v, dict)}
        nested = {k: v for k, v in d.items() if isinstance(v, dict)}
        if prefix and (plain or not nested):
            lines.append(f"[{prefix}]")
        for k, v in plain.items():
            lines.append(f"{json.dumps(k)} = {scalar(v)}")
        if plain:
            lines.append("")
        for k, v in nested.items():
            table(f"{prefix}.{json.dumps(k)}" if prefix else json.dumps(k), v)

    table("", data)
    return "\n".join(lines).rstrip("\n") + "\n"


def plan_edit(
    path: Path, relpath: str, server: str, specs: Sequence[ClientSpec], limits: Limits
) -> Edit:
    """What apply would write. Never prints a value from the file."""
    spec = _spec_for(relpath, specs)
    before = path.read_bytes()
    check_file_size(len(before), limits)
    text = before.decode("utf-8-sig")
    data: Any
    if spec.format == "toml":
        data = tomllib.loads(text)
    else:
        data = load_json(strip_jsonc(text).encode("utf-8"), limits)
    servers = data.get(spec.servers_key) if isinstance(data, dict) else None
    if not isinstance(servers, dict) or server not in servers:
        return Edit(relpath, server, "none", before, before)  # absent: already cut off
    entry = servers[server]
    if spec.disabled_field is not None:
        if isinstance(entry, dict) and entry.get(spec.disabled_field) == spec.disabled_value:
            return Edit(relpath, server, "none", before, before)
        if isinstance(entry, dict):
            entry[spec.disabled_field] = spec.disabled_value
        operation = "set_disabled"
    else:
        del servers[server]
        operation = "remove_entry"
    if spec.format == "toml":
        after = _toml_dump(data).encode("utf-8")
    else:
        after = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return Edit(relpath, server, operation, before, after)


def backup(out: Path, data: bytes) -> Path:
    """Copy ``data`` to ``<out>/backups/<sha256>.bak`` and check the copy (ADR-0030 O5)."""
    folder = out / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{sha256(data)}.bak"
    if not path.exists():
        path.write_bytes(data)
    if sha256(path.read_bytes()) != sha256(data):
        raise UsageError(f"backup {path.name} does not match the original: refusing to edit")
    return path


def write_atomic(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".orthrus-cutoff-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def log_record(agent_id: str, edit: Edit, operation: str, after: bytes) -> dict[str, Any]:
    return {
        "agent_id": agent_id,
        "action": "file_write",
        "target": edit.file,
        "attrs": {
            "operation": operation,
            "server": edit.server,
            "edit": edit.operation,
            "before_sha256": sha256(edit.before),
            "after_sha256": sha256(after),
        },
    }


def last_apply(
    entry_lines: Sequence[bytes], relpath: str, limits: Limits
) -> Mapping[str, Any] | None:
    """The last ``cutoff_apply`` entry for ``relpath`` that changed the file, if any.

    An apply that found the entry already cut off changed nothing (before = after), so revert
    skips it and restores what the last real change replaced."""
    found = None
    for line in entry_lines:
        if not line.strip():
            continue
        e = load_json(line, limits)
        attrs = e.get("attrs", {}) if isinstance(e, dict) else {}
        if (
            e.get("target") == relpath
            and attrs.get("operation") == "cutoff_apply"
            and attrs.get("before_sha256") != attrs.get("after_sha256")
        ):
            found = e
    return found


def read_backup(out: Path, digest: str) -> bytes:
    """The backup whose SHA-256 is ``digest``; refuse if it is missing or altered."""
    path = out / "backups" / f"{digest}.bak"
    data = path.read_bytes() if path.is_file() else b""
    if sha256(data) != digest:
        raise UsageError(f"backup {digest[:12]} is missing or altered; refusing to revert")
    return data
