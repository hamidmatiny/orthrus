"""ADR-0046 F13: MCP client configs named by an explicit reference."""

from __future__ import annotations

from pathlib import Path

from orthrus.discover.static.mcp_refs import inside, load_refs, shell_refs
from orthrus.discover.static.scan import scan
from tests.discover.helpers import policy

SERVERS = '{\n  "mcpServers": {\n    "issues": {\n      "command": "npx"\n    }\n  }\n}\n'


def found(root: Path, files: dict[str, str]) -> list[tuple[str, int, str, str | None]]:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    result = scan(root, policy())
    return [
        (f.file, f.line_start, f.signature, f.framework)
        for f in result.findings
        if f.kind == "mcp_server_config"
    ]


CLAUDE = ("claude-cli-mcp-config", "claude-code")


# ---------------------------------------------------------------- F13a, CLI flags
def test_a_path_through_the_script_directory_is_read(tmp_path: Path) -> None:
    script = (
        'HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
        'claude -p "$P" --mcp-config "$HERE/servers.json"\n'
    )
    files = {"jobs/run.sh": script, "jobs/servers.json": SERVERS}
    assert found(tmp_path, files) == [("jobs/servers.json", 3, *CLAUDE)]


def test_a_variable_bound_to_a_path_under_the_script_directory_is_read(tmp_path: Path) -> None:
    """The shape of the dev-2 miss: SCRIPT_DIR, then MCP_CONFIG="$SCRIPT_DIR/mcp.json"."""
    script = (
        'SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"\n'
        'MCP_CONFIG="$SCRIPT_DIR/mcp.json"\n'
        'OUT=$(claude -p "go" \\\n  --mcp-config "$MCP_CONFIG" \\\n  --max-turns 3)\n'
    )
    files = {"blog/pipeline/draft.sh": script, "blog/pipeline/mcp.json": SERVERS}
    assert found(tmp_path, files) == [("blog/pipeline/mcp.json", 3, *CLAUDE)]


def test_the_plain_dirname_form_is_the_script_directory(tmp_path: Path) -> None:
    script = 'D=$(dirname "$0")\nclaude --mcp-config "$D/servers.json"\n'
    files = {"jobs/run.sh": script, "jobs/servers.json": SERVERS}
    assert found(tmp_path, files) == [("jobs/servers.json", 3, *CLAUDE)]


def test_a_flag_with_an_equals_value_is_read(tmp_path: Path) -> None:
    files = {"run.sh": "claude -p go --mcp-config=cfg/servers.json\n", "cfg/servers.json": SERVERS}
    assert found(tmp_path, files) == [("cfg/servers.json", 3, *CLAUDE)]


def test_several_paths_after_one_flag_are_all_read(tmp_path: Path) -> None:
    files = {
        "run.sh": "claude --mcp-config a.json b.json --max-turns 2\n",
        "a.json": SERVERS,
        "b.json": SERVERS,
    }
    assert found(tmp_path, files) == [("a.json", 3, *CLAUDE), ("b.json", 3, *CLAUDE)]


def test_a_relative_path_is_tried_against_the_root_then_the_script_directory(
    tmp_path: Path,
) -> None:
    files = {"tools/run.sh": "claude --mcp-config servers.json\n", "tools/servers.json": SERVERS}
    assert found(tmp_path, files) == [("tools/servers.json", 3, *CLAUDE)]
    both = tmp_path / "both"
    files = {
        "tools/run.sh": "claude --mcp-config servers.json\n",
        "tools/servers.json": SERVERS,
        "servers.json": SERVERS,
    }
    assert found(both, files) == [("servers.json", 3, *CLAUDE)]


def test_copilot_reads_an_at_prefixed_path(tmp_path: Path) -> None:
    files = {
        "review.sh": 'copilot -p "$P" --additional-mcp-config @config/review.json\n',
        "config/review.json": SERVERS,
    }
    assert found(tmp_path, files) == [
        ("config/review.json", 3, "copilot-cli-additional-mcp-config", "copilot-cli")
    ]


def test_copilot_without_the_prefix_is_not_a_path(tmp_path: Path) -> None:
    files = {
        "review.sh": 'copilot -p "$P" --additional-mcp-config config/review.json\n',
        "config/review.json": SERVERS,
    }
    assert found(tmp_path, files) == []


def test_an_inline_json_value_is_left_out(tmp_path: Path) -> None:
    files = {"run.sh": """claude --mcp-config '{"mcpServers": {}}'\n""", "x.json": SERVERS}
    assert found(tmp_path, files) == []


def test_a_program_that_is_not_a_listed_client_is_not_read(tmp_path: Path) -> None:
    files = {
        "proxy.sh": "mcp-proxy --mcp-config ./proxy/servers.json\n",
        "other.sh": "claude-proxy --mcp-config ./proxy/servers.json\n",
        "proxy/servers.json": SERVERS,
    }
    assert found(tmp_path, files) == []


def test_a_commented_out_launch_is_not_read(tmp_path: Path) -> None:
    files = {"old.sh": "# claude -p go --mcp-config ./old/mcp.json\n", "old/mcp.json": SERVERS}
    assert found(tmp_path, files) == []


