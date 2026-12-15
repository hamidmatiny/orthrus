"""Cut-off edits, backups and log records (ADR-0030 O3, O5)."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from orthrus.discover.static.mcp import load_clients
from orthrus.errors import UsageError
from orthrus.risk.cutoff import (
    backup,
    last_apply,
    log_record,
    plan_edit,
    read_backup,
    sha256,
    write_atomic,
)
from tests.risk.helpers import policy

JSONC = (
    b'{\n  // keep me\n  "mcpServers": {"fs": {"command": "npx"}, "web": {"url": "https://x"}}\n}\n'
)


def specs():  # type: ignore[no-untyped-def]
    return load_clients(policy())


def _write(tmp: Path, rel: str, data: bytes) -> Path:
    path = tmp / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_cursor_has_no_disable_field_so_the_entry_is_removed(tmp_path: Path) -> None:
    path = _write(tmp_path, ".cursor/mcp.json", JSONC)
    edit = plan_edit(path, ".cursor/mcp.json", "fs", specs(), policy().limits())
    assert edit.operation == "remove_entry"
    assert json.loads(edit.after) == {"mcpServers": {"web": {"url": "https://x"}}}
    assert edit.before == JSONC


def test_a_client_with_a_disable_field_gets_it_set(tmp_path: Path) -> None:
    rel = ".kiro/settings/mcp.json"
    spec = next((s for s in specs() if s.matches(rel)), None)
    assert spec is not None and spec.disabled_field == "disabled"
    path = _write(tmp_path, rel, b'{"mcpServers": {"fs": {"command": "npx"}}}')
    edit = plan_edit(path, rel, "fs", specs(), policy().limits())
    assert edit.operation == "set_disabled"
    assert json.loads(edit.after)["mcpServers"]["fs"] == {"command": "npx", "disabled": True}
    path.write_bytes(edit.after)
    assert plan_edit(path, rel, "fs", specs(), policy().limits()).operation == "none"


def test_codex_toml_is_rewritten_as_toml(tmp_path: Path) -> None:
    text = (
        b'model = "o3"\n\n[mcp_servers.fs]\ncommand = "npx"\nargs = ["-y", "x"]\n\n'
        b'[mcp_servers.web]\nurl = "https://x"\n'
    )
    path = _write(tmp_path, ".codex/config.toml", text)
    edit = plan_edit(path, ".codex/config.toml", "fs", specs(), policy().limits())
    assert edit.operation == "set_disabled"  # Codex documents `enabled = false`
    assert tomllib.loads(edit.after.decode()) == {
        "model": "o3",
        "mcp_servers": {
            "fs": {"command": "npx", "args": ["-y", "x"], "enabled": False},
            "web": {"url": "https://x"},
        },
    }


def test_an_absent_entry_is_already_cut_off(tmp_path: Path) -> None:
    path = _write(tmp_path, ".cursor/mcp.json", b'{"mcpServers": {}}')
    edit = plan_edit(path, ".cursor/mcp.json", "fs", specs(), policy().limits())
    assert (edit.operation, edit.before == edit.after) == ("none", True)


def test_unknown_files_are_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, "notes.json", b"{}")
    with pytest.raises(UsageError, match="not a known MCP client"):
        plan_edit(path, "notes.json", "fs", specs(), policy().limits())


def test_backup_is_content_addressed_and_checked(tmp_path: Path) -> None:
    path = backup(tmp_path, b"original")
    assert path.name == f"{sha256(b'original')}.bak"
    assert read_backup(tmp_path, sha256(b"original")) == b"original"
    path.write_bytes(b"tampered")
    with pytest.raises(UsageError, match="missing or altered"):
        read_backup(tmp_path, sha256(b"original"))
    with pytest.raises(UsageError, match="does not match"):
        backup(tmp_path, b"original")  # an existing, altered backup is not trusted
    with pytest.raises(UsageError, match="missing or altered"):
        read_backup(tmp_path, sha256(b"never written"))


def test_atomic_write_replaces_the_file(tmp_path: Path) -> None:
    path = _write(tmp_path, "f.json", b"old")
    write_atomic(path, b"new")
    assert path.read_bytes() == b"new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.json"]


def test_revert_uses_the_last_apply_that_changed_the_file(tmp_path: Path) -> None:
    from orthrus.risk.cutoff import Edit

    real = Edit("f", "fs", "remove_entry", b"a", b"b")
    noop = Edit("f", "fs", "none", b"b", b"b")
    other = Edit("g", "fs", "remove_entry", b"x", b"y")
    lines = [
        json.dumps(log_record("id", e, "cutoff_apply", e.after)).encode()
        for e in (real, other, noop)
    ]
    found = last_apply(lines, "f", policy().limits())
    assert found is not None
    assert found["attrs"]["before_sha256"] == sha256(b"a")
    assert last_apply(lines, "missing", policy().limits()) is None


def test_log_records_hold_digests_never_contents() -> None:
    from orthrus.risk.cutoff import Edit

    canary = b'{"env": {"KEY": "sk-canary-9f8e7d"}}'
    rec = log_record("id", Edit("f", "fs", "remove_entry", canary, b"{}"), "cutoff_apply", b"{}")
    assert b"sk-canary" not in json.dumps(rec).encode()
    assert rec["attrs"]["before_sha256"] == sha256(canary)
