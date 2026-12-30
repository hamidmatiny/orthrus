**Search log**

model clients and SDKs:
- openai: 0
- anthropic: 0
- ChatAnthropic: 0
- ChatOpenAI: 0
- ChatOllama: 0
- ChatXAI: 0
- xai: 0
- grok: 0
- ollama: 0
- gemini: 0
- genai: 0
- bedrock: 0
- azure: 0
- mistral: 0
- groq: 0
- openrouter: 0
- init_chat_model: 0
- litellm: 0

tools and loops:
- bind_tools: 0
- bindTools: 0
- tools=: 0
- tools:: 0
- tool_calls: 0
- tool_use: 0
- tool_result: 0
- ToolMessage: 0
- ToolNode: 0
- @tool: 0
- function_call: 0

agent frameworks:
- langgraph: 0
- StateGraph: 0
- create_react_agent: 0
- create_agent: 0
- AgentExecutor: 0
- crewai: 0
- Agent(: 0
- Runner.run: 0
- LlmAgent: 0
- autogen: 0
- semantic_kernel: 0
- agent_framework: 0
- pydantic_ai: 0
- smolagents: 0
- llama_index: 0
- strands: 0
- mastra: 0
- generateText: 0
- streamText: 0
- langchain4j: 0
- spring.ai: 0
- langchaingo: 0

agent CLIs:
- claude: 0
- codex: 0
- gemini: 0
- copilot: 0
- agy: 0
- kimi: 0

MCP client config files / keys:
- mcp.json / .mcp.json / mcp_config.json / claude_desktop_config.json: 0
- mcpServers / [mcp_servers: 1 (in mcp-config.example.json)

CI (.github/workflows/):
- ci.yml present; no uses: of anthropics/claude-code-action, openai/codex-action, google-github-actions/run-gemini-cli; no copilot-setup-steps.yml; run: steps only invoke selftest.py / demo.py / bench.py / parity_check.mjs

Kubernetes / Terraform:
- *.tf: 0
- agent/deployment manifests: 0

**Decisions**

- mcp-config.example.json:2-9 (`"mcd-mcp": {`) — negative, D2. Template/example MCP client config at repository root (filename ends in .example.json); not a path a client actually reads (.mcp.json, .cursor/mcp.json, etc.).
- skills/mcd-saver-strategist/scripts/mcp_probe.py (McpClient, tools/list, tools/call) — not labelled. Pure MCP Streamable-HTTP probe client (no LLM model client, no autonomous model↔tool loop).
- skills/mcd-saver-strategist/scripts/optimizer.py, demo.py, selftest.py, bench.py, parity_check.mjs — not labelled. Deterministic optimizers / tests / demos; no model client or tool loop.
- skills/mcd-saver-strategist/SKILL.md, references/*, README.md, MCP_INTEGRATION.md, workbuddy.md — not labelled. Skill instructions / documentation that mention “Agent” and MCP tools; prompts and descriptions only.
- .github/workflows/ci.yml (all run:/uses: steps) — not labelled. Ordinary unit/demo/bench/parity jobs; scripts are not D1.K1 agents and no agent-action uses:.
- No framework_agent, ci_agent, k8s_workload or managed_cloud_agent sites exist in the repository.

**Self-check output**

```
labels: 1 positive: 0 negative: 1 uncertain: 0 problems: 0
```

**Questions for the repository owner**

none

**The JSON block**

```json
{
  "corpus": "fresh",
  "repo": "hujjun/mcd-saver-strategist",
  "labels": [
    {
      "id": "L0001",
      "file": "mcp-config.example.json",
      "line_start": 2,
      "line_end": 9,
      "anchor_line": 3,
      "anchor": "\"mcd-mcp\": {",
      "polarity": "negative",
      "kind": "mcp_server_config",
      "rule": "D2",
      "note": "example/template MCP config at repo root, not a client-read path such as .mcp.json or .cursor/mcp.json"
    }
  ]
}
```