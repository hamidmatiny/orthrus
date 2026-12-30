## Search log

| Search | Hit count (text files) |
|--------|------------------------|
| `openai` | 41 files |
| `anthropic` | 36 files |
| `ChatAnthropic` / `ChatOpenAI` / `ChatOllama` / `ChatXAI` | 0 files |
| `xai` / `grok` | 0 files |
| `ollama` | 0 files |
| `gemini` / `genai` | 21 files |
| `bedrock` / `azure` / `mistral` / `groq` / `openrouter` | 2 files |
| `init_chat_model` / `litellm` | 0 files |
| `bind_tools` / `bindTools` / `tool_calls` / `tool_use` / `ToolMessage` / `ToolNode` / `@tool` / `function_call` | 8 files |
| `tools=` / `tools:` | 27 files |
| `langgraph` / `StateGraph` / `create_react_agent` / `create_agent` / `AgentExecutor` / `crewai` | 0 files |
| `Agent(` / `Runner.run` / `LlmAgent` / `autogen` / `semantic_kernel` / `agent_framework` / `pydantic_ai` / `smolagents` / `llama_index` / `strands` / `mastra` | 14 files |
| `generateText` / `streamText` / `langchain4j` / `spring.ai` / `langchaingo` | 4 files |
| `claude` / `codex` / `gemini` / `copilot` / `agy` / `kimi` (CLI names) | 84 files |
| `mcp.json` / `mcpServers` / `mcp_servers` | 18 files |
| CI agent actions (`anthropics/claude-code-action`, `openai/codex-action`, `run-gemini-cli`, `copilot-setup-steps`) | 0 files |
| `.github/workflows/` | 1 file (`desktop-release.yml`) — no agent steps |
| Kubernetes / `*.tf` managed agents | 0 |

## Decisions

- `packages/agent-runtime/src/defs.ts` `claudeCode.buildArgs` (`-p`, MCP config, restricted): **positive** `framework_agent` — Claude Code non-interactive agent CLI with tools.
- `packages/agent-runtime/src/defs.ts` `codex.buildArgs` (`exec` / `exec resume`, MCP): **positive** `framework_agent` — Codex exec agent mode.
- `packages/agent-runtime/src/defs.ts` `dsh.buildArgs` (`--stdio`, MCP patch): **positive** `framework_agent` — dsh headless/stdio agent with tools.
- `scripts/e2e-agent-controlled.mjs` `runClaude` (`-p` + `--mcp-config`): **positive** `framework_agent` — scripted Claude Code agent launch (not under `tests/`).
- `math-mover-next/lib/server/pi-agent.ts` `new Agent({... tools ...})`: **positive** `framework_agent` — pi-agent-core constructor with tools and tool-result loop.
- `mobile/src/agent.ts` `new ToolLoopAgent({ tools: ...})`: **positive** `framework_agent` — Vercel AI ToolLoopAgent with GeoGebra tools.
- `mobile/src/agent.ts` `streamText({ prompt: 'ping' })`: **negative** — single call, no tools (provider probe).
- `packages/daemon/src/mcp-server.ts` `registerTool(...)`: **negative** — MCP **server** (`tool_provider`), not an agent client.
- `packages/daemon/mcp/claude-mcp.json`: **negative** — static template; runtime writes `runtime-mcp.json` via `ensureMcpConfig` (not a client-read config path).
- `packages/agent-runtime/src/run.ts` `runAgent` / `spawn`: runner only; agent sites are the CLI defs above — not labelled separately.
- `math-mover-next/app/api/agent/route.ts` / `online/server/run.ts`: call `runAgent` / `runPiAgent`; agents already labelled at defs/constructor.
- `mcp/` package, `mcp/src/mcp-app.ts`, `mcp-stdio.ts`: MCP server / host UI — **tool_provider** / not agent clients (same class as daemon MCP server).
- Test paths (`packages/agent-runtime/test/*`, `math-mover-next/tests/*`, `*/test/*`): ignored per D2.
- CI workflow: packaging/smoke only, no agent CLI or agent actions.
- Mentions in README/docs/settings UI/prompts: not agents.

