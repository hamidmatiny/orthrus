**Search log**

- model clients/SDKs (`openai`, `anthropic`, `ChatAnthropic`, `ChatOpenAI`, `ChatOllama`, `ChatXAI`, `xai`, `grok`, `ollama`, `gemini`, `genai`, `bedrock`, `azure`, `mistral`, `groq`, `openrouter`, `init_chat_model`, `litellm`): **0 files each**
- tools/loops (`bind_tools`, `bindTools`, `tools=`, `tools:`, `tool_calls`, `tool_use`, `tool_result`, `ToolMessage`, `ToolNode`, `@tool`, `function_call`): **0 files each**
- agent frameworks (`langgraph`, `StateGraph`, `create_react_agent`, `create_agent`, `AgentExecutor`, `crewai`, `Runner.run`, `LlmAgent`, `autogen`, `semantic_kernel`, `agent_framework`, `pydantic_ai`, `smolagents`, `llama_index`, `strands`, `mastra`, `generateText`, `streamText`, `langchain4j`, `spring.ai`, `langchaingo`): **0 files each**; `Agent(`: **5 files** (all under `aas/test/`)
- agent CLIs (`claude`, `codex`, `gemini`, `copilot`, `agy`, `kimi`): **0 files each**
- MCP config (`mcp.json`, `.mcp.json`, `mcp_config.json`, `claude_desktop_config.json`, `mcpServers`, `[mcp_servers`): **0 files / 0 hits**
- CI (`.github/workflows/`, agent actions, `copilot-setup-steps.yml`): **no `.github` directory**
- Kubernetes / Terraform (`*.tf`, k8s manifests, Bedrock/Vertex agent resources): **0 files**
- Broader terms (`llm`, `chatgpt`, `gpt-`, `language model`, `langchain`, `crewai`, `tool call`, `mcp server`): **0 hits**

**Decisions**

- `aas/test/export.test.oscript.js:19` `.with.agent(...)` — negative (D2): Obyte autonomous-agent (smart-contract) registration via aa-testkit; under test path; not an LLM agent.
- `aas/test/export-assistant.test.oscript.js:23` same pattern — negative (D2): same reason.
- `aas/test/import.test.oscript.js:19` same pattern — negative (D2): same reason.
- `aas/test/import-assistant.test.oscript.js:41` same pattern — negative (D2): same reason.
- `aas/test/import-assistant-forward.test.oscript.js:41` same pattern — negative (D2): same reason.
- README / `.oscript` string literals mentioning “autonomous agent” — not labelled (prompts/comments/string literals only; no model client or tool loop).
- `chat.js` text-command handler for admin balances/withdraw — not labelled (no LLM, no tools, human-driven).
- No other candidate sites found in the repository.

**Self-check output**

```
labels: 5 positive: 0 negative: 5 uncertain: 0 problems: 0
```

**Questions for the repository owner**

none

```json
{
  "corpus": "fresh",
  "repo": "byteball/counterstake-bridge",
  "labels": [
    {
      "id": "L0001",
      "file": "aas/test/export.test.oscript.js",
      "line_start": 19,
      "line_end": 21,
      "anchor_line": 19,
      "anchor": ".with.agent({ export_base: path.join(__dirname, '../export.oscript') })",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "Obyte autonomous agent (smart contract) registration in aa-testkit under test path; not an LLM agent"
    },
    {
      "id": "L0002",
      "file": "aas/test/export-assistant.test.oscript.js",
      "line_start": 23,
      "line_end": 28,
      "anchor_line": 23,
      "anchor": ".with.agent({ export_base: path.join(__dirname, '../export.oscript') })",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "Obyte autonomous agent (smart contract) registration in aa-testkit under test path; not an LLM agent"
    },
    {
      "id": "L0003",
      "file": "aas/test/import.test.oscript.js",
      "line_start": 19,
      "line_end": 21,
      "anchor_line": 19,
      "anchor": ".with.agent({ import_base: path.join(__dirname, '../import.oscript') })",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "Obyte autonomous agent (smart contract) registration in aa-testkit under test path; not an LLM agent"
    },
    {
      "id": "L0004",
      "file": "aas/test/import-assistant.test.oscript.js",
      "line_start": 41,
      "line_end": 46,
      "anchor_line": 41,
      "anchor": ".with.agent({ import_base: path.join(__dirname, '../import.oscript') })",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "Obyte autonomous agent (smart contract) registration in aa-testkit under test path; not an LLM agent"
    },
    {
      "id": "L0005",
      "file": "aas/test/import-assistant-forward.test.oscript.js",
      "line_start": 41,
      "line_end": 48,
      "anchor_line": 41,
      "anchor": ".with.agent({ import_base: path.join(__dirname, '../import.oscript') })",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "Obyte autonomous agent (smart contract) registration in aa-testkit under test path; not an LLM agent"
    }
  ]
}
```