# ADR-0042: Fix F10, tool loops whose model call is indirect (pattern P1)

## Context

- ADR-0040 lists the recall round as a closed list. F10 is pattern P1: a hand-written tool loop whose model call goes through a wrapper, an injected client or a helper.
  - P1 has 14 misses: dev-2 6 repositories / 10, dev3 3 repositories / 4.
  - F10's predicted upper bound, written before code: dev-2 +10, dev3 +4.
- **Why these are missed.** The raw-loop matcher (`raw_sdk.py`, ADR-0015) reports a loop only when the model call is a call of an SDK that the same file imports. In P1 the call is `client.stream(conv, toolSchemas)`, `a.chat(ctx, req{Tools: tools})` or `llm.chat_with_tools(messages=..., tools=...)`, on an object built elsewhere, so no SDK call is visible.
- **The nearest negative is in the same repositories.** Since 2026-12-29, ADR-0002 D2 says a loop that gives the model "answer" tools and stops as soon as one call succeeds is a structured-output retry, which is a negative. dev3's shuttleslide holds 2 P1 positives and 11 such negatives. All 13 use the same wrapper call `llm.chat_with_tools(messages=..., tools=...)` in a loop.
- **What separates them, measured in the IR of those 13 calls:**
  - In both positives, the function loops over the model's tool calls and picks the tool by its name: a `name` draw on `response.tool_calls`.
  - In the 11 negatives, the function takes the tool call by position (`resp.tool_calls[0]`, two negatives) or draws nothing from the tool calls at all (nine).
  - Dispatch by name is the behaviour D2 describes: the model chooses among tools and the code runs the chosen one. Taking the first call's arguments is not.

## The rule, in words (committed before its code)

A call is a **K1 agent (an indirect tool loop)**, though its file imports no model SDK, when all of these hold in one function:

1. **The call is in a loop and carries a tool list itself**, in any of these ways:
   - a tool-key argument (`tools`, `toolConfig`: the existing `tool_key` entries);
   - an object or struct literal argument with such a key;
   - a positional argument written as a plain name whose case- and underscore-folded form is a **tool-list name**. That is a new `tool_list_name` policy entry, holding only names that vendor documentation gives to the request's tool list: `tools` (OpenAI, Anthropic) and `function_declarations` (Gemini).
