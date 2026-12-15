"""`orthrus scan --fail-on`, `risk`, `playbook` and `cutoff` (ADR-0029 O7, ADR-0030 O6)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from orthrus import cli, clock
from orthrus.errors import EXIT_CLEAN, EXIT_FINDINGS, EXIT_USAGE
from orthrus.identity.keys import trust_entry

CANARY = "sk-canary-5b1e0d9a7c"
MCP = (
    '{\n  // project servers\n  "mcpServers": {\n'
    '    "fs": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "."],\n'
    f'           "env": {{"API_KEY": "{CANARY}"}}}},\n'
    '    "web": {"url": "https://mcp.example.com/sse"}\n  }\n}\n'
)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(clock, "now_utc", lambda: dt.datetime(2026, 12, 14, 9, tzinfo=dt.UTC))
    root = tmp_path / "repo"
    (root / ".cursor").mkdir(parents=True)
    (root / ".cursor" / "mcp.json").write_text(MCP)
    assert (
        cli.main(["scan", str(root), "--out", str(tmp_path / "out"), "--as-of", "2026-12-14"]) == 0
    )
    return tmp_path


def _inv(base: Path) -> dict:
    return json.loads((base / "out" / "inventory.json").read_text())


def _id(base: Path, name: str) -> str:
    return next(a["id"] for a in _inv(base)["agents"] if a["name"] == name)


def test_scan_scores_every_agent_and_fail_on_is_opt_in(repo: Path) -> None:
    agents = _inv(repo)["agents"]
    assert {a["name"]: a["risk"] for a in agents} == {
        "fs": {"score": "7.8", "band": "low"},  # fs_write confirmed, interactive, unowned
        "web": {"score": "2.0", "band": "low"},  # remote: net possible
    }
    args = ["scan", str(repo / "repo"), "--out", str(repo / "o2"), "--as-of", "2026-12-14"]
    assert cli.main([*args, "--fail-on", "low"]) == EXIT_FINDINGS
    assert cli.main([*args, "--fail-on", "medium"]) == EXIT_CLEAN
    assert cli.main([*args, "--fail-on", "severe"]) == EXIT_USAGE


def test_risk_explains_the_factors(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    inv = str(repo / "out" / "inventory.json")
    assert cli.main(["risk", inv, "--as-of", "2026-12-14"]) == EXIT_CLEAN
    report = json.loads(capsys.readouterr().out)
    fs = next(a for a in report["agents"] if a["name"] == "fs")
    assert fs == {
        "id": _id(repo, "fs"), "name": "fs", "kind": "mcp_server_config", "score": "7.8",
        "band": "low", "exact": "125/16",
        "factors": {"x": {"fs_write": "1"}, "A": "1/4", "H": 1, "O": 0},
        "unclassified_tools": 0,
    }  # fmt: skip
    assert report["as_of"] == "2026-12-14"
    assert cli.main(["risk", inv, "--as-of", "2026-12-14", "--fail-on", "low"]) == EXIT_FINDINGS


def test_playbook_names_the_credential_never_its_value(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inv = str(repo / "out" / "inventory.json")
    for fmt in ("json", "md"):
        assert cli.main(["playbook", inv, "--agent", _id(repo, "fs"), "--format", fmt]) == 0
        out = capsys.readouterr().out
        assert "API" in out and CANARY not in out
    assert cli.main(["playbook", inv, "--agent", "urn:orthrus:agent:static:0000000000000000"]) == 2


def _cut(repo: Path, *extra: str) -> int:
    return cli.main(
        ["cutoff", str(repo / "out" / "inventory.json"), "--agent", _id(repo, "fs"),
         "--root", str(repo / "repo"), *extra]
    )  # fmt: skip


def test_plan_changes_nothing_and_needs_no_allowlist(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = (repo / "repo" / ".cursor" / "mcp.json").read_bytes()
    assert _cut(repo, "--plan") == EXIT_CLEAN
    out = capsys.readouterr().out
    assert "remove MCP server entry 'fs'" in out and CANARY not in out
    assert (repo / "repo" / ".cursor" / "mcp.json").read_bytes() == before


def test_apply_without_an_allowlist_does_nothing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = (repo / "repo" / ".cursor" / "mcp.json").read_bytes()
    assert _cut(repo, "--apply", "--log", str(repo / "log"), "--out", str(repo / "cut")) == 2
    assert "deny by default" in capsys.readouterr().err
    assert (repo / "repo" / ".cursor" / "mcp.json").read_bytes() == before
    assert not (repo / "cut").exists()
    assert _cut(repo, "--plan", "--apply") == EXIT_USAGE


def test_apply_revert_round_trip_is_logged_and_signed(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    (repo / "k.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    trust = {
        "schema_version": "1",
        "keys": [trust_entry(key.public_key(), "t", "2026-01-01", "2027-12-31")],
    }
    (repo / "trust.json").write_text(json.dumps(trust))
    (repo / "allow.yaml").write_text('schema_version: "1"\nfiles: [.cursor/mcp.json]\n')
    assert cli.main(["log", "init", str(repo / "log"), "--log-id", "example.org/cutoff"]) == 0
    config = repo / "repo" / ".cursor" / "mcp.json"
    original = config.read_bytes()
    common = [
        "--allow",
        str(repo / "allow.yaml"),
        "--log",
        str(repo / "log"),
        "--out",
        str(repo / "cut"),
    ]
    signed = [*common, "--key", str(repo / "k.pem")]
    assert _cut(repo, "--apply", *signed) == 0
    assert "fs" not in json.loads(config.read_text())["mcpServers"]
    assert _cut(repo, "--apply", *signed) == 0  # idempotent
    assert config.read_bytes() != original
    assert "already cut off" in capsys.readouterr().out
    assert _cut(repo, "--revert", *signed) == 0
    assert config.read_bytes() == original  # byte for byte
    log_text = (repo / "log" / "entries.jsonl").read_text()
    ops = [json.loads(x)["attrs"]["operation"] for x in log_text.splitlines()]
    assert ops == ["cutoff_apply", "cutoff_apply", "cutoff_revert"]
    assert CANARY not in log_text
    # The only copy of the original bytes (and its inline secret) is the backup itself.
    assert sorted(p.name for p in (repo / "cut").rglob("*") if p.is_file()) == [
        p.name for p in (repo / "cut" / "backups").iterdir()
    ]
    capsys.readouterr()
    assert cli.main(["log", "verify", str(repo / "log"), "--trust", str(repo / "trust.json")]) == 0
    assert json.loads(capsys.readouterr().out)["verified_through"] == 3


def test_revert_refuses_when_the_file_changed_since(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "allow.yaml").write_text('schema_version: "1"\nfiles: [.cursor/mcp.json]\n')
    cli.main(["log", "init", str(repo / "log"), "--log-id", "x"])
    common = [
        "--allow",
        str(repo / "allow.yaml"),
        "--log",
        str(repo / "log"),
        "--out",
        str(repo / "cut"),
    ]
    assert _cut(repo, "--revert", *common) == EXIT_USAGE  # nothing to revert yet
    assert _cut(repo, "--apply", *common) == 0
    config = repo / "repo" / ".cursor" / "mcp.json"
    config.write_text(config.read_text() + " ")
    assert _cut(repo, "--revert", *common) == EXIT_USAGE
    assert "changed since the cut-off" in capsys.readouterr().err
