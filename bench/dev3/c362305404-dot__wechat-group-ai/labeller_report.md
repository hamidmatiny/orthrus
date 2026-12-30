**Search log:**
- openai: files=9 lines=36
- anthropic: files=0 lines=0
- ChatAnthropic: files=0 lines=0
- ChatOpenAI: files=0 lines=0
- ChatOllama: files=0 lines=0
- ChatXAI: files=0 lines=0
- xai: files=0 lines=0
- grok: files=0 lines=0
- ollama: files=1 lines=1
- gemini: files=8 lines=29
- genai: files=0 lines=0
- bedrock: files=0 lines=0
- azure: files=0 lines=0
- mistral: files=0 lines=0
- groq: files=0 lines=0
- openrouter: files=0 lines=0
- init_chat_model: files=0 lines=0
- litellm: files=0 lines=0
- bind_tools: lines=0
- bindTools: lines=0
- tools=: lines=0
- tools:: lines=0
- tool_calls: lines=0
- tool_use: lines=0
- tool_result: lines=15
- ToolMessage: lines=0
- ToolNode: lines=0
- @tool: lines=0
- function_call: lines=0
- langgraph: lines=0
- StateGraph: lines=0
- create_react_agent: lines=0
- create_agent: lines=0
- AgentExecutor: lines=0
- crewai: lines=0
- Agent(: lines=3
- Runner.run: lines=0
- LlmAgent: lines=0
- autogen: lines=0
- semantic_kernel: lines=0
- agent_framework: lines=0
- pydantic_ai: lines=0
- smolagents: lines=0
- llama_index: lines=0
- strands: lines=0
- mastra: lines=0
- generateText: lines=0
- streamText: lines=0
- langchain4j: lines=0
- spring.ai: lines=0
- langchaingo: lines=0
- claude: lines=2
- codex: lines=0
- gemini: lines=29
- copilot: lines=8
- agy: lines=0
- kimi: lines=7
- mcp.json / .mcp.json / mcp_config.json / claude_desktop_config.json / mcpServers / [mcp_servers: lines=0
- CI workflows: `.github/workflows/ci.yml`, `release.yml` (syntax/import checks + PyInstaller; no agent actions)
- *.tf / k8s agent workloads / Bedrock/Vertex managed agents: none

**Decisions:**
- `agent_engine.py` `run_agent` loop (`raw_reply = call_model(conv)` + JSON `action` tools executed and results appended to `conv`): **positive** `framework_agent` D1.K1 — model client + prompt-protocol tools + autonomous feedback loop.
- `server.py` / `scheduler.py` callers of `run_agent`: not labelled (agent is defined at the loop site).
- `llm_client.py` `chat_analyze` / `_invoke`: **negative** D2 — single multimodal chat call, no tools.
- `reply_engine.py` `_evaluate_bot_turn` structured decision call: **negative** D2 — one JSON decision; KB/ledger retrieval is code-side, not model-chosen tools in a loop.
- `reply_engine.py` `humanize_for_wechat`: **negative** D2 — single rewrite call, no tools.
- `llm_client.py` `test_connection` / provider tables / vision probes: not labelled (trivial single calls).
- README Ollama roadmap mention, `sales_copilot` preset id, UI “Agent” CSS/copy, CI compile/import steps: not labelled (docs/UI/non-agent CI).
- No MCP configs, agent CLIs, CI agent actions, k8s, or managed cloud agents.

**Self-check output:**
```
labels: 4 positive: 1 negative: 3 uncertain: 0 problems: 0
```

**Questions for the repository owner:**
none

```json
{
  "corpus": "fresh",
  "repo": "c362305404-dot/wechat-group-ai",
  "labels": [
    {
      "id": "L0001",
      "file": "agent_engine.py",
      "line_start": 323,
      "line_end": 479,
      "anchor_line": 325,
      "anchor": "raw_reply = call_model(conv)",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "unknown",
        "tools": ["export_csv", "query_messages", "read_ledger", "read_media_detail", "upsert_ledger"]
      },
      "note": "hand-written prompt-protocol tool loop; tools chosen via JSON action and results fed back into conv"
    },
    {
      "id": "L0002",
      "file": "llm_client.py",
      "line_start": 630,
      "line_end": 656,
      "anchor_line": 643,
      "anchor": "answer = _invoke(user_text, all_images)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "single chat_analyze LLM call with no tools and no autonomous tool loop"
    },
    {
      "id": "L0003",
      "file": "reply_engine.py",
      "line_start": 843,
      "line_end": 858,
      "anchor_line": 851,
      "anchor": "raw = llm_client._call_openai_compat(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "bot decision is one structured JSON LLM call; KB is retrieved by code before the call, not by model-chosen tools in a loop"
    },
    {
      "id": "L0004",
      "file": "reply_engine.py",
      "line_start": 477,
      "line_end": 496,
      "anchor_line": 486,
      "anchor": "raw = llm_client._call_openai_compat(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "humanize_for_wechat is a single rewrite LLM call with no tools"
    }
  ]
}
```