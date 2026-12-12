# ADR-0021: attribute extraction, tool names and model provider (F07)

## Context

F07 of Phase 5 improves two finding attributes (operator decision, 2026-12-11):

- `tools`, "names as declared" (ADR-0002 D4);
- `model_provider`.

Both are scored over true positives only, as an exact-match rate (ADR-0002 D5), and reported apart from P/R/F1. So F07 cannot change any P/R/F1 figure. Its measure is the attribute rate on dev and dev-2.

Before F07 (commit `90875e6`), the mismatches on dev and dev-2 fall into these causes:

| Cause | Example | dev | dev-2 | F07 |
|---|---|---|---|---|
| A tool variable reported instead of the declared name of the tool it holds | `const cancelOrder = tool({ name: 'cancel_order' })`, `judge_tool = FunctionTool(func=evaluator)`, `functiontool.New(functiontool.Config{Name: "open_ticket"})`, `AIFunctionFactory.Create(GetLocalTime, "get_local_time")` | 3 | 11 | fixed |
| Handoff targets reported as tools | `handoffs: [billingSpecialist]` | 1 | 0 | fixed |
| A hosting client ignored, so the provider is guessed from the model name | `AddAzureOpenAIChatCompletion(…)`, `using Azure.AI.Projects` | 2 | 0 | fixed |
| A provider package not in the table | `llama_index.llms.openai`, `langchaingo/llms/openai` | 2 | 0 | fixed |
| A model string passed positionally | `Agent("openai:gpt-…")` (Pydantic AI) | 1 | 0 | fixed |
| A CI action's tool allow-list not read | `claude_args: --allowedTools Bash,Read` | 0 | 4 | fixed |
| Tools declared in another file, in a class's methods, in a literal list held by a variable (`TOOLS = [{"name": …}]`), by a factory the policy does not list, or under another name (a Bedrock action group) | Java `@Tool` classes, raw-SDK `TOOLS` | 10 | 3 | not fixed |
| Provider set by an external configuration default (`base-url` in `application.yml`) | an OpenAI-compatible client pointed at OpenRouter | 0 | 19 | not fixed |
| **All mismatches** (tools plus provider) | | 19 | 37 | |

## Options considered

1. **Per-framework declared-name rules in policy, resolved in one generic step (chosen).** A tool factory is a call that creates a tool. The policy lists each factory with where it keeps the tool's name: a key (`name`, `Name`), a positional argument, or the wrapped function. When a tool value names a variable assigned from a listed factory in the same file, or names a function wrapped by a listed factory inside the agent's own call, the finding reports the factory's declared name. Provider inference gets a "hosting client" table that takes precedence over the model-name prefix. The detectors do not name any framework in code (ADR-0010 O3).
2. **Report every string literal near the tool as a name.** Rejected. It mixes descriptions and parameter names into `tools` and has no rule.
3. **Cross-file and class-method resolution** (follow imports to the module that defines `TOOLS` or the `@Tool` class). Deferred. It needs a repository-wide symbol table, which the per-file IR (ADR-0010 O2) does not have. It is recorded as a limit here.
4. **Read configuration files for a base URL default** (`application.yml`, `.env`). Rejected for F07. It would follow values from files the detector does not link to the code, and on dev-2 it would fit one repository (19 of the 19 cases).

## Decision

Option 1, as data in `policy/surfaces/scope.yaml`, `frameworks.yaml` and `ci.yaml`:

- **`tool_factory` entries.** Each entry has `call` (the dotted tail of the factory call) and one or more of:
  - `name_key`: the name is in this key;
  - `name_arg`: the name is in this positional string argument;
  - `func_key` or `func_arg`: the name is the wrapped function's own name.

  The listed factories are:

  | Factory | Name found in | Source |
  |---|---|---|
  | `tool` | `name` key | OpenAI Agents JS and LangChain JS |
  | `functiontool.New` | `Name` key in `Config` | Google ADK Go |
  | `FunctionTool` | `func` key or the first argument | Google ADK Python; the name is the callable's name |
  | `AIFunctionFactory.Create` | second positional argument, otherwise the method in the first | Microsoft.Extensions.AI |

- **How the name is resolved.** A tool reference is renamed only when it is one of:
  - a variable assigned from a listed factory in the same file;
  - an argument of a listed factory call inside the agent's own call span.

  Every other reference keeps its current name. So a factory the policy does not list changes nothing.
- **`handoff_keys` on a framework signature.** A non-empty handoff list still counts as a binding, as it did when `handoffs` was a tool key, but its entries are not tool names. The SDK presents a handoff to the model as a transfer tool, but its target is another agent, and ADR-0002 D4's `tools` lists the tools the code declares; the dev label for a handoff-only agent has `tools: []`. This applies to the OpenAI Agents Python and JS entries.
- **`model_arg_index` on a framework signature.** The model string is read from this positional argument when no model key is set (Pydantic AI `Agent("openai:…")`).
- **`provider_host` entries** (a `module` or a `call`). They decide the provider before the model-name prefix and the signature's default. A gpt model served through Azure is `azure`, which is how ADR-0002 labels it.
  - Hosting modules: `Azure.AI.OpenAI` (moved from `provider_module`) and `Azure.AI.Projects`.
  - Hosting calls: `AddAzureOpenAIChatCompletion`, `AzureOpenAI`, `AzureChatOpenAI`.
