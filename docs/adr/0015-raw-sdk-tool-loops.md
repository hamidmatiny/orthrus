# ADR-0015: one raw SDK tool-loop detector for every language and SDK

## Context

ADR-0002 K1 labels a **raw SDK tool-use loop** as an agent: a model API call with tools, inside code that sends the results of the tools the model chose back to the model. One tool round counts (the 2026-12-10 clarification).

Static discovery v1 (ADR-0010) matched three such loops, written as `kind: raw_loop` entries in `policy/surfaces/frameworks.yaml`: Anthropic `messages.create` in Python and TS, and OpenAI `Responses.New` in Go. A match needed the call inside a loop with a `tools` key on the call itself. That missed real code in three ways:

- **SDKs and languages.** OpenAI Chat Completions in any language, the Java and C# SDKs, Gemini, Mistral, Ollama and Bedrock Converse had no entry at all.
- **Builder-style requests.** Java builders add tools with `.addTool(t)` on a separate statement. Go code fills `params.Tools`. Python code builds a config object holding `tools=`. In none of these does the model call itself carry a `tools` key.
- **Loops with no tools.** Any loop around the call with a `tools` key counted, including a retry loop for structured output, where the model never chooses a tool to run.

Phase 4's ledger totals put Python and JVM/.NET recall lowest (ADR-0013 Context). dev-2's static-v1 score (`bench/results/dev2_v1.json`) shows most JVM/.NET false negatives sit in raw Chat Completions loops written with the Java builder API. The operator's Phase 5 plan asks for **one** raw SDK tool-loop detector shared across languages and SDKs.

## Options considered

### O1. Where the per-SDK knowledge lives
- (a) Keep `raw_loop` entries in `frameworks.yaml`, one per SDK and language. Rejected: the framework matcher keys everything on one call's own arguments, and the tool binding and the feedback evidence sit elsewhere in the function. Bolting scope-wide checks onto the constructor matcher would change every framework's behaviour.
- **(b) A new policy file, `policy/surfaces/raw_sdks.yaml`, read by one matcher, `src/orthrus/discover/static/raw_sdk.py`, which names no SDK.** The file holds four entry types, each citing the vendor page it comes from:
  - `sdk`: language, framework, provider, imports, and the dotted model-call shapes;
  - `tool_key`: request keys that carry tools;
  - `tool_method`: builder methods that add tools;
  - `feedback`: the names a client reads to find the tools the model chose, or writes to send results back.

  The three v1 `raw_loop` entries move here, and the `raw_loop` kind leaves `frameworks.yaml`. **Chosen.**

### O2. What the IR must carry
The matcher needs to see past a single call, so the IR gains three things, all filled by both front-ends (stdlib `ast` and tree-sitter):
- **Scope.** Each call records the first line of its **outermost** enclosing function or method (0 at module level). A nested function, lambda or arrow callback belongs to the function around it, so a tool round handled in a `forEach(…)` callback is still in scope.
- **Per-scope names:** member and attribute names, call names, and short identifier-like string literals. Comments, docstrings and bare string statements add nothing (ADR-0010 O2 keeps text that is not code out of the IR).
- **Per-scope keys:** the keys of dict, object and struct literals, C# object-initialiser members, and the member written by an assignment such as `params.Tools = …`.
- **The call path as written.** A fluent chain's root and links are spelled out, so `client.chat().completions().create(p)` reads as `client.chat.completions.create`.

Rejected: whole-file evidence. Two unrelated functions in one file would combine into a false agent.

### O3. The predicate
A model call is a raw SDK tool loop when, in its scope:
1. **It is a model call** of an `sdk` entry whose imports the file has. The entry's call shape must match the tail of the call path, or of the path resolved through imports.
2. **It sits inside a loop** (condition C).
3. **Tools are bound** (condition B), in one of three ways:
   - a `tool_key` on the call with a non-empty value;
   - in the same scope, any call with such a key (a config or options constructor), or a `tool_method` call with an argument;
   - in the same scope, a literal or assigned key named in `tool_key`.
