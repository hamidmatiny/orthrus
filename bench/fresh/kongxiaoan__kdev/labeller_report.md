**Search log**

- model clients/SDKs: `openai` 0, `anthropic` 0, `ChatAnthropic` 0, `ChatOpenAI` 0, `ChatOllama` 0, `ChatXAI` 0, `xai` 1 file / 1 hit, `grok` 4 files / 12 hits, `ollama` 0, `gemini` 0, `genai` 0, `bedrock` 0, `azure` 0, `mistral` 0, `groq` 0, `openrouter` 0, `init_chat_model` 0, `litellm` 0  
- tools/loops: `bind_tools` 0, `bindTools` 0, `tools=` 0, `tools:` 4, `tool_calls` 0, `tool_use` 0, `tool_result` 0, `ToolMessage` 0, `ToolNode` 0, `@tool` 0, `function_call` 0  
- agent frameworks: `langgraph` 0, `StateGraph` 0, `create_react_agent` 0, `create_agent` 0, `AgentExecutor` 0, `crewai` 0, `Agent(` 0, `Runner.run` 0, `LlmAgent` 0, `autogen` 0, `semantic_kernel` 0, `agent_framework` 0, `pydantic_ai` 0, `smolagents` 0, `llama_index` 0, `strands` 0, `mastra` 0, `generateText` 0, `streamText` 0, `langchain4j` 0, `spring.ai` 0, `langchaingo` 0  
- agent CLIs: `claude` 64, `codex` 41, `gemini` 0, `copilot` 0, `agy` 1, `kimi` 0 (almost all docs / MCP setup strings / CLAUDE.md pointers)  
- MCP configs: `mcp.json`, `packages/cli/root-template/_dot_mcp.json` (and stringified copies in `clients.ts`); `mcpServers` / `[mcp_servers` present only there  
- CI (`.github/workflows/`): ci.yml, codeql.yml, pages.yml, release.yml — no `anthropics/claude-code-action`, `openai/codex-action`, `google-github-actions/run-gemini-cli`, no agent CLI `run:` steps, no `copilot-setup-steps.yml`  
- K8s / Terraform: none  

**Decisions**

- `mcp.json` L3 `"kdev": {` — positive `mcp_server_config` (D1.K2): live Cursor-plugin client config (referenced by `.cursor-plugin/plugin.json`).  
- `packages/cli/root-template/_dot_mcp.json` L3 `"kdev": {` — negative (D2): template that is rendered to `.mcp.json` in *generated* projects, not a client-read location in this repo.  
- `packages/cli/src/mcp/server.ts` L40 `new McpServer(...)` — negative (D2, note `tool_provider`): builds and registers an MCP *server*; no model client, no autonomous tool loop.  
- `packages/cli/src/mcp/clients.ts` (claude/codex mcp-add strings) — not labelled: documentation strings printed by `kdev mcp config`, not process launches in agent mode.  
- `packages/cli/src/index.ts` MCP subcommand — not labelled: only starts the MCP server above.  
- All `AGENTS.md` / `CLAUDE.md` files and README/docs mentions of Claude/Codex/Cursor — not labelled: prompts / agent descriptions / docs (D2).  
- `packages/cli/src/lib/tools.ts` and build/create-app “tools” — not labelled: host CLI tool checks (java, flutter, …), not LLM tools.  
- CI workflows — no agent steps.  
- No framework agents, no hand-written tool loops, no agent-CLI launches in agent mode, no k8s/managed-cloud agents.  
- Test paths under `packages/cli/test/` ignored for positive labels.

**Self-check output**

```
labels: 3 positive: 1 negative: 2 uncertain: 0 problems: 0
```

**Questions for the repository owner**

none

```json
{
  "corpus": "fresh",
  "repo": "kongxiaoan/kdev",
  "labels": [
    {
      "id": "L0001",
      "file": "mcp.json",
      "line_start": 2,
      "line_end": 6,
      "anchor_line": 3,
      "anchor": "\"kdev\": {",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "cursor"
      },
      "note": "Cursor plugin MCP server entry referenced by .cursor-plugin/plugin.json"
    },
    {
      "id": "L0002",
      "file": "packages/cli/root-template/_dot_mcp.json",
      "line_start": 2,
      "line_end": 10,
      "anchor_line": 3,
      "anchor": "\"kdev\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "template copied into generated projects as .mcp.json; not a live client config in this repo"
    },
    {
      "id": "L0003",
      "file": "packages/cli/src/mcp/server.ts",
      "line_start": 39,
      "line_end": 50,
      "anchor_line": 40,
      "anchor": "const server = new McpServer({ name: \"kdev\", version }, { instructions: INSTRUCTIONS });",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool_provider; MCP server implementation that registers tools, not an agent that calls a model"
    }
  ]
}
```