- **New `provider_module` entries:** `llama_index.llms.openai`, `llama_index.llms.anthropic`, `github.com/tmc/langchaingo/llms/openai` and `github.com/tmc/langchaingo/llms/anthropic`.
- **CI action tool inputs.** A CI action entry may list:
  - `tool_inputs`, inputs holding a comma- or space-separated tool list (`allowed_tools`, action v0);
  - `args_inputs`, inputs holding CLI arguments (`claude_args`, v1), where the words after a `tool_flags` flag (`--allowedTools`, `--allowed-tools`) form the list.

  A rule suffix in parentheses (`Bash(git:*)`) is dropped, so the name is the tool's own.

## Consequences

- Attribute rates rise on dev and dev-2. On dev-2 the 15 fixed tool-name mismatches sit in three repositories (6, 5 and 4), so the dev-2 tools rate leans on them. The F07 line in `bench/results/dev_deltas.jsonl` carries them, and the phase-5 STOP report gives the rates before and after. P/R/F1 do not move.
- Tools declared in another file or in a class (Java `@Tool` and Semantic Kernel `[KernelFunction]` classes, an imported tool list), and literal tool lists held in a variable, keep their current names. Cross-file resolution is future work.
- The provider of an OpenAI-compatible client is still taken from the SDK when the base URL is set outside the code. On dev-2 this is all 19 remaining provider mismatches, all in one repository.
- A tool reference is renamed only for a policy-listed factory, so an unlisted factory never produces a wrong name, only the variable name as before.

## Sources

- OpenAI Agents SDK (JS), tools guide, `tool({ name, … })`, https://openai.github.io/openai-agents-js/guides/tools/, accessed 2026-12-06 (ADR-0001 A.10).
- LangChain JS, agents, `tool(fn, { name, … })`, https://docs.langchain.com/oss/javascript/langchain/agents, accessed 2026-12-06 (ADR-0001 A.10).
- Google ADK Go, `functiontool.New(functiontool.Config{Name, …}, handler)`, https://pkg.go.dev/google.golang.org/adk/v2/tool/functiontool, accessed 2026-12-06 (ADR-0001 A.10).
- Google ADK Python, `FunctionTool.__init__` sets `name` from the wrapped callable, https://github.com/google/adk-python/blob/main/src/google/adk/tools/function_tool.py, accessed 2026-12-11.
- Microsoft.Extensions.AI, `AIFunctionFactory.Create(Delegate method, string? name, …)`; the default name comes from the method, https://learn.microsoft.com/en-us/dotnet/api/microsoft.extensions.ai.aifunctionfactory.create, accessed 2026-12-11.
- `anthropics/claude-code-action` migration guide: `allowed_tools` became `claude_args: --allowedTools`, https://github.com/anthropics/claude-code-action/blob/main/docs/migration-guide.md, accessed 2026-12-11.
- OpenAI Agents SDK, handoffs ("Handoffs are represented as tools to the LLM", but each target is another agent), https://openai.github.io/openai-agents-python/handoffs/, accessed 2026-12-11.
- Pydantic AI, agents, `Agent('openai:gpt-…')`, https://pydantic.dev/docs/ai/core-concepts/agent/, accessed 2026-12-11.
- LlamaIndex, LLM integrations `llama_index.llms.openai` and `llama_index.llms.anthropic`, https://developers.llamaindex.ai/python/examples/llm/openai/ and https://developers.llamaindex.ai/python/examples/llm/anthropic/, accessed 2026-12-11.
- LangChainGo, `llms/openai` and `llms/anthropic`, https://pkg.go.dev/github.com/tmc/langchaingo/llms/openai and https://pkg.go.dev/github.com/tmc/langchaingo/llms/anthropic, accessed 2026-12-11.
- Semantic Kernel, `AddAzureOpenAIChatCompletion`, https://learn.microsoft.com/en-us/semantic-kernel/concepts/ai-services/chat-completion/, accessed 2026-12-11.
- OpenAI Python, `AzureOpenAI` client, https://github.com/openai/openai-python, accessed 2026-12-11.
- LangChain, `AzureChatOpenAI`, https://docs.langchain.com/oss/python/integrations/chat/azure_chat_openai, accessed 2026-12-11.
- Azure AI Projects (`Azure.AI.Projects`), https://learn.microsoft.com/en-us/dotnet/api/overview/azure/ai.projects-readme, accessed 2026-12-11.
- ADR-0002 D4 and D5; ADR-0010 O2, O3 and O6; ADR-0014.

## Status

Accepted, 2026-12-11.
