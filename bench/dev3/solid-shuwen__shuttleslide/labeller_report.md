**Search log:**

- openai: 51 hits in 22 files
- anthropic: 0 hits
- ChatAnthropic: 0 hits
- ChatOpenAI: 0 hits
- ChatOllama: 0 hits
- ChatXAI: 0 hits
- xai: 0 hits
- grok: 0 hits
- ollama: 3 hits in 3 files
- gemini: 1 hits in 1 files
- genai: 0 hits
- bedrock: 0 hits
- azure: 2 hits in 1 files
- mistral: 0 hits
- groq: 0 hits
- openrouter: 0 hits
- init_chat_model: 0 hits
- litellm: 0 hits
- bind_tools: 0 hits
- bindTools: 0 hits
- tools=: 22 hits
- tools:: 19 hits
- tool_calls: 50 hits
- tool_use: 0 hits
- tool_result: 0 hits
- ToolMessage: 0 hits
- ToolNode: 0 hits
- @tool: 14 hits
- function_call: 0 hits
- langgraph: 1 hits
- StateGraph: 0 hits
- create_react_agent: 0 hits
- create_agent: 0 hits
- AgentExecutor: 0 hits
- crewai: 0 hits
- Agent(: 0 hits
- Runner.run: 0 hits
- LlmAgent: 0 hits
- autogen: 0 hits
- semantic_kernel: 0 hits
- agent_framework: 0 hits
- pydantic_ai: 0 hits
- smolagents: 0 hits
- llama_index: 0 hits
- strands: 0 hits
- mastra: 0 hits
- generateText: 0 hits
- streamText: 0 hits
- langchain4j: 0 hits
- spring.ai: 0 hits
- langchaingo: 0 hits
- claude: 27 hits
- codex: 0 hits
- gemini: 1 hits
- copilot: 2 hits
- agy: 0 hits
- kimi: 1 hits
- MCP config files (mcp.json, .mcp.json, mcp_config.json, claude_desktop_config.json, mcpServers, [mcp_servers): 0 hits
- .github/workflows/: none present
- *.tf / k8s agent workloads / Bedrock Agents / Vertex Agent Engine: 0 hits

**Decisions:**

- `src/shuttleslide/agent/nodes/outline_planner.py:57` — positive D1.K1: hand-written loop (chat_with_tools → dispatch → append tool result → retry)
- `src/shuttleslide/agent/nodes/outline_planner.py:163` — positive D1.K1: same pattern for skeleton_builder
- `src/shuttleslide/agent/nodes/outline_planner.py:285` — positive D1.K1: same pattern for slide_detail_builder
- `src/shuttleslide/agent/nodes/slide_builder.py:89` — positive D1.K1: multi-turn slide_builder loop
- `src/shuttleslide/agent/nodes/slide_builder.py:268` — positive D1.K1: incremental slide_builder loop
- `src/shuttleslide/agent/nodes/theme_designer.py:46` — positive D1.K1: theme_builder loop
- `src/shuttleslide/agent/nodes/image_acquirer.py:218` — positive D1.K1: svg_builder loop in _acquire_svg
- `src/shuttleslide/agent/review/editors/slide_editor.py:214` — positive D1.K1: apply_llm_edit tool loop with set_free_form_html / reject_request
- `src/shuttleslide/agent/review/editors/svg_editor.py:280` — positive D1.K1: apply_llm_edit tool loop with set_svg / reject_request
- `src/shuttleslide/agent/review/editors/json_editor.py:318` — negative D2: tools=None, JSON structured output only
- `src/shuttleslide/agent/review/interactive_orchestrator.py:1574` — negative D2: tools=None
- `src/shuttleslide/agent/review/interactive_orchestrator.py:1677` — negative D2: tools=None
- `src/shuttleslide/agent/nodes/image_sources/verifier.py:99` — negative D2: single chat_with_vision, no tools
- `src/shuttleslide/agent/nodes/image_sources/describer.py:82` — negative D2: single chat_with_vision, no tools
- `src/shuttleslide/agent/llm/client.py:38` (LLMClient class) — negative D2: client wrapper only
- `src/shuttleslide/agent/llm/client.py:142` (chat_with_tools def) — negative D2: method definition; loops live in callers
- `@tool` registrations in tools/*.py — not labelled (tool definitions, not agents)
- README / docs / skills install mentioning Claude Code, Copilot CLI, Gemini, Kimi — not labelled (docs / skill packaging, no agent CLI launch)
- langgraph mention in state.py comment — not labelled
- azure/Bing mentions — not labelled (image search, not agents)
- tests/ — no agent loops found; ignored per D2
- No MCP configs, CI workflows, k8s/TF agent resources

**Self-check output:**
```
labels: 16 positive: 9 negative: 7 uncertain: 0 problems: 0
```

**Questions for the repository owner:**
none

```json
{
  "corpus": "fresh",
  "repo": "solid-shuwen/shuttleslide",
  "labels": [
    {
      "id": "L0001",
      "file": "src/shuttleslide/agent/nodes/outline_planner.py",
      "line_start": 56,
      "line_end": 110,
      "anchor_line": 57,
      "anchor": "response = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["define_outline"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written tool loop in run_outline_planner; OpenAI-compatible client"
    },
    {
      "id": "L0002",
      "file": "src/shuttleslide/agent/nodes/outline_planner.py",
      "line_start": 162,
      "line_end": 215,
      "anchor_line": 163,
      "anchor": "response = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["define_skeleton"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written tool loop in run_structure_planner"
    },
    {
      "id": "L0003",
      "file": "src/shuttleslide/agent/nodes/outline_planner.py",
      "line_start": 284,
      "line_end": 360,
      "anchor_line": 285,
      "anchor": "response = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["define_slide_detail"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written tool loop in run_slide_detail_generator"
    },
    {
      "id": "L0004",
      "file": "src/shuttleslide/agent/nodes/slide_builder.py",
      "line_start": 88,
      "line_end": 180,
      "anchor_line": 89,
      "anchor": "response = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["finish_slide", "set_free_form_html", "set_slide_background"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written multi-turn tool loop in run_slide_builder"
    },
    {
      "id": "L0005",
      "file": "src/shuttleslide/agent/nodes/slide_builder.py",
      "line_start": 267,
      "line_end": 340,
      "anchor_line": 268,
      "anchor": "response = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["finish_slide", "set_free_form_html", "set_slide_background"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written multi-turn tool loop in run_slide_builder_incremental"
    },
    {
      "id": "L0006",
      "file": "src/shuttleslide/agent/nodes/theme_designer.py",
      "line_start": 45,
      "line_end": 100,
      "anchor_line": 46,
      "anchor": "response = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["define_theme"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written tool loop in run_theme_designer"
    },
    {
      "id": "L0007",
      "file": "src/shuttleslide/agent/nodes/image_acquirer.py",
      "line_start": 217,
      "line_end": 280,
      "anchor_line": 218,
      "anchor": "response = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["set_svg"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written tool loop in _acquire_svg for SVG generation"
    },
    {
      "id": "L0008",
      "file": "src/shuttleslide/agent/review/editors/slide_editor.py",
      "line_start": 212,
      "line_end": 340,
      "anchor_line": 214,
      "anchor": "resp = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["reject_request", "set_free_form_html"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written edit tool loop in SlideEditor.apply_llm_edit"
    },
    {
      "id": "L0009",
      "file": "src/shuttleslide/agent/review/editors/svg_editor.py",
      "line_start": 278,
      "line_end": 420,
      "anchor_line": 280,
      "anchor": "resp = await llm.chat_with_tools(",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "openai",
        "tools": ["reject_request", "set_svg"],
        "credential_refs": ["SHUTTLESLIDE_API_KEY"]
      },
      "note": "hand-written edit tool loop in SvgEditor.apply_llm_edit"
    },
    {
      "id": "L0010",
      "file": "src/shuttleslide/agent/review/editors/json_editor.py",
      "line_start": 317,
      "line_end": 340,
      "anchor_line": 318,
      "anchor": "resp = await llm.chat_with_tools(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "chat_with_tools called with tools=None; structured JSON output only, no tool execution"
    },
    {
      "id": "L0011",
      "file": "src/shuttleslide/agent/review/interactive_orchestrator.py",
      "line_start": 1573,
      "line_end": 1590,
      "anchor_line": 1574,
      "anchor": "resp = await llm.chat_with_tools(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "chat_with_tools with tools=None; no tools bound or executed"
    },
    {
      "id": "L0012",
      "file": "src/shuttleslide/agent/review/interactive_orchestrator.py",
      "line_start": 1676,
      "line_end": 1695,
      "anchor_line": 1677,
      "anchor": "resp = await llm.chat_with_tools(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "chat_with_tools with tools=None; structured output retry only"
    },
    {
      "id": "L0013",
      "file": "src/shuttleslide/agent/nodes/image_sources/verifier.py",
      "line_start": 98,
      "line_end": 110,
      "anchor_line": 99,
      "anchor": "raw = await self.vlm_client.chat_with_vision(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "single vision LLM call with no tools; VLM verification only"
    },
    {
      "id": "L0014",
      "file": "src/shuttleslide/agent/nodes/image_sources/describer.py",
      "line_start": 81,
      "line_end": 95,
      "anchor_line": 82,
      "anchor": "raw = await self.vlm_client.chat_with_vision(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "single vision LLM call with no tools; image description only"
    },
    {
      "id": "L0015",
      "file": "src/shuttleslide/agent/llm/client.py",
      "line_start": 38,
      "line_end": 50,
      "anchor_line": 38,
      "anchor": "class LLMClient:",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "LLM client wrapper only; no tools or autonomous loop at this site"
    },
    {
      "id": "L0016",
      "file": "src/shuttleslide/agent/llm/client.py",
      "line_start": 142,
      "line_end": 160,
      "anchor_line": 142,
      "anchor": "async def chat_with_tools(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "method definition only; callers implement the tool loop"
    }
  ]
}
```