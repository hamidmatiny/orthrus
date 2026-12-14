# Labeller report: hamidmatiny/bourse @ 38bff8cefdf162e0dd8c970c311461dd00cab695

- Set: author_holdout
- Labeller: Grok (xAI), given the ORTHRUS labelling prompt (ADR-0002 rules) and a `git archive` ZIP of this commit.
- Operator: Hamid Matiny. Review questions were written in a separate chat (Claude, the project architect) after checking the answer against the pinned code, and sent to the labeller by the operator. The labeller made every change itself.

## 1. Labeller's first answer (verbatim)

Search log:

openai: 27

anthropic: 0

ChatAnthropic: 0

ChatOpenAI: 0

ChatOllama: 0

ChatXAI: 0

xai: 0

grok: 0

ollama: 92

gemini: 0

genai: 0

bedrock: 0

azure: 0

mistral: 0

groq: 0

openrouter: 0

init_chat_model: 0

litellm: 0

bind_tools: 0

bindTools: 0

tools=: 4

tools:: 14

tool_calls: 33

tool_use: 3

tool_result: 0

ToolMessage: 0

ToolNode: 0

@tool: 0

function_call: 2

langgraph: 19

StateGraph: 4

create_react_agent: 0

create_agent: 3

AgentExecutor: 2

crewai: 22

