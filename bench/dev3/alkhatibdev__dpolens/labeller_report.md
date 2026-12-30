**Search log:**
- openai: files=5 lines=15
- anthropic: files=3 lines=4
- ChatAnthropic: files=0 lines=0
- ChatOpenAI: files=0 lines=0
- ChatOllama: files=0 lines=0
- ChatXAI: files=0 lines=0
- xai: files=1 lines=4
- grok: files=0 lines=0
- ollama: files=1 lines=0
- gemini: files=0 lines=0
- genai: files=0 lines=0
- bedrock: files=0 lines=0
- azure: files=0 lines=0
- mistral: files=0 lines=0
- groq: files=0 lines=0
- openrouter: files=0 lines=0
- init_chat_model: files=0 lines=0
- litellm: files=0 lines=0
- bind_tools: files=0 lines=0
- bindTools: files=0 lines=0
- tools=: files=2 lines=2
- tools:: files=5 lines=8
- tool_calls: files=0 lines=0
- tool_use: files=2 lines=7
- tool_result: files=2 lines=4
- ToolMessage: files=0 lines=0
- ToolNode: files=0 lines=0
- @tool: files=0 lines=0
- function_call: files=0 lines=0
- langgraph / StateGraph / create_react_agent / create_agent / AgentExecutor / crewai / Agent( / Runner.run / LlmAgent / autogen / semantic_kernel / agent_framework / pydantic_ai / smolagents / llama_index / strands / mastra / generateText / streamText / langchain4j / spring.ai / langchaingo: all 0
- MCP client config files (`mcp.json`, `mcpServers`, `[mcp_servers`): present under `clients/` and plugin manifests
- CI (`.github/workflows/`): ci.yml, pack-release.yml, release.yml — no agent actions or agent CLI `run:` steps
- k8s/Terraform managed agents: none

**Decisions:**
- `evals/trigger/container/claude-code/run-task.sh` `claude -p` (tools enabled): positive framework_agent (agent-CLI non-interactive mode).
- `evals/trigger/container/qwen-code/run-task.sh` `exec qwen` with prompt + yolo approval: positive framework_agent (agent-CLI non-interactive tool loop).
- `scripts/write_search_questions.py` `claude -p` with `--tools ""`: negative (tools explicitly disabled; structured JSON only).
- `clients/cursor/mcp.json`, `clients/vscode/mcp.json`, `clients/cursor-plugin/mcp.json`, `clients/codex/config.toml`, `clients/claude-code/.claude-plugin/plugin.json` mcpServers entries: negative (templates/plugin packaging; not at paths a client reads in this repo).
- `packages/dpolens-mcp/src/dpolens_mcp/server.py` `MCPServer(...)`: negative (MCP server / tool_provider).
- `evals/trigger/container/*/prepare-profile.sh` (`claude plugin` / `claude mcp add-json`): not labelled (setup/install commands, not agent mode).
- `packages/.../policies/drafting.py` local `tools` dict of edit functions: not labelled (no LLM client or autonomous loop).
- CI workflows: no agent steps; not labelled.
- Mentions of OpenAI/Anthropic keys in eval harness docs/scripts only: not agents.

**Self-check output:**
```
labels: 9 positive: 2 negative: 7 uncertain: 0 problems: 0
```

**Questions for the repository owner:**
none

```json
{
  "corpus": "fresh",
  "repo": "alkhatibdev/dpolens",
  "labels": [
    {
      "id": "L0001",
      "file": "evals/trigger/container/claude-code/run-task.sh",
      "line_start": 10,
      "line_end": 24,
      "anchor_line": 11,
      "anchor": "-p \"${TASK_PROMPT:?}\"",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "claude-code",
        "model_provider": "anthropic"
      },
      "note": "non-interactive claude -p launch with tools enabled for trigger eval"
    },
    {
      "id": "L0002",
      "file": "evals/trigger/container/qwen-code/run-task.sh",
      "line_start": 11,
      "line_end": 14,
      "anchor_line": 11,
      "anchor": "exec qwen \"${TASK_PROMPT:?}\" \\",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "unknown"
      },
      "note": "non-interactive Qwen Code agent CLI with auto tool approval"
    },
    {
      "id": "L0003",
      "file": "scripts/write_search_questions.py",
      "line_start": 236,
      "line_end": 253,
      "anchor_line": 238,
      "anchor": "\"-p\",",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "claude -p with --tools empty string disables all tools; structured JSON only"
    },
    {
      "id": "L0004",
      "file": "clients/cursor/mcp.json",
      "line_start": 2,
      "line_end": 9,
      "anchor_line": 3,
      "anchor": "\"dpolens\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "template for users to copy into .cursor/mcp.json; not a location the client reads in this repo"
    },
    {
      "id": "L0005",
      "file": "clients/vscode/mcp.json",
      "line_start": 10,
      "line_end": 18,
      "anchor_line": 11,
      "anchor": "\"dpolens\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "template for users to copy into .vscode/mcp.json; not read by a client from this path"
    },
    {
      "id": "L0006",
      "file": "clients/cursor-plugin/mcp.json",
      "line_start": 2,
      "line_end": 6,
      "anchor_line": 3,
      "anchor": "\"dpolens\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "plugin-bundled template pointing at community MCP; not a live client config path"
    },
    {
      "id": "L0007",
      "file": "clients/codex/config.toml",
      "line_start": 4,
      "line_end": 6,
      "anchor_line": 4,
      "anchor": "[mcp_servers.dpolens]",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "template to copy into ~/.codex/config.toml; not at a path Codex reads in this repo"
    },
    {
      "id": "L0008",
      "file": "clients/claude-code/.claude-plugin/plugin.json",
      "line_start": 28,
      "line_end": 36,
      "anchor_line": 29,
      "anchor": "\"dpolens\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "plugin manifest mcpServers entry for install-time config; not a client-read config path"
    },
    {
      "id": "L0009",
      "file": "packages/dpolens-mcp/src/dpolens_mcp/server.py",
      "line_start": 104,
      "line_end": 125,
      "anchor_line": 104,
      "anchor": "mcp = MCPServer(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "MCP server implementation providing tools to clients; tool_provider not an agent"
    }
  ]
}
```