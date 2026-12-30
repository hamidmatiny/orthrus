**Search log**

- openai: 0 files  
- anthropic: 0 files  
- ChatAnthropic: 0 files  
- ChatOpenAI: 0 files  
- ChatOllama: 0 files  
- ChatXAI: 0 files  
- xai: 0 files  
- grok: 0 files  
- ollama: 0 files  
- gemini: 0 files  
- genai: 0 files  
- bedrock: 0 files  
- azure: 0 files  
- mistral: 0 files  
- groq: 0 files  
- openrouter: 0 files  
- init_chat_model: 0 files  
- litellm: 0 files  
- bind_tools: 0 files  
- bindTools: 0 files  
- tools=: 0 files  
- tools:: 3 files (`docs/examples/07_html_a_markdown.py`, `tests/test_seed_failures.py`, `web/landing/static/SKILL.md`)  
- tool_calls: 0 files  
- tool_use: 0 files  
- tool_result: 0 files  
- ToolMessage: 0 files  
- ToolNode: 0 files  
- @tool: 0 files (literal `@tool`; `@server.tool` appears 12 times in the two MCP server modules)  
- function_call: 0 files  
- langgraph: 0 files  
- StateGraph: 0 files  
- create_react_agent: 0 files  
- create_agent: 0 files  
- AgentExecutor: 0 files  
- crewai: 0 files  
- Agent(: 0 files  
- Runner.run: 0 files  
- LlmAgent: 0 files  
- autogen: 0 files  
- semantic_kernel: 0 files  
- agent_framework: 0 files  
- pydantic_ai: 0 files  
- smolagents: 0 files  
- llama_index: 0 files  
- strands: 0 files  
- mastra: 0 files  
- generateText: 0 files  
- streamText: 0 files  
- langchain4j: 0 files  
- spring.ai: 0 files  
- langchaingo: 0 files  
- Agent CLI modes (`claude -p`, `codex exec`, `gemini -p`, `copilot -p`, `kimi --print`): 0  
- CI agent actions (`anthropics/claude-code-action`, `openai/codex-action`, `google-github-actions/run-gemini-cli`, `copilot-setup-steps`): 0  
- `mcp.json` / `.mcp.json` / `mcp_config.json` / `claude_desktop_config.json` / real client-read config files: 0  
- `mcpServers` string: present only in docs/CHANGELOG/README/SKILL.md/templates (not client config paths)  
- Kubernetes / Terraform agent workloads: 0  

**Decisions**

- `src/bytecrawl/mcp_server.py:74` `server = MCPServer(...)` + six `@server.tool` registrations → **negative** (D2, tool_provider): MCP *server* that exposes scraping tools; no model client and no autonomous loop in this repo.  
- `src/bytecrawl/mcp_http.py:119` same pattern (hosted/HTTP variant) → **negative** (D2, tool_provider).  
- `web/mcp/mcp_app.py` → not labelled: thin ASGI entrypoint that only imports `create_app`; no model/tools/loop of its own.  
- `web/landing/static/SKILL.md:193` and `:502` embedded `{"mcpServers": ...}` examples → **negative** (D2): documentation/template text, not a path an MCP client reads.  
- `web/landing/templates/docs.html` mcpServers HTML snippet → not labelled (same template reason; SKILL.md already covers the pattern).  
- `docs/examples/07_html_a_markdown.py` “Two tools:” → not labelled: plain markdownify/trafilatura demo, no LLM client or agent loop.  
- All `tests/*` MCP listing/error tests → not labelled (test paths are negative by rule D2).  
- README/CHANGELOG/`claude mcp add ...` examples → not labelled: docs instructing users how to *attach* this MCP server to an external agent CLI; no in-repo agent launch.  
- CI workflows → not labelled: lint/typecheck/test/publish only; no agent actions or agent CLI runs.  
- No framework agents, hand-written tool loops, agent-CLI launches, client MCP configs, k8s agent workloads, or managed cloud agents found.

**Self-check output**

```
labels: 4 positive: 0 negative: 4 uncertain: 0 problems: 0
```

**Questions for the repository owner**

none

**JSON**

```json
{
  "corpus": "fresh",
  "repo": "abrahamperz/ByteCrawl",
  "labels": [
    {
      "id": "L0001",
      "file": "src/bytecrawl/mcp_server.py",
      "line_start": 74,
      "line_end": 84,
      "anchor_line": 74,
      "anchor": "server = MCPServer(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "MCP server implementation that exposes tools to external agents; tool_provider, not an agent"
    },
    {
      "id": "L0002",
      "file": "src/bytecrawl/mcp_http.py",
      "line_start": 119,
      "line_end": 128,
      "anchor_line": 119,
      "anchor": "server = MCPServer(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "Hosted MCP server implementation (tool_provider); no model client or autonomous loop"
    },
    {
      "id": "L0003",
      "file": "web/landing/static/SKILL.md",
      "line_start": 193,
      "line_end": 193,
      "anchor_line": 193,
      "anchor": "{\"mcpServers\": {\"bytecrawl\": {\"url\": \"https://bytecrawl.vercel.app/mcp\"}}}",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "Documentation/template example of client config, not a location an MCP client actually reads"
    },
    {
      "id": "L0004",
      "file": "web/landing/static/SKILL.md",
      "line_start": 502,
      "line_end": 502,
      "anchor_line": 502,
      "anchor": "{\"mcpServers\": {\"bytecrawl\": {\"url\": \"https://bytecrawl.vercel.app/mcp\"}}}",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "Second documentation example of mcpServers config; not a client-read config file"
    }
  ]
}
```