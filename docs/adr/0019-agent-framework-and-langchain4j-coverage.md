# ADR-0019: Microsoft Agent Framework and LangChain4j coverage (F05)

## Context

Most missed dev-2 positives are Microsoft Agent Framework agents. The K1 signatures (ADR-0010 O3) know `AsAIAgent` (C#) and `Agent` (Python), but three documented forms are missed:

1. **Tools inside an options object.** `chatClient.AsAIAgent(new ChatClientAgentOptions { ChatOptions = new ChatOptions { Tools = [...] } })`. The tree-sitter front recorded only the options type, not the initializer's contents. Other SDKs pass tools inside an options object in the same way, so the gap is general, not specific to one framework.
2. **The harness agent.** `chatClient.AsHarnessAgent(new HarnessAgentOptions { … })` from `Microsoft.Agents.AI.Harness`.
   - It takes tools only through `ChatOptions.Tools`.
   - By default it also adds a hosted web-search tool and file-memory, todo, agent-mode and skills providers. Each one has its own `Disable…` flag.
   - ADR-0002 counts a framework agent without tools as positive only when the runner gives it built-in actions. So a harness agent is positive unless all five built-ins are turned off and no tools are given. The dev-2 labels follow that rule: L0041 has all five flags set and no tools, and is negative.
3. **The pre-1.0 Python `ChatAgent(chat_client=…, tools=[…])`**, renamed to `Agent` in python-1.0.0b260210. Code pinned to an earlier release still uses it.

For LangChain4j, the tools tutorial documents dynamic tools bound with `.toolProvider(...)`, including MCP through `McpToolProvider`, and the agents tutorial documents `AgenticServices.agentBuilder(...)...tools(...)`. The signatures read only `AiServices.builder(...)...tools(...)`. No dev or dev-2 label uses either missing form, so this half of F05 is coverage the dev sets cannot measure.

This is fix F05 of Phase 5.

## Options considered

1. **Nested option values in the IR, plus two signature fields (chosen).**
   - **IR:** `Value` gains `members`, the key/value pairs of a C# object initializer or a JS/TS object literal, nested. It also gains `truth`, set for a boolean literal.
   - **`tool_paths`:** dotted member paths (for example `ChatOptions.Tools`) that bind tools when the value at that path, inside any argument, is non-empty.
   - **`builtin_off`:** member paths that, when every one of them is the literal `true` in one argument, turn off the signature's built-in actions. This is the same idea as an agent CLI's `tools_off` (ADR-0016).

   Every SDK that nests tools in options gets the same reading.
2. **Count every `AsHarnessAgent` call as an agent, and every `AsAIAgent` call with an options object.** Rejected. It reports the documented chat-wrapper forms (L0041; `AsAIAgent` options without tools, L0023, L0028, L0039) as agents. That breaks ADR-0002 D2 and costs precision.
3. **Resolve an options variable to its initializer elsewhere in the function** (`var o = new HarnessAgentOptions { … }; client.AsHarnessAgent(o)`). Deferred. It needs data flow. When the options come from a variable, a harness agent still counts through its default built-ins (the built-ins are on unless the flags turn them off), and an `AsAIAgent` agent with a variable is missed.

## Decision

Option 1.
- **`cs-agent-framework`:** constructors `AsAIAgent` and `ChatClientAgent`; tools via `tools:` or `ChatOptions.Tools`.
- **New `cs-agent-framework-harness`:** constructor `AsHarnessAgent`; tools via `ChatOptions.Tools`; `builtin_actions` with `builtin_off` = `DisableWebSearch`, `DisableFileMemory`, `DisableTodoProvider`, `DisableAgentModeProvider` and `DisableAgentSkillsProvider`.
  - The vendor source ties only `DisableWebSearch` to a callable tool. It describes the other four as context providers.
  - Built-ins count as off only when all five flags are set. Reading the four providers as tool sources is the conservative choice: it matches the labelled ground truth, and a harness agent with web search off but memory and todos on is still treated as an agent.
- **`py-agent-framework`:** also `ChatAgent`.
- **`java-langchain4j-aiservices`:** also reads `.toolProvider(...)`.
- **New `java-langchain4j-agentic`:** `AgenticServices.agentBuilder` with `.tools(...)` or `.toolProvider(...)`.

## Consequences

- Each new API has positive and negative tests, and named breaks show each test failing.
- The F05 line gives the deltas. Most of the dev-2 gain comes from one repository (`elbruno/mafclaw`). The per-repository average shows how much smaller the gain is per repository.
- Python `as_agent(...)` on a chat client is not matched. It is a method on an object the matcher cannot resolve to an import without type information.
- An options object built in a variable and then passed in is read only through the harness default built-ins.

## Sources

- Microsoft Agent Framework, `ChatClientExtensions.cs` (`AsAIAgent` overloads), https://github.com/microsoft/agent-framework/blob/main/dotnet/src/Microsoft.Agents.AI/ChatClient/ChatClientExtensions.cs, and `ChatClientAgentOptions.cs`, https://github.com/microsoft/agent-framework/blob/main/dotnet/src/Microsoft.Agents.AI/ChatClient/ChatClientAgentOptions.cs, accessed 2026-12-11.
- Microsoft Agent Framework, `ChatClientHarnessExtensions.cs` and `HarnessAgentOptions.cs`, https://github.com/microsoft/agent-framework/tree/main/dotnet/src/Microsoft.Agents.AI.Harness, and "Harness" quick start, https://learn.microsoft.com/en-us/agent-framework/get-started/harness, accessed 2026-12-11.
- Microsoft Agent Framework, "Python 2026 significant changes" (`ChatAgent` renamed to `Agent`), https://learn.microsoft.com/en-us/agent-framework/support/upgrade/python-2026-significant-changes, accessed 2026-12-11.
- LangChain4j, "Tools" (`.tools`, `.toolProvider`), https://docs.langchain4j.dev/tutorials/tools, "Agents" (`AgenticServices.agentBuilder`), https://docs.langchain4j.dev/tutorials/agents, and "MCP" (`McpToolProvider`), https://docs.langchain4j.dev/tutorials/mcp, accessed 2026-12-11.
- ADR-0002 (K1, D2), ADR-0010 (signatures), ADR-0014 (fix protocol), ADR-0016 (`tools_off`).

## Status

Accepted, 2026-12-11.