4. **There is feedback** (condition C's "sends tool results back"): a `feedback` name occurs in the scope. Names match after case is folded and underscores are dropped, so the documented `tool_calls` also matches `toolCalls`, `ToolCalls` and `TOOL_CALLS`, as each language's SDK spells it.

The finding is a `framework_agent` anchored at the model call, as ADR-0002 K1 places it. Its framework is `openai-sdk` or `anthropic-sdk`, or `custom` for an SDK the ADR-0007 O7 vocabulary does not list (Gemini, Mistral, Ollama, Bedrock). A span that a framework signature already claimed is skipped. **Chosen.**

Rejected options:
- **(b) Drop the loop requirement, so that one tool round with two calls in sequence and no loop also counts.** ADR-0002 counts that case, but anchoring it needs a rule for which of the two calls is the agent. No dev or dev-2 label needs it, and adding it unseen invites false alarms. It is left for a later fix that has data.
- **(c) Require the feedback names only, with no tool binding.** Rejected: a chat loop that logs `tool_calls` for debugging would count.

### O4. What stays out
- **Prompt-protocol tools** (the ADR-0002 K1-B clarification): the model answers in an action format and the code parses it. There is no syntactic tool binding to see. Detecting these needs a different kind of evidence and is not part of this fix.
- **Calls hidden behind the project's own wrapper** (`send(ctx, params)`, `callLLM(…)`). The SDK call shape is inside the wrapper, and the loop is outside it. Following calls across functions is a larger change, not attempted here.

## Decision

Adopt O1(b), O2, O3(a) and O4. The detector is general by construction:
- one predicate for every language;
- every SDK fact is in policy, cited to the vendor page;
- nothing in it is tied to a repository.

The `static-v2` detector name starts with this fix (ADR-0014 O6).

## Consequences

- Covered: raw Chat Completions, Responses, Messages, `generate_content` and Converse loops in Python, TS/JS, Go, Java and C# where the SDK is in the policy file and the call is written in the loop.
- **Structured-output retry loops** (`tools=[schema]` with no read of the tools chosen) stay negative, as ADR-0002 D2 requires.
- **Feedback is the precision lever, and it can mislead.** A scope that both binds tools and mentions a feedback name for another reason (logging, a constant) counts. Per-fix deltas on dev and dev-2 watch for this.
- **Scope is syntactic.** Feedback handled in a helper function called from the loop is not seen, which costs recall.
- The IR additions are small and deterministic. Sets are sorted wherever output depends on them, and the finding order is the call order.

## Sources

- OpenAI function calling, Responses API in Python, TS, Go, Java and C#: https://developers.openai.com/api/docs/guides/function-calling (accessed 2026-12-11).
- OpenAI Chat Completions reference (`tool_calls`): https://developers.openai.com/api/reference/resources/chat (accessed 2026-12-11).
- openai-go `ChatCompletionService.New`: https://github.com/openai/openai-go/blob/main/chatcompletion.go (accessed 2026-12-11).
- openai-java `ChatCompletionService.create`: https://github.com/openai/openai-java/blob/main/openai-java-core/src/main/kotlin/com/openai/services/blocking/chat/ChatCompletionService.kt (accessed 2026-12-11).
- openai-dotnet `CompleteChat`, `ChatCompletionOptions.Tools`, `ToolCalls`: https://github.com/openai/openai-dotnet (accessed 2026-12-11).
- Anthropic tool use in Python, TS, C#, Go and Java (`messages.create`, `addTool`, `tool_use`, `tool_result`): https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview (accessed 2026-12-11).
- Gemini function calling (`interactions.create`, `function_call`, `function_result`): https://aistudio.google.com/docs/function-calling (accessed 2026-12-11).
- js-genai `models.generateContent`, `functionCalls`: https://github.com/googleapis/js-genai (accessed 2026-12-11).
- Mistral function calling (`chat.complete`, `tool_calls`): https://docs.mistral.ai/capabilities/function_calling/ (accessed 2026-12-11).
- Ollama tool calling (`chat`, `tools`, `tool_calls`): https://docs.ollama.com/capabilities/tool-calling (accessed 2026-12-11).
- Amazon Bedrock Converse (`toolConfig`, stop reason `tool_use`): https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html (accessed 2026-12-11).
- ADR-0002 K1; ADR-0007 O7; ADR-0010 O2 and O3; ADR-0013; ADR-0014.

## Status

Accepted, 2026-12-11 (operator instruction for Phase 5 Step 2: raw SDK tool-loop detector, ADR first).