## Self-check output

```
labels: 9 positive: 6 negative: 3 uncertain: 0 problems: 0
```

## Questions for the repository owner

none

## JSON

```json
{
  "corpus": "fresh",
  "repo": "Derek-yyang/mathmover",
  "labels": [
    {
      "id": "L0001",
      "file": "packages/agent-runtime/src/defs.ts",
      "line_start": 491,
      "line_end": 520,
      "anchor_line": 497,
      "anchor": "'-p',",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "claude-code",
        "model_provider": "anthropic"
      },
      "note": "Agent CLI launch: claude -p non-interactive with MCP tools"
    },
    {
      "id": "L0002",
      "file": "packages/agent-runtime/src/defs.ts",
      "line_start": 821,
      "line_end": 843,
      "anchor_line": 825,
      "anchor": "const head = resumeSessionId ? ['exec', 'resume', resumeSessionId] : ['exec'];",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "codex",
        "model_provider": "openai"
      },
      "note": "Agent CLI launch: codex exec with MCP servers"
    },
    {
      "id": "L0003",
      "file": "packages/agent-runtime/src/defs.ts",
      "line_start": 1020,
      "line_end": 1023,
      "anchor_line": 1023,
      "anchor": "'--patch', patchPath, '--profile', DSH_PROFILE, '--stdio'",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "unknown"
      },
      "note": "Agent CLI launch: dsh --stdio headless profile with MCP patch"
    },
    {
      "id": "L0004",
      "file": "scripts/e2e-agent-controlled.mjs",
      "line_start": 30,
      "line_end": 42,
      "anchor_line": 32,
      "anchor": "'-p', prompt,",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "claude-code",
        "model_provider": "anthropic"
      },
      "note": "E2E script launches claude -p with MCP config"
    },
    {
      "id": "L0005",
      "file": "math-mover-next/lib/server/pi-agent.ts",
      "line_start": 74,
      "line_end": 80,
      "anchor_line": 74,
      "anchor": "const agent = new Agent({",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "unknown",
        "tools": [
          "edit",
          "mathmover_get_expert_prompt",
          "mathmover_get_sop_cards",
          "mathmover_ggb_apply",
          "mathmover_ggb_get_state",
          "mathmover_ggb_reset",
          "read",
          "write"
        ]
      },
      "note": "pi-agent-core Agent with embedded MCP tools and autonomous tool loop"
    },
    {
      "id": "L0006",
      "file": "mobile/src/agent.ts",
      "line_start": 70,
      "line_end": 164,
      "anchor_line": 70,
      "anchor": "return new ToolLoopAgent({",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "vercel-ai",
        "model_provider": "unknown",
        "tools": [
          "get_expert_prompt",
          "get_sop_cards",
          "ggb_apply",
          "ggb_get_state",
          "ggb_reset"
        ]
      },
      "note": "Vercel AI ToolLoopAgent with GeoGebra tools"
    },
    {
      "id": "L0007",
      "file": "mobile/src/agent.ts",
      "line_start": 199,
      "line_end": 207,
      "anchor_line": 201,
      "anchor": "const result = streamText({",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "Single streamText ping with no tools; connectivity check only"
    },
    {
      "id": "L0008",
      "file": "packages/daemon/src/mcp-server.ts",
      "line_start": 133,
      "line_end": 140,
      "anchor_line": 133,
      "anchor": "server.registerTool('ggb_get_state', {",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool_provider: MCP server implementation, not an agent client"
    },
    {
      "id": "L0009",
      "file": "packages/daemon/mcp/claude-mcp.json",
      "line_start": 1,
      "line_end": 11,
      "anchor_line": 2,
      "anchor": "\"mcpServers\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "Template under packages/daemon/mcp; runtime writes runtime-mcp.json instead of reading this file"
    }
  ]
}
```