2. **Feedback:** the function contains one of the existing `feedback` names, such as `tool_calls`, `tool_result` or `ToolMessage`. These are the names of the model's tool calls and of their results.
3. **Dispatch by name:** the function loops over a collection whose last name, folded, is a feedback name (the model's tool calls), and in that loop body it does one of these:
   - reads the element's name (`.name`, `.Name`, `.Function.Name`, `.name()`, `.getName()`, `.toolName()`) and compares it, switches on it, uses it as a key, or passes it to a call;
   - compares the element's name and calls the element, which is the existing `name` draw (ADR-0027).

Taking a tool call by index (`tool_calls[0]`) is **not** dispatch, so a structured-output retry loop never matches.

**Scope of the code:** Python, TypeScript/JavaScript, Go and Java, through the existing front-ends. PHP has no front-end, so LarAgent's miss stays out of reach.

## Why the rule is not fitted to the repositories that motivated it

- **It names no repository, path, class, method or SDK.** The only new data is two tool-list names, both taken from vendor API documentation already cited by the policy. Names that only a P1 repository uses (`toolSchemas`, `toolSpecs`) are deliberately left out, even though leaving them out keeps two P1 misses missed.
- **Each condition is a property of every tool-using agent loop, whatever the framework:** a tool list sent with the request, the model's tool calls read back, and a dispatch on the chosen tool's name. ADR-0002 D1 and its 2026-12-29 clarification define a K1 agent by exactly these three properties.
- **It does not catch everything P1 motivated.** These P1 misses stay missed, and that is reported, not tuned for:
  - loops that send no tool list on the call (the prompt-protocol loops: `call_model(conv)` with a JSON action, and `generateText` with queries);
  - a call whose tools are built in another call (`send(ctx, a.params(...))`);
  - a loop whose dispatch happens in another function (an event handler);
  - and PHP.
- **The 0.02 rule** on dev, dev-2, author-dev and dev3 judges it. The D2 negatives of dev3, which are its nearest negatives, are in the judged set.

## Options considered

- **(a) The rule above. Chosen.**
- (b) Drop only the SDK-import condition of the raw-loop matcher. Rejected: on dev3 it would report all 11 structured-output negatives in shuttleslide as agents. Their calls carry tools and their functions contain `tool_calls`.
- (c) Treat any call whose name contains "llm", "chat" or "model" as a model call. Rejected: a name heuristic on callees, with nothing in the code to separate an agent from a single call.

## Decision

Adopt (a) as fix F10 (ADR-0040 O1, O5).

## Consequences

- **Expected catches:** fewer than the upper bound. On the misses as measured, the rule can reach the two dev3 shuttleslide loops and one dev-2 Go loop. The delta line reports what it does.
- Findings get `framework: custom`, `signature: indirect-tool-loop`. The provider comes from the file's host or a model id, as for raw loops.

## Amendment A1: rule 3's fragile part, single-repo evidence, and a stop-check test (operator, 2026-12-30)

**Single-repo evidence.** F10's gains each rest on one repository: on dev3, the two loops of shuttleslide; on dev-2, one Go loop (radar). Under ADR-0040 O5, F10 is marked **single-repo evidence** and is reported as **unproven until draw #2**.

**The fragile part of rule 3, stated plainly.**
- The shuttleslide positive (`slide_builder.py`) passes rule 3 only through one literal name comparison used as a stop check: `if call.name == "finish_slide" and result.ok`. Each tool call is run by `tools.dispatch(call, ...)`, which takes the whole call and not its name. So the comparison is not the dispatch.
- Its nearest negative (`image_acquirer.py`) has the same loop: the same wrapper call, the same `for call in response.tool_calls`, `tools.dispatch(call, ...)` and tool results sent back. It differs only in that it uses `call.name` in a log message (an f-string) and nowhere else.
- So on dev3, rule 3 separates a positive from a negative by a detail that does not describe dispatch. That separation is not expected to transfer.

**Two hand-written dev fixtures test it** (`bench/dev/python/indirect/`). They are labelled before any detector runs on them, and are not shaped like any dev3 repository:
- `answer_retry.py`, which must stay **negative**: one answer tool; a loop that compares `call.name` with that tool's literal name and returns its arguments on success, else retries;
- `registry_loop.py`, which must be **positive**: several tools, each tool call looked up by name in a registry and run, its result sent back.

**Rule 3 tightened, written before its code. It applies only if F10 reports `answer_retry.py`:**
- A use of the element's name does **not** count as dispatch when it is a comparison with a string literal that is the whole condition of an `if` with no `else`, and that `if`'s body only ends the loop: it holds only `break`, `continue`, `return` (with or without a value) and assignments of literal values (a flag).
- Every other use counts as before: another comparison, a switch, an index, an argument, or a comparison whose branch does other work.
- This applies in all four languages. If it removes the shuttleslide positive, that loss is reported and kept. It is the same step F10 (ledger id F10b), and it gets its own delta line.

**Result and wording clarification (2026-12-30), recorded before F10b's code.**
- F10 as committed reports `answer_retry.py` (line 26), so the tightening applies.
- "The whole condition of an `if`" is read as: the condition, **or one operand of an `and` that forms the condition**. Without that reading, shuttleslide's `if call.name == "finish_slide" and result.ok:` would escape the rule on a technicality. The operator's instruction is that a single literal comparison that only ends the loop does not count, and that a shuttleslide loss is kept, not recovered.
- "A comparison" means `==` or `!=` (`===` and `!==` in TypeScript), or Java's `.equals("...")` / `.equalsIgnoreCase("...")`, with a string literal on the other side.

## Amendment A2: F10b accepted as a one-off operator override of the 0.02 rule (operator, 2026-12-30)

**What happened.**
- F10b (the A1 stop-check tightening) was scored on 2026-12-30 and refused by the 0.02 rule (ADR-0013 O8): dev3/all dF1 −0.1288, dev3/other dF1 −0.8000. No line was appended.
- Its other results: dev/all dF1 +0.0080 and dev/python dF1 +0.0267 (the retry fixture is no longer a false positive); dev-2 and author-dev unchanged.
- Before F10b, line R05 recorded the two A1 fixture labels with F10 as committed (one more true positive and one more false positive on dev).

**The decision.** The operator accepted F10b on 2026-12-30, after seeing the refused line, as a **one-off override, not a new rule**, because:
- F10b only reverses F10's own gain on the same repository (shuttleslide), and that gain came through the stop check (`== "finish_slide"`) that Amendment A1 identified as not being dispatch;
- against the state before F10, no stratum on any dev set is worse. dev-2, dev3 and author-dev are equal or better at 4 dp; dev's python stratum is better (0.9032 before F10, 0.9091 after F10b), though it has gained the two A1 fixture labels since.

**How it is recorded.**
- F10b's ledger line carries `operator_override`: the ADR, the decision date and the strata the 0.02 rule refused.
- `bench/scorer/deltas.py` allows the override for fix id F10b only, named in the code. Any other refused fix is still refused.

**F10's final gain, against the predicted upper bound:** dev-2 +1 (predicted +10), dev3 +0 (predicted +4). It remains marked single-repo evidence (A1): the dev-2 gain is one Go loop in one repository.

## Sources

- ADR-0002 D1, D2 and its clarification of 2026-12-29; ADR-0015 (raw-loop matcher); ADR-0027 O3 (draws); ADR-0040 (P1, O5).
- OpenAI, "Function calling" (`tools`, `tool_calls`): https://developers.openai.com/api/docs/guides/function-calling, accessed 2026-12-11 (as cited in `policy/surfaces/raw_sdks.yaml`).
- Anthropic, "Tool use" (`tools`, `tool_use`, `tool_result`): https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview, accessed 2026-12-11.
- Google, "Function calling" (`function_declarations`, `functionCalls`): https://aistudio.google.com/docs/function-calling, accessed 2026-12-11.

## Status

Accepted 2026-12-30, as the rule written before F10's code. Amendment A1 accepted 2026-12-30 (operator): single-repo evidence, unproven until draw #2; the stop-check tightening is applied only if F10 reports the retry fixture. Amendment A2 accepted 2026-12-30 (operator): F10b, a one-off override of the 0.02 rule; F10's final gain is dev-2 +1, dev3 +0.
