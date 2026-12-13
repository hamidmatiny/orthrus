"""K2 MCP client configs (ADR-0010 O4). S1: secret values never leave the detector."""

from __future__ import annotations

import json
from dataclasses import asdict

import pytest

from orthrus.discover.static.mcp import detect_mcp, key_lines, load_clients, strip_jsonc
from orthrus.errors import LimitExceeded, ParseError
from orthrus.safety.limits import BOOTSTRAP
from tests.conftest import small
from tests.discover.helpers import cred, policy

SECRET = "ghp_S1CANARYdoNotEmit0123456789"


def _mcp(path: str, text: str):  # type: ignore[no-untyped-def]
    return detect_mcp(path, text.encode(), load_clients(policy()), BOOTSTRAP, cred=cred)


CURSOR = (
    "{\n"
    '  // a comment with "mcpServers": {"fake": {}}\n'
    '  "mcpServers": {\n'
    f'    "github": {{"command": "npx", "env": {{"GITHUB_TOKEN": "{SECRET}", "HOME_DIR": "${{env:HOME}}"}}}},\n'
    '    "remote": {\n'
    '      "url": "https://user@mcp.example.com/sse?x=1",\n'
    f'      "headers": {{"Authorization": "Bearer ${{API_TOKEN}}", "X-Key": "{SECRET}"}},\n'
    "    },\n"
    "  }\n"
    "}\n"
)


def test_s1_secret_value_never_in_findings() -> None:
    found = _mcp(".cursor/mcp.json", CURSOR)
    assert SECRET not in json.dumps([asdict(f) for f in found])


def test_s1_inline_flag_and_names() -> None:
    by = {f.declared_name: f for f in _mcp(".cursor/mcp.json", CURSOR)}
    gh = {c.ref: c.inline_secret_present for c in by["github"].credentials}
    assert gh == {"GITHUB_TOKEN": True, "HOME_DIR": False}
    remote = {c.ref: (c.ref_kind, c.inline_secret_present) for c in by["remote"].credentials}
    assert remote == {"API_TOKEN": ("env", False), "header.X-Key": ("other", True)}


def test_server_lines_and_anchors() -> None:
    found = _mcp(".cursor/mcp.json", CURSOR)
    assert [(f.declared_name, f.line_start, f.anchor) for f in found] == [
        ("github", 4, '"github"'),
        ("remote", 5, '"remote"'),
    ]


def test_transport_note_keeps_host_only() -> None:
    by = {f.declared_name: f for f in _mcp(".cursor/mcp.json", CURSOR)}
    assert by["remote"].notes == ("transport: http mcp.example.com",)
    assert by["github"].notes == ("transport: stdio npx",)


def test_vscode_uses_servers_key_and_nested_path() -> None:
    text = '{"servers": {"fs": {"command": "node"}}}'
    (f,) = _mcp("pkg/.vscode/mcp.json", text)
    assert (f.framework, f.declared_name) == ("vscode", "fs")


@pytest.mark.parametrize(
    ("path", "text", "enabled"),
    [
        (
            ".kiro/settings/mcp.json",
            '{"mcpServers": {"a": {"command": "x", "disabled": true}}}',
            False,
        ),
        (
            ".kiro/settings/mcp.json",
            '{"mcpServers": {"a": {"command": "x", "disabled": false}}}',
            True,
        ),
        (".codex/config.toml", '[mcp_servers.a]\ncommand = "x"\nenabled = false\n', False),
        (".codex/config.toml", '[mcp_servers.a]\ncommand = "x"\n', True),
    ],
)
def test_disabled_polarity(path: str, text: str, enabled: bool) -> None:
    (f,) = _mcp(path, text)
    assert f.enabled is enabled


def test_codex_toml_lines_and_env_names() -> None:
    text = (
        "model = 'x'\n\n[mcp_servers.docs]\ncommand = 'npx'\n"
        f"env = {{ DOCS_TOKEN = '{SECRET}' }}\n\n[mcp_servers.\"web\"]\nurl = 'https://w.example'\n"
        "bearer_token_env_var = 'WEB_TOKEN'\n"
    )
    found = _mcp(".codex/config.toml", text)
    assert [(f.declared_name, f.line_start, f.anchor) for f in found] == [
        ("docs", 3, "[mcp_servers.docs]"),
        ("web", 7, '[mcp_servers."web"]'),
    ]
    assert [(c.ref, c.inline_secret_present) for c in found[0].credentials] == [
        ("DOCS_TOKEN", True)
    ]
    assert [c.ref for c in found[1].credentials] == ["WEB_TOKEN"]
    assert SECRET not in json.dumps([asdict(f) for f in found])


def test_unlisted_path_ignored() -> None:
    assert _mcp("config/mcp.json", '{"mcpServers": {"a": {}}}') == []


def test_strip_jsonc_keeps_offsets() -> None:
    text = '{"a": 1, // c\n /* x\n y */ "b": [1,],}'
    out = strip_jsonc(text)
    assert len(out) == len(text) and out.count("\n") == text.count("\n")
    assert json.loads(out) == {"a": 1, "b": [1]}


def test_comment_markers_inside_strings_survive() -> None:
    assert json.loads(strip_jsonc('{"u": "http://x/*y*/", "v": "a,}"}')) == {
        "u": "http://x/*y*/",
        "v": "a,}",
    }


def test_key_lines_tracks_nesting() -> None:
    assert key_lines('{\n"a": {\n "b": 1},\n"c": [{"d": 2}]}')[("a", "b")] == 3


def test_invalid_json_is_parse_error() -> None:
    with pytest.raises(ParseError):
        _mcp(".cursor/mcp.json", '{"mcpServers": ')


def test_json_depth_limit_applies() -> None:
    deep = '{"mcpServers": {"a": ' + "[" * 10 + "]" * 10 + "}}"
    with pytest.raises(LimitExceeded):
        detect_mcp(
            ".cursor/mcp.json",
            deep.encode(),
            load_clients(policy()),
            small(max_json_depth=4),
            cred=cred,
        )
