**Search log:**

- model clients/SDKs: `openai` 4 files; `anthropic` 0; `ChatAnthropic` 0; `ChatOpenAI` 0; `ChatOllama` 0; `ChatXAI` 0; `xai` 0; `grok` 0; `ollama` 0; `gemini` 10; `genai` 0; `bedrock` 0; `azure` 0; `mistral` 0; `groq` 0; `openrouter` 0; `init_chat_model` 0; `litellm` 0
- tools/loops: `bind_tools` 0; `bindTools` 0; `tools=` 0; `tools:` 6; `tool_calls` 0; `tool_use` 0; `tool_result` 0; `ToolMessage` 0; `ToolNode` 0; `@tool` 0; `function_call` 0
- agent frameworks: `langgraph` 0; `StateGraph` 0; `create_react_agent` 0; `create_agent` 0; `AgentExecutor` 0; `crewai` 0; `Agent(` 0; `Runner.run` 0; `LlmAgent` 0; `autogen` 0; `semantic_kernel` 0; `agent_framework` 0; `pydantic_ai` 0; `smolagents` 0; `llama_index` 0; `strands` 0; `mastra` 0; `generateText` 0; `streamText` 0; `langchain4j` 0; `spring.ai` 0; `langchaingo` 0
- agent CLIs: `claude` 15; `codex` 10; `gemini` 10; `copilot` 2; `agy` 0; `kimi` 0
- MCP client configs: `.mcp.json`, `.agent/mcp_config.json`, `.cursor/mcp.json`, `.vscode/mcp.json`, `.gemini/settings.json` (5 files with `mcpServers`/`servers`); `.claude-plugin/plugin.json` references a path
- CI: `.github/workflows/ci.yml` present; no `anthropics/claude-code-action`, `openai/codex-action`, `google-github-actions/run-gemini-cli`, or agent-CLI `run:` steps; no `copilot-setup-steps.yml`
- K8s/TF: 0 `*.tf` files; no Kubernetes manifests defining agent workloads

**Decisions:**

- `.mcp.json` L3 `"researchpilot": {` → positive `mcp_server_config` (D1.K2): standard Claude Code / Claude Desktop client location, one server entry.
- `.cursor/mcp.json` L3 `"researchpilot": {` → positive `mcp_server_config` (D1.K2): Cursor client location.
- `.vscode/mcp.json` L3 `"researchpilot": {` → positive `mcp_server_config` (D1.K2): VS Code client location (under `servers`).
- `.gemini/settings.json` L3 `"researchpilot": {` → positive `mcp_server_config` (D1.K2): Gemini CLI client location.
- `.agent/mcp_config.json` L3 `"researchpilot": {` → positive `mcp_server_config` (D1.K2): Antigravity workspace client location (documented and written by the repo’s own installer).
- `researchpilot/mcp_server.py` L28 `TOOLS: ...` → negative (D2): MCP **server** implementation that only exposes tools over stdio; note `tool_provider`.
- `.claude-plugin/plugin.json` `"mcpServers": "./.mcp.json"` → not labelled (path reference only, not a server entry a client reads).
- All `skills/*/agents/openai.yaml` → not labelled (interface metadata / display names only; no model client, no tool binding, no loop).
- All `SKILL.md` / plugin skill markdown → not labelled (prompts and workflow descriptions; D2).
- `researchpilot/integrations.py`, `cli.py`, `search.py`, etc. → not labelled (stdlib CLI + MCP config generators; no LLM client or agent loop).
- `.github/workflows/ci.yml` steps (including MCP server smoke test) → not labelled (no agent action, no agent CLI in agent mode, no in-repo D1.K1 script).
- `tests/*` → ignored per D2 (test paths).
- No framework agents, no hand-written tool loops, no agent-CLI launches, no k8s/managed-cloud agents found.

**Self-check output:**

```
labels: 6 positive: 5 negative: 1 uncertain: 0 problems: 0
```

**Questions for the repository owner:**

none

```json
{
  "corpus": "fresh",
  "repo": "JosephElvisMaman1/ResearchPilot-Skills",
  "labels": [
    {
      "id": "L0001",
      "file": ".mcp.json",
      "line_start": 3,
      "line_end": 6,
      "anchor_line": 3,
      "anchor": "\"researchpilot\": {",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "claude-code"
      },
      "note": "Claude Code / Claude Desktop MCP client config entry"
    },
    {
      "id": "L0002",
      "file": ".cursor/mcp.json",
      "line_start": 3,
      "line_end": 6,
      "anchor_line": 3,
      "anchor": "\"researchpilot\": {",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "cursor"
      },
      "note": "Cursor MCP client config entry"
    },
    {
      "id": "L0003",
      "file": ".vscode/mcp.json",
      "line_start": 3,
      "line_end": 7,
      "anchor_line": 3,
      "anchor": "\"researchpilot\": {",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "vscode"
      },
      "note": "VS Code MCP client config entry under servers key"
    },
    {
      "id": "L0004",
      "file": ".gemini/settings.json",
      "line_start": 3,
      "line_end": 6,
      "anchor_line": 3,
      "anchor": "\"researchpilot\": {",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "gemini-cli"
      },
      "note": "Gemini CLI MCP client config entry"
    },
    {
      "id": "L0005",
      "file": ".agent/mcp_config.json",
      "line_start": 3,
      "line_end": 6,
      "anchor_line": 3,
      "anchor": "\"researchpilot\": {",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "antigravity"
      },
      "note": "Antigravity / Gemini Antigravity workspace MCP client config"
    },
    {
      "id": "L0006",
      "file": "researchpilot/mcp_server.py",
      "line_start": 28,
      "line_end": 35,
      "anchor_line": 28,
      "anchor": "TOOLS: list[dict[str, Any]] = [",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool_provider: MCP server implementation that exposes tools; not an agent that calls a model with tools in a loop"
    }
  ]
}
```