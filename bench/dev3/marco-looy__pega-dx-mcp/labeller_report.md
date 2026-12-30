**Search log:**

- `openai`: 0
- `anthropic`: 1
- `ChatAnthropic|ChatOpenAI|ChatOllama|ChatXAI`: 0
- `xai|grok`: 0
- `ollama|gemini|genai|bedrock|azure|mistral|groq|openrouter`: 12 (all doc/keyword/hash false positives; no SDKs)
- `init_chat_model|litellm`: 0
- `bind_tools|bindTools|tools=|tools:|tool_calls|tool_use|tool_result|ToolMessage|ToolNode|@tool|function_call`: 13–15 (MCP server tool list/execute handlers and registry messages only)
- `langgraph|StateGraph|create_react_agent|create_agent|AgentExecutor|crewai|Agent(|Runner.run|LlmAgent|autogen|semantic_kernel|agent_framework|pydantic_ai|smolagents|llama_index|strands|mastra|generateText|streamText|langchain4j|spring.ai|langchaingo`: 0
- CLI names `claude|codex|gemini|copilot|agy|kimi` as programs: 0 (only README docs for `claude mcp add-json` config helper)
- `mcp.json|.mcp.json|mcp_config|claude_desktop|mcpServers|[mcp_servers`: 3 (all inside README.md example JSON blocks)
- CI `.github/workflows/`: 1 file (`npm-publish.yml`); 0 agent actions / agent CLI runs / `copilot-setup-steps`
- `*.tf` / k8s manifests / managed agent resources: 0

**Decisions:**

- `src/index.js` L16 `new Server(...)` (MCP SDK server with ListTools/CallTool handlers): negative, MCP server implementation (`tool_provider`), not an LLM agent with model+tools+autonomous loop.
- README.md three `"mcpServers"` / `"pega-dx-mcp"` blocks (L71, L89, L130): negative, documentation/templates only; not configs at paths any MCP client reads from this repo.
- README `claude mcp add-json ...` lines: not labelled (client config install helper, not agent-mode CLI launch).
- All `tools:` / tool-registry / tool-loader hits: part of the MCP server tool surface; covered by the index.js negative.
- package.json / package-lock / CHANGELOG / sample-*.md GenAI/Agent keyword mentions: prompts/docs only, not labelled.
- `.github/workflows/npm-publish.yml`: plain npm publish CI, no agent steps.
- No framework agents, no real MCP client configs, no CI agents, no k8s workloads, no managed cloud agents anywhere in the tree.

**Self-check output:**
```
labels: 4 positive: 0 negative: 4 uncertain: 0 problems: 0
```

**Questions for the repository owner:**  
none

```json
{
  "corpus": "fresh",
  "repo": "marco-looy/pega-dx-mcp",
  "labels": [
    {
      "id": "L0001",
      "file": "src/index.js",
      "line_start": 16,
      "line_end": 26,
      "anchor_line": 16,
      "anchor": "this.server = new Server(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool_provider; MCP server implementation that exposes tools to clients, not an agent that calls an LLM"
    },
    {
      "id": "L0002",
      "file": "README.md",
      "line_start": 70,
      "line_end": 82,
      "anchor_line": 71,
      "anchor": "\"pega-dx-mcp\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "documentation example of MCP client config in README, not a config file a client actually reads"
    },
    {
      "id": "L0003",
      "file": "README.md",
      "line_start": 88,
      "line_end": 100,
      "anchor_line": 89,
      "anchor": "\"pega-dx-mcp\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "documentation example of local MCP client config in README, not a config file a client actually reads"
    },
    {
      "id": "L0004",
      "file": "README.md",
      "line_start": 129,
      "line_end": 150,
      "anchor_line": 130,
      "anchor": "\"pega-dx-mcp\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "documentation example of MCP client config with tool category toggles in README, not a real client config"
    }
  ]
}
```