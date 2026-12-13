"""F06 precision (ADR-0020): the ADR-0002 D2 false-alarm categories for config and CI surfaces.

Category 1 (templates outside client-read locations) is the only one fixed by F06. Categories 2 to
4 (commented-out entries, sample configs, single-inference CI steps) had no false alarm on dev or
dev-2; their tests are regression guards.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orthrus.discover.static.mcp import detect_mcp, load_clients
from orthrus.discover.static.scan import scan
from orthrus.safety.limits import BOOTSTRAP
from tests.discover.helpers import cred, policy, write_tree

SERVER = '{"mcpServers": {"notes": {"command": "npx", "args": ["notes-mcp"]}}}\n'


def _mcp(path: str, text: str = SERVER) -> list[tuple[str, str | None]]:
    found = detect_mcp(path, text.encode(), load_clients(policy()), BOOTSTRAP, cred=cred)
    return [(f.declared_name or "", f.framework) for f in found]


# ---------------------------------------------------------------- category 1: client-read locations
@pytest.mark.parametrize(
    ("path", "framework"),
    [
        ("Library/Application Support/Claude/claude_desktop_config.json", "claude-desktop"),
        ("AppData/Roaming/Claude/claude_desktop_config.json", "claude-desktop"),
        ("home/.config/Claude/claude_desktop_config.json", "claude-desktop"),
        ("Claude/claude_desktop_config.json", "claude-desktop"),
        ("Library/Application Support/ClaudeCode/managed-mcp.json", "claude-code"),
        ("etc/claude-code/managed-mcp.json", "claude-code"),
        ("dotfiles/.cline/data/settings/cline_mcp_settings.json", "cline"),
    ],
)
def test_user_scope_file_at_documented_directory_is_found(path: str, framework: str) -> None:
    assert _mcp(path) == [("notes", framework)]


@pytest.mark.parametrize(
    "path",
    [
        "claude_desktop_config.json",
        "docs/examples/claude_desktop_config.json",
        "templates/claude_desktop_config.json",
        "MyClaude/claude_desktop_config.json",
        "managed-mcp.json",
        "deploy/managed-mcp.json",
        "config/cline_mcp_settings.json",
        "settings/cline_mcp_settings.json",
    ],
)
def test_user_scope_template_outside_client_locations_is_not_found(path: str) -> None:
    assert _mcp(path) == []


@pytest.mark.parametrize(
    ("path", "framework"),
    [
        (".mcp.json", "claude-code"),
        ("examples/app/.cursor/mcp.json", "cursor"),
        ("apps/admin/.kiro/settings/mcp.json", "kiro"),
    ],
)
def test_project_scope_file_is_found_in_any_workspace(path: str, framework: str) -> None:
    assert _mcp(path) == [("notes", framework)]


def test_every_user_scope_entry_names_its_directory() -> None:
    by_id = {c.id: c.path for c in load_clients(policy())}
    for cid in ("claude-desktop", "claude-code-managed", "claude-code-managed-linux", "cline"):
        assert "/" in by_id[cid], cid


# ---------------------------------------------------------------- category 2: commented-out entries
def test_commented_out_jsonc_entry_is_not_found() -> None:
    text = (
        '{\n  "mcpServers": {\n    "linear": {"command": "npx"}\n'
        '    // "jira": {\n    //   "command": "npx"\n    // }\n  }\n}\n'
    )
    assert _mcp(".cursor/mcp.json", text) == [("linear", "cursor")]


def test_commented_out_toml_table_is_not_found() -> None:
    text = '[mcp_servers.docs]\ncommand = "npx"\n\n# [mcp_servers.legacy]\n# command = "npx"\n'
    assert _mcp(".codex/config.toml", text) == [("docs", "codex")]


# ---------------------------------------------------------------- category 3: sample configs
@pytest.mark.parametrize(
    "path", [".mcp.json.example", ".cursor/mcp.sample.json", ".kiro/settings/mcp.json.template"]
)
def test_sample_config_name_is_not_found(path: str) -> None:
    assert _mcp(path) == []


# ---------------------------------------------------------------- CI: categories 2 to 4
def _ci(tmp_path: Path, files: dict[str, str]) -> list[tuple[str, int]]:
    root = write_tree(tmp_path / "repo", files)
    return sorted((f.file, f.line_start) for f in scan(root, policy()).findings)


def _wf(steps: str) -> str:
    return "on: push\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps:\n" + steps


ONE_SHOT = (
    "from openai import OpenAI\n\nclient = OpenAI()\n"
    'reply = client.chat.completions.create(model="m", messages=[])\n'
)


def test_commented_out_ci_step_is_not_found(tmp_path: Path) -> None:
    wf = _wf(
        "      - uses: actions/checkout@v4\n"
        "      # - uses: anthropics/claude-code-action@v1\n"
        "      - uses: anthropics/claude-code-action@v1\n"
    )
    assert _ci(tmp_path, {".github/workflows/t.yml": wf}) == [(".github/workflows/t.yml", 8)]


def test_workflow_template_is_not_a_ci_step(tmp_path: Path) -> None:
    wf = _wf("      - uses: anthropics/claude-code-action@v1\n")
    assert _ci(tmp_path, {".github/workflow-templates/review.yml": wf}) == []


def test_single_inference_ci_steps_are_not_found(tmp_path: Path) -> None:
    wf = _wf(
        "      - uses: actions/ai-inference@v2\n"
        "      - run: python scripts/one_shot.py\n"
        "        env:\n          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}\n"
        "      - run: curl -s https://api.anthropic.com/v1/messages -d @body.json\n"
        "      - uses: anthropics/claude-code-action@v1\n"
    )
    files = {".github/workflows/r.yml": wf, "scripts/one_shot.py": ONE_SHOT}
    assert _ci(tmp_path, files) == [(".github/workflows/r.yml", 11)]