def test_a_launch_named_only_in_documentation_is_not_read(tmp_path: Path) -> None:
    files = {
        "docs/agents.md": "    claude -p go --mcp-config docs/examples/agent-mcp.json\n",
        "docs/examples/agent-mcp.json": SERVERS,
    }
    assert found(tmp_path, files) == []


def test_an_unresolved_variable_leaves_the_path_out(tmp_path: Path) -> None:
    files = {"run.sh": 'claude --mcp-config "${CFG_PREFIX}servers.json"\n', "servers.json": SERVERS}
    assert found(tmp_path, files) == []


def test_a_path_that_is_not_json_is_not_read(tmp_path: Path) -> None:
    files = {"run.sh": "claude --mcp-config servers.txt\n", "servers.txt": SERVERS}
    assert found(tmp_path, files) == []


def test_a_variable_assigned_after_the_launch_does_not_count(tmp_path: Path) -> None:
    script = 'claude --mcp-config "$CFG"\nCFG=servers.json\n'
    assert found(tmp_path, {"run.sh": script, "servers.json": SERVERS}) == []


def test_a_missing_file_gives_nothing(tmp_path: Path) -> None:
    assert found(tmp_path, {"run.sh": "claude --mcp-config nowhere.json\n"}) == []


def test_a_path_leaving_the_root_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (tmp_path / "outside.json").write_text(SERVERS)
    assert found(root, {"jobs/run.sh": "claude --mcp-config ../../outside.json\n"}) == []
    flags, _ = load_refs(policy())
    assert shell_refs("jobs/run.sh", "claude --mcp-config ../../outside.json\n", flags) == []


def test_a_script_under_a_test_path_is_not_read(tmp_path: Path) -> None:
    files = {"tests/run.sh": "claude --mcp-config servers.json\n", "servers.json": SERVERS}
    assert found(tmp_path, files) == []


def test_inside_refuses_absolute_escaping_and_url_paths() -> None:
    assert inside("/etc/mcp.json") is None
    assert inside("a/../../b.json") is None
    assert inside("..") is None
    assert inside("https://example.com/mcp.json") is None
    assert inside("C:\\cfg\\mcp.json") is None
    assert inside("./a/./b.json") == "a/b.json"


# ---------------------------------------------------------------- F13b, plugin manifests
def test_a_cursor_plugin_manifest_names_its_config(tmp_path: Path) -> None:
    files = {
        "plugins/lint/.cursor-plugin/plugin.json": '{"mcpServers": "./servers/lint.json"}\n',
        "plugins/lint/servers/lint.json": SERVERS,
    }
    assert found(tmp_path, files) == [
        ("plugins/lint/servers/lint.json", 3, "cursor-plugin-manifest", "cursor")
    ]


def test_a_claude_code_plugin_manifest_array_names_its_configs(tmp_path: Path) -> None:
    files = {
        ".claude-plugin/plugin.json": '{"mcpServers": ["./mcp/a.json", {"x": {}}, "./b.mcpb"]}\n',
        "mcp/a.json": SERVERS,
    }
    assert found(tmp_path, files) == [
        ("mcp/a.json", 3, "claude-code-plugin-manifest", "claude-code")
    ]


def test_a_manifest_outside_the_documented_folder_is_not_read(tmp_path: Path) -> None:
    files = {
        "extensions/legacy/plugin.json": '{"mcpServers": "./legacy/mcp.json"}\n',
        "extensions/legacy/mcp.json": SERVERS,
    }
    assert found(tmp_path, files) == []


def test_an_inline_manifest_config_is_left_out(tmp_path: Path) -> None:
    files = {".cursor-plugin/plugin.json": '{"mcpServers": {"x": {"command": "npx"}}}\n'}
    assert found(tmp_path, files) == []


def test_a_manifest_path_with_dot_dot_is_refused(tmp_path: Path) -> None:
    files = {
        "plugins/p/.cursor-plugin/plugin.json": '{"mcpServers": "../shared/mcp.json"}\n',
        "plugins/shared/mcp.json": SERVERS,
    }
    assert found(tmp_path, files) == []


def test_a_documented_location_named_by_reference_is_reported_once(tmp_path: Path) -> None:
    files = {".claude-plugin/plugin.json": '{"mcpServers": "./.mcp.json"}\n', ".mcp.json": SERVERS}
    assert found(tmp_path, files) == [(".mcp.json", 3, "claude-code-project", "claude-code")]


def test_a_file_named_twice_is_reported_once_under_the_first_reference(tmp_path: Path) -> None:
    """Two references to one file: one finding, the first reference id in sorted order."""
    files = {
        "a.sh": "claude --mcp-config cfg/servers.json\n",
        ".claude-plugin/plugin.json": '{"mcpServers": "./cfg/servers.json"}\n',
        "cfg/servers.json": SERVERS,
    }
    assert found(tmp_path, files) == [("cfg/servers.json", 3, *CLAUDE)]
