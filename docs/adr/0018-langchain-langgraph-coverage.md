# ADR-0018: LangChain, LangGraph and Deep Agents coverage (F04)

## Context

The K1 framework signatures (ADR-0010 O3) cover one LangChain entry point per language: `create_agent` (Python) and `createAgent` (JS), both from the `langchain` package. That package family documents more entry points that build a model-plus-tools loop, and code written in the past few years uses them widely:

- **LangGraph prebuilt ReAct agent:** `create_react_agent(model, tools)` from `langgraph.prebuilt`, and `createReactAgent({ llm, tools })` from `@langchain/langgraph/prebuilt`. Both are deprecated in favour of `create_agent`, but still shipped.
- **Classic agent executor:**
  - Python: `AgentExecutor(agent=…, tools=…)`, `AgentExecutor.from_agent_and_tools(…)` and `initialize_agent(tools, llm, …)`, from `langchain.agents` before LangChain 1.0 and from `langchain_classic.agents` after it.
  - JS: `new AgentExecutor({ agent, tools })` and `initializeAgentExecutorWithOptions(tools, llm, …)` from `langchain/agents`.
- **Deep Agents:** `create_deep_agent(model, tools, …)` (Python) and `createDeepAgent({ model, tools, … })` (JS), from `deepagents`. A deep agent has built-in file and task tools even with no `tools` argument.

Also, `create_agent(model, tools)` takes `tools` as its second positional parameter, but the entry read only the `tools=` keyword.

On dev and dev-2, one LangChain-family positive is missed (a `createDeepAgent` call). This is fix F04 of Phase 5. It must be general: the entries come from the vendors' documentation and source, not from that one repository.

## Options considered

1. **Add one policy entry per documented entry point (chosen).** Each entry comes from the vendor reference or source, with the documented positional index of `tools` where there is one. Deep Agents entries are marked `builtin_actions`, because the vendor documents built-in tools. No matcher code changes: the K1 matcher is shared (ADR-0010 O3).
2. **Treat any `langchain*`/`langgraph*` import plus a `tools` list as an agent.** Rejected. It would report `bind_tools` calls with no loop (ADR-0002 D2: one model call with tools is not an agent), `ToolNode` definitions and test helpers.
3. **Model LangGraph graphs (`StateGraph` with a `ToolNode` and a conditional edge back to the model).** Deferred. It needs graph-shape analysis across statements. No dev or dev-2 label needs it, so there is nothing to measure it against.

## Decision

Option 1.
- **New entries:** `py-langgraph-react-agent`, `py-langchain-agent-executor`, `py-langchain-initialize-agent` and `py-deepagents`; `ts-langgraph-react-agent`, `ts-langchain-agent-executor`, `ts-langchain-initialize-agent` and `ts-deepagents`.
- **Positional tools only where documented.** The executors take keyword or object arguments only. The `initialize…` functions take `tools` first, so they are separate entries with `tool_arg_index: 0`. One entry for both would read an executor's options object as its tool list.
- **Changed entry:** `py-langchain-create-agent` also reads positional `tools`.
- **Framework name:** every entry reports `langchain`. The ADR-0007 vocabulary has no separate name for LangGraph or Deep Agents. Both are LangChain projects built on the same runtime.
- **Bare names resolve to their import** (existing matcher rule). So `langchain.agents.create_react_agent`, the classic constructor that returns a runnable with no loop, does not match the LangGraph entry.

## Consequences

- Each new API has a positive and a negative test, and a named break shows each test failing.
- The F04 line in `bench/results/dev_deltas.jsonl` gives the deltas. Because only one dev-2 label is of this kind, the measured gain is small and comes from one repository. The coverage is broader than the dev sets can show. The per-repository average makes the one-repository source visible.
- LangGraph graphs built by hand (`StateGraph` with a `ToolNode`) are still missed, and so are Deep Agents sub-agent specs written as plain objects.

## Sources

- LangChain, `create_agent` reference, https://reference.langchain.com/python/langchain/agents/factory/create_agent, accessed 2026-12-11.
- LangGraph, `create_react_agent` source, https://github.com/langchain-ai/langgraph/blob/main/libs/prebuilt/langgraph/prebuilt/chat_agent_executor.py, accessed 2026-12-11.
- LangGraph.js, `createReactAgent` source, https://github.com/langchain-ai/langgraphjs/blob/main/libs/langgraph-core/src/prebuilt/react_agent_executor.ts, accessed 2026-12-11.
- LangChain classic, `AgentExecutor` reference, https://reference.langchain.com/python/langchain-classic/agents/agent/AgentExecutor, and `initialize_agent` source, https://github.com/langchain-ai/langchain/blob/master/libs/langchain/langchain_classic/agents/initialize.py, accessed 2026-12-11.
- LangChain.js v0.3, `AgentExecutor` source, https://github.com/langchain-ai/langchainjs/blob/v0.3/langchain/src/agents/executor.ts, and `initializeAgentExecutorWithOptions` source, https://github.com/langchain-ai/langchainjs/blob/v0.3/langchain/src/agents/initialize.ts, accessed 2026-12-11.
- Deep Agents, `create_deep_agent` reference, https://reference.langchain.com/python/deepagents/graph/create_deep_agent, and overviews https://docs.langchain.com/oss/python/deepagents/overview and https://docs.langchain.com/oss/javascript/deepagents/overview, accessed 2026-12-11.
- ADR-0002 (K1, D2), ADR-0007 (vocabulary), ADR-0010 (signatures), ADR-0014 (fix protocol).

## Status

Accepted, 2026-12-11.