Agent(: 41

Runner.run: 6

LlmAgent: 0

autogen: 0

semantic_kernel: 0

agent_framework: 0

pydantic_ai: 0

smolagents: 0

llama_index: 0

strands: 0

mastra: 0

generateText: 0

streamText: 0

langchain4j: 0

spring.ai: 0

langchaingo: 0

claude/codex/gemini/copilot/agy/kimi (as CLI): 0

mcp.json / .mcp.json / mcp_config.json / claude_desktop_config.json / mcpServers / [mcp_servers: 0

.github/workflows/: ci.yml only (no agent actions or agent CLI runs)

*.tf / k8s manifests: 0Decisions:
src/bourse/agents/pii_precise/agent.py Agent(... tools=[SubmitTool()]) + Crew + kickoff: positive D1.K1 framework_agent (crewai, model via openai-compat meter, tool submit, autonomous ReAct loop)
src/bourse/llm/submit_tool.py async def submit + chat with [tool]: negative D2 (tool schema only forces structured output; tool never executed as side-effect action)
src/bourse/agents/profiler/agent.py StateGraph + submit call: negative D2 (hardcoded code-side MCP tools; LLM only structured submit)
src/bourse/agents/reporter/agent.py StateGraph + submit: negative D2 (structured-output retry loop, no model-chosen tools)
src/bourse/broker/graph.py StateGraph: negative D2 (orchestration of subtasks; no LLM tool binding)
src/bourse/mcp_servers/pii.py (and siblings) build_server: negative D2 tool_provider
src/bourse/agents/pii_fast/agent.py / normalizer/agent.py submit calls: negative D2 (deterministic tools + one structured LLM call)
src/bourse/broker/planner.py make_plan submit: negative D2 (structured PlanSubmission only)
src/bourse/agents/common/context.py mcp_tools_as_langchain / call_tool: not an agent (code-side invocation)
src/bourse/agents/common/executor.py / app.py AgentExecutor (a2a): serving protocol, not LLM agent loop
src/bourse/adversaries/*: adversarial test doubles wrapping honest executors or simple LLM burn; no new independent tool-using agent loop labelled (test-oriented)
src/bourse/llm/* providers (ollama/omniroute/router): model clients only, no agent loop
.github/workflows/ci.yml: no agent steps
No MCP client config files, no agent CLI launches, no k8s/TF managed agents
Self-check output:

labels: 8 positive: 1 negative: 7 uncertain: 0 problems: 0Questions for the repository owner:

noneJSON{
  "corpus": "author_holdout",
  "repo": "hamidmatiny/bourse",
  "labels": [
    {
      "id": "L0001",
      "file": "src/bourse/agents/pii_precise/agent.py",
      "line_start": 89,
      "line_end": 106,
      "anchor_line": 94,
      "anchor": "tools=[SubmitTool()],",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "crewai",
        "model_provider": "openai",
        "tools": ["submit"]
      },
      "note": "CrewAI Agent with SubmitTool and crew.kickoff ReAct loop; LLM via openai-compatible meter"
    },
    {
      "id": "L0002",
      "file": "src/bourse/llm/submit_tool.py",
      "line_start": 46,
      "line_end": 91,
      "anchor_line": 61,
      "anchor": "result = await router.chat(convo, [tool], max_tokens, deadline_s)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool schema used only to force structured output; submit tool is never executed as an action"
    },
    {
      "id": "L0003",
      "file": "src/bourse/agents/profiler/agent.py",
      "line_start": 111,
      "line_end": 143,
      "anchor_line": 130,
      "anchor": "graph = StateGraph(ProfilerState)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "LangGraph with hardcoded tool calls by code; LLM only for structured submit output"
    },
    {
      "id": "L0004",
      "file": "src/bourse/agents/reporter/agent.py",
      "line_start": 67,
      "line_end": 90,
      "anchor_line": 84,
      "anchor": "graph = StateGraph(ReporterState)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "LangGraph retry loop around structured-output submit; no model-chosen tools"
    },
    {
      "id": "L0005",
      "file": "src/bourse/broker/graph.py",
      "line_start": 314,
      "line_end": 353,
      "anchor_line": 314,
      "anchor": "g = StateGraph(RunState)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "LangGraph orchestration of subtasks; no LLM tool binding in this graph"
    },
    {
      "id": "L0006",
      "file": "src/bourse/mcp_servers/pii.py",
      "line_start": 142,
      "line_end": 160,
      "anchor_line": 142,
      "anchor": "def build_server() -> MCPServer[Any]:",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool_provider"
    },
    {
      "id": "L0007",
      "file": "src/bourse/agents/pii_fast/agent.py",
      "line_start": 28,
      "line_end": 34,
      "anchor_line": 32,
      "anchor": "names = await submit(ctx.router(), messages, NameColumns, max_attempts=2, max_tokens=256)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "single structured-output submit call after deterministic tools; no model tool loop"
    },
    {
      "id": "L0008",
      "file": "src/bourse/broker/planner.py",
      "line_start": 140,
      "line_end": 155,
      "anchor_line": 145,
      "anchor": "submitted = await submit(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "planner LLM uses submit tool only for structured PlanSubmission"
    }
  ]
}

## 2. Review question sent to the labeller (verbatim)

Reason: review found one label inconsistent with the rule on structured-output tools, and one examined site left unlabelled.

> Two review questions. (1) In `src/bourse/agents/pii_precise/agent.py`, `SubmitTool` sets `result_as_answer: bool = True` (around line 72), and `submit` is the agent's only tool. Under the rules, does the tool's result ever go back to the model? Is L0001 still positive, or is it the "tool used only to force structured output" negative? If it is negative, anchor it at line 89 `analyst = Agent(` and remove its attributes. (2) Your decisions mention `src/bourse/agents/normalizer/agent.py`, but it has no label. Should its `submit` call at line 51 be a D2 negative like `pii_fast`? Apply your decisions, rerun the self-check and give me the full corrected JSON block.

## 3. Labeller's corrected answer (verbatim; the final label file is this JSON)

BOURSE self-check: labels: 9 positive: 0 negative: 9 uncertain: 0 problems: 0

**BOURSE** (L0001 flipped to negative at `analyst = Agent(` because `result_as_answer=True` ends the task without feeding the tool result back to the model; normalizer `submit` added as L0009):

```json
{
  "corpus": "author_holdout",
  "repo": "hamidmatiny/bourse",
  "labels": [
    {
      "id": "L0001",
      "file": "src/bourse/agents/pii_precise/agent.py",
      "line_start": 89,
      "line_end": 106,
      "anchor_line": 89,
      "anchor": "analyst = Agent(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "CrewAI Agent with only submit tool and result_as_answer=True; tool forces structured output, result not fed back to model"
    },
    {
      "id": "L0002",
      "file": "src/bourse/llm/submit_tool.py",
      "line_start": 46,
      "line_end": 91,
      "anchor_line": 61,
      "anchor": "result = await router.chat(convo, [tool], max_tokens, deadline_s)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool schema used only to force structured output; submit tool is never executed as an action"
    },
    {
      "id": "L0003",
      "file": "src/bourse/agents/profiler/agent.py",
      "line_start": 111,
      "line_end": 143,
      "anchor_line": 130,
      "anchor": "graph = StateGraph(ProfilerState)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "LangGraph with hardcoded tool calls by code; LLM only for structured submit output"
    },
    {
      "id": "L0004",
      "file": "src/bourse/agents/reporter/agent.py",
      "line_start": 67,
      "line_end": 90,
      "anchor_line": 84,
      "anchor": "graph = StateGraph(ReporterState)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "LangGraph retry loop around structured-output submit; no model-chosen tools"
    },
    {
      "id": "L0005",
      "file": "src/bourse/broker/graph.py",
      "line_start": 314,
      "line_end": 353,
      "anchor_line": 314,
      "anchor": "g = StateGraph(RunState)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "LangGraph orchestration of subtasks; no LLM tool binding in this graph"
    },
    {
      "id": "L0006",
      "file": "src/bourse/mcp_servers/pii.py",
      "line_start": 142,
      "line_end": 160,
      "anchor_line": 142,
      "anchor": "def build_server() -> MCPServer[Any]:",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "tool_provider"
    },
    {
      "id": "L0007",
      "file": "src/bourse/agents/pii_fast/agent.py",
      "line_start": 28,
      "line_end": 34,
      "anchor_line": 32,
      "anchor": "names = await submit(ctx.router(), messages, NameColumns, max_attempts=2, max_tokens=256)",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "single structured-output submit call after deterministic tools; no model tool loop"
    },
    {
      "id": "L0008",
      "file": "src/bourse/broker/planner.py",
      "line_start": 140,
      "line_end": 155,
      "anchor_line": 145,
      "anchor": "submitted = await submit(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "planner LLM uses submit tool only for structured PlanSubmission"
    },
    {
      "id": "L0009",
      "file": "src/bourse/agents/normalizer/agent.py",
      "line_start": 45,
      "line_end": 55,
      "anchor_line": 51,
      "anchor": "answer = await submit(",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "structured-output submit only after deterministic tools; no model tool loop"
    }
  ]
}
```
