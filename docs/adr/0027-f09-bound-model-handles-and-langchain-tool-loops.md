# ADR-0027: F09, tool-bound model handles and hand-written LangChain tool loops

## Context

ADR-0026 records the gap: `orthrus scan` misses hand-written LangChain tool loops whose model client is built in another module or passed in as a parameter. This ADR designs the fix (F09) before any F09 code (ADR-0026 O5).

**Inputs, and what was not done.**
- **Read:**
  - the author-dev labels for MERIDIAN as supplied by the labeller (validated, not yet committed);
  - the MERIDIAN code at the pinned commit `7372bffe868b5b3f5325536204fb13193300e577`, around those labels;
  - LangChain's and LangGraph's documentation.
- **Not done:** no ORTHRUS detector, scanner, IR front-end or scorer has run on MERIDIAN for this ADR. Its labels are not yet committed (ADR-0007 O8). Every "predicted" outcome below comes from reading, not from a run.
- **Off limits:** the author holdout and the blind set were not read for this design and are never used for it.

**What the documented pattern looks like** (LangChain models page, "Tool execution loop", Python and JS):
```
model_with_tools = model.bind_tools(tools)      # JS: model.bindTools(tools)
ai_msg = model_with_tools.invoke(messages)
for tool_call in ai_msg.tool_calls:
    tool_result = tool.invoke(tool_call)          # returns a ToolMessage
    messages.append(tool_result)
```

**Why the current matcher cannot see it.** The ADR-0015 predicate anchors on a model call of an SDK in `raw_sdks.yaml`, written in the file, whose import the file has. In the LangChain pattern:
- the model call is `.invoke` on a value that only `bind_tools` produced;
- the model object itself (`ChatAnthropic`, `ChatOpenAI`, or a project wrapper) is often built in another module and passed in;
- no SDK call shape is ever written in the loop's file.

**The three MERIDIAN positives, as shapes** (no MERIDIAN name is carried into policy or code):

| Label | Tool binding | Model call | Loop | Feedback | Tool execution |
|---|---|---|---|---|---|
| L0001 | `bind_tools` in the scope, on a parameter | the bound handle passed to a helper inside a `while` loop | syntactic | `ToolMessage(...)` built in the scope | a name-keyed map of the bound tools, built in the scope and looked up in a same-file helper |
| L0002 | `bind_tools` in the scope, on a parameter | the bound handle passed to a helper inside a nested node function | a LangGraph cycle (`add_edge` from the tool node back to the model node), no syntactic loop | `ToolMessage(...)` built in a same-file helper called from the scope | a name-keyed map of the bound tools, built in the scope and looked up in a same-file helper |
| L0003 | `bind_tools` inside a same-file helper called in the loop, on the tool list the loop passes it | that same helper | syntactic | `ToolMessage(...)` built in a same-file helper | a name-keyed map of the bound tools, built in the scope and passed to a same-file helper that looks the model's chosen name up in it |

**The hard negative that matters.** L0004, a structured-output retry loop (ADR-0002 D2), looks like L0003 in two ways:
- a same-file helper that calls `bind_tools`, called in a loop;
- a `ToolMessage` sent back through a helper. Here the message carries a validation error, not a tool's result.

Unlike L0003, it never runs a tool the model chose.

**What separates them is tool dispatch** (operator correction, 2026-12-14, checked against the LangGraph documentation):
- L0003's scope builds a map of the bound tools keyed by each tool's name and hands it to a same-file helper, which looks the model's chosen name up in it and runs the tool;
- L0004 builds no such map.

The name-keyed map is LangGraph's documented custom-agent pattern, not a layout peculiar to MERIDIAN. Its Python quickstart and "Workflows and agents" page both write:
```
tools_by_name = {tool.name: tool for tool in tools}
model_with_tools = model.bind_tools(tools)
...
tool = tools_by_name[tool_call["name"]]
observation = tool.invoke(tool_call["args"])
```
The JS quickstart builds `toolsByName` and looks up `toolsByName[toolCall.name]`. The draft of this ADR wrongly said L0003 and L0004 were indistinguishable without following calls across modules.

## Options considered

### O1. What counts as the model call
- **(a) A tool-bound model handle. Chosen.**
  - **The handle:** a new policy entry type, `binder`, names documented methods that bind tools to a chat model and return a runnable model:
    - Python: `bind_tools`, under imports `langchain_core` or `langchain`;
    - JS/TS: `bindTools`, under imports `@langchain/core` or `langchain`.
  - **When a call makes a handle:** a `binder` call with a non-empty argument, in a file that imports one of the entry's modules. The variable it is assigned to becomes a **handle** in that scope.
  - **A module-level handle** (assigned outside any function, as in the LangGraph quickstart) is visible in every function of the file. A handle assigned in a function is visible only in that function's scope (ADR-0015 O2).
  - **The model call** is any call, in a scope where the handle is visible, that **uses the handle**: either as the call's receiver (`handle.invoke(…)`, `handle.ainvoke(…)`, `handle.stream(…)`) or as an argument (`helper(handle, …)`).
  - **Why this covers gap 1 for LangChain:** `bind_tools` is a method of LangChain's chat-model base class. A file that calls it on a parameter has bound tools to a chat model, wherever that model was built. No type tracing across files is needed.
  - **Passing the handle to a helper counts as calling the model,** because a tool-bound handle has no other use. This is how the fix sees a call behind the project's own wrapper, which ADR-0015 O4 left out.
- (b) Trace the client's type across modules (constructor in a factory module, parameter annotations, call-site bindings). Rejected for now:
  - it needs a repository-wide symbol table in two front-ends;
  - for LangChain, (a) gives the same answer without one;
  - for raw SDKs no dev, dev-2 or author-dev label needs it yet (see O5).
- (c) Treat any `.invoke` in a loop, in a file importing LangChain, as a model call. Rejected: `Runnable.invoke` is used by every LangChain chain, retriever and tool, so it would flood the clean corpus.

### O2. What counts as the loop
- **(a) Step 1: the syntactic loop, as today. Chosen.** The call that uses the handle sits inside a `for` or `while` loop.
- **(b) Step 2: a LangGraph cycle. Proposed as a separate fix (F09b), so its delta is measured on its own.**
  - **The graph's edges:** in a scope that constructs `StateGraph`, the `add_edge` and `add_conditional_edges` calls (JS: `addEdge`, `addConditionalEdges`) whose node names are string literals form a directed graph.
  - **When a call counts as looped:** a call that uses a handle counts if it sits in a function registered with `add_node` (JS: `addNode`) and that node lies on a cycle.
  - **Source:** the LangGraph documentation describes this as the ReAct agent architecture ("node a is a tool-calling model, and node b represents the tools", with `add_edge("b", "a")`).
  - **Placement:** the node and edge names are policy data (a `graph_edge` entry type), not code.
  - **Feedback and dispatch across the cycle:** when a call that uses a handle sits in a node on a cycle, the scopes of every node function on that cycle, in the same file, count for feedback and dispatch. This is the quickstart shape: the model node calls the model, and a sibling tool node runs the tools and builds the `ToolMessage`.
  - **Why a separate step:** without it, L0002 and the quickstart shape are missed.
- (c) Drop the loop requirement, since ADR-0002 K1 counts one tool round. Rejected again, for ADR-0015 O3(b)'s reason: it has no rule for which call is the agent, and the handle plus feedback alone would include every one-shot `bind_tools` call that logs `tool_calls`.

### O3. Feedback and tool execution: both required for every match (operator, 2026-12-14)
A handle-based match needs **feedback** and **tool execution** besides the handle and the loop. Feedback alone is not enough. A structured-output retry sends validation errors back as a `ToolMessage` but never runs a tool (fixture L0030).

**Why execution is required:** under ADR-0003 A2 F7, one false alarm on a repository with no positive label fails the release. On this pattern precision outweighs recall.

- **Feedback**, cited to the LangChain pages:
  - `ToolMessage`, built explicitly;
  - `tool_calls` and `tool_call_id`, already in the list from the OpenAI entry.
- **The bound collection.** This is the identifier written in the tool argument of the binding call. Two cases extend it:
  - **One assignment:** an identifier assigned in the scope, from a value that contains the collection (`offered = [*X, extra]`), stands for it.
  - **Binding inside a helper:** the bound collection is what the call site passes in the parameter position that the helper binds.
- **Tool execution:** a call on a value drawn from the bound collection.
  - **"Drawn" means one of three things:**
    1. **A name-keyed map lookup with a non-literal key.** The map is built from the collection as `{v.name: v for v in X}`, or in JS/TS as `Object.fromEntries(X.map(v => [v.name, v]))` or an object literal with computed `[v.name]` keys. It is looked up as `map[k]` or `map.get(k)`, where `k` is not a literal.
    2. **Iteration over the collection that compares `.name`:** `for v in X: if v.name == …`.
    3. **Indexing the collection:** `X[i]`.
  - **"A call on" the drawn value:** the value, directly or through one local assignment, is the receiver of a call (`tool.invoke(args)`) or an argument to one (`run(tool, args)`).
  - **Where it counts:**
    - in the scope;
    - or one same-file helper deep, when the scope passes that helper the collection or the map and the helper draws from that parameter and calls on the result.
- **Where feedback counts.** F09a: in the scope. F09c: also in one same-file helper called from the scope.
- **In a graph cycle (F09b):** the scopes of every node function on the cycle count together for feedback and execution, as one scope.
- **Sources:** the LangGraph quickstart and "Workflows and agents" pages (map, lookup and `tool.invoke`), and the LangChain models page (Sources).
- **Rejected: feedback alone, as the earlier draft had it for bindings in the scope.** It turns fixture L0030 into a false positive.

### O4. What F09c adds, and what stays out
- **F09c adds two signals, both one level deep, in the same file:**
  1. **Helper feedback:** the feedback names of a function called from the scope count.
  2. **A handle bound inside a helper:** a call inside a loop, to a function defined in the same file whose body calls a `binder` on one of its parameters, counts as a call that uses a handle. Tool execution is required as everywhere else, which is what keeps L0004 and fixture L0027 negative.
- **What stays out (recorded misses):**
  - a tool run reached only through more than one function, or in another file;
  - dispatch that is not drawn from the bound collection as defined above, such as an `if name == "x"` chain or a `match` statement;
  - a binding more than one helper away from the loop.

### O5. Gap 1 for raw SDK clients (injected or built elsewhere)
- **(a) Repository-level SDK evidence. Proposed as F09d, only if a dev or dev-2 label needs it.** A raw SDK call shape of at least three segments (`chat.completions.create`) in a file that does not import the SDK would count when another scanned file in the same repository imports it. That requires the scan to collect imports across files first.
- **(b) Defer. Recommended.**
  - No author-dev label needs it, and the dev and dev-2 false negatives have not been checked for this shape.
  - ADR-0015 O3(b) rejected adding a rule no label exercises, because unseen rules invite false alarms.
  - Before F09d is written, the dev and dev-2 false-negative lists (which may be read) are checked for raw SDK calls in files that do not import the SDK. F09d goes ahead only if at least one label needs it.

### O6. Guards against a repository-specific fix
- **Identifier ban.** A test fails if any of these MERIDIAN identifiers appears in `policy/` or `src/`:
  - `meridian`, `ToolChat`, `FallbackChat`, `FallbackBound`;
  - `call_model`, `guarded_invoke`, `invoke_tool`;
  - `run_tool_loop`, `run_submit_only`, `make_submit_tool`;
  - `_invoke_model`, `_compile_loop`, `_run_mcp`, `LoopTurn`, `submit_patch`.

  Generic words such as `tools_by_name` and `_execute` are not listed, because they appear in LangChain's own examples and in many repositories.
- **Every new policy entry cites a LangChain or LangGraph documentation page.** None cites MERIDIAN. The dispatch shape (a map keyed by `.name`) is matcher logic that names no tool, framework or repository; the binder names it is checked against are policy data.
- **Per-fix deltas, one line per step** (F09a, F09b, F09c, and F09d if it happens):
  - measured on dev, dev-2 and author-dev, plus the pooled rows;
  - the 0.02 rule (ADR-0014 O4) applies to every stratum of every group;
  - a step that breaks the rule is reverted or reworked, on its own.
- **The holdouts and the blind set are not used.** Not the OSS holdout, the synthetic holdout, the author holdout or the blind set.

## Decision

Approved by the operator on 2026-12-14, with these steps:
- **F09a:** O1(a), O2(a) and O3. The handle (in the scope, or at module level), a syntactic loop, feedback in the scope, and tool execution in the scope or one helper deep.
- **F09b:** O2(b). LangGraph cycles count as loops, and the node scopes on the cycle count together.
- **F09c:** O4's two signals: helper feedback, and a handle bound inside a helper.
- **F09d:** O5(b). Deferred until a dev or dev-2 label needs it.
- **Guards:** O6 applies to every step.

Each step is its own commit with its own delta line, in the order a, b, c.

**Predicted results, from reading the code only.** A run after the labels are committed checks them before F09a is written. "None" means no finding at that label.

| Label | Shape | Polarity | static-v2 | after F09a | after F09b | after F09c |
|---|---|---|---|---|---|---|
| author-dev L0001 | binding in the scope, `while` loop, `ToolMessage` in the scope, map lookup in a helper | positive | miss | **found** | found | found |
| author-dev L0002 | binding in the scope, graph cycle of nested nodes, `ToolMessage` in a helper | positive | miss | miss | miss (feedback in a helper) | **found** |
| author-dev L0003 | binding in a helper, `while` loop, map lookup and `ToolMessage` in helpers | positive | miss | miss | miss | **found** |
| author-dev L0004 | binding in a helper, no execution | negative | none | none | none | none |
| author-dev L0005 to L0008 | no binding in the scope or a helper | negative | none | none | none | none |
| dev L0022 | quickstart: module-level binding, model node and tool node in a cycle | positive | miss | miss | **found** | found |
| dev L0023 | `while` loop, map lookup and `ToolMessage` in the scope | positive | miss | **found** | found | found |
| dev L0024 | bound model passed to a same-file helper | positive | miss | **found** | found | found |
| dev L0025 | cycle of nested nodes in a factory | positive | miss | miss | **found** | found |
| dev L0026 | binding in a helper, execution through a helper given the map | positive | miss | miss | miss | **found** |
| dev L0027 | structured-output retry, binding in a helper | negative | none | none | none | none |
| dev L0028 | binding in a helper, a name-keyed map of something else | negative | none | none | none | none |
| dev L0029 | one `bind_tools` + `invoke`, no loop | negative | none | none | none | none |
| dev L0030 | structured-output retry in one function | negative | none | none | none | none |

**Expected results:**
- **Author-dev:** recall from 0/3 to 3/3, with no new false positive.
- **Dev fixtures:** recall from 0/5 to 5/5, with all four negatives kept.

These are predictions; the runs decide.

## Consequences

- **Gap 2 is covered for the documented LangChain pattern in Python and JS/TS.** That holds whenever the binding and the loop share a scope, and with F09b and F09c, when the loop is a LangGraph cycle and the feedback sits one helper away.
- **Gap 1 is covered for LangChain through the handle,** not through type tracing. For raw SDK clients it stays open until a dev label needs F09d.
- **Known misses:** the shapes listed in O4.
- **Precision risk:** a structured-output retry loop written in one scope (`bind_tools([schema])`, `invoke`, `ToolMessage` with the validation error) looks like an agent to F09a. That is the same feedback risk ADR-0015 accepted, and the per-fix deltas on dev and dev-2 watch for it.
- **Designed from one repository by one author.** It is never checked against the author holdout or the blind set.
- **Dev and dev-2 cannot test this fix.** A grep of their trees on 2026-12-14 found no `bind_tools` or `bindTools` call and no name-keyed tool map. Every F09 signal needs a binding, so F09's deltas on dev and dev-2 can only be zero. The 0.02 rule passes trivially and is no evidence of generality.
  - **What does exercise it:**
    - author-dev, the repository it was designed from;
    - the dev fixtures in `bench/dev/python/lc_manual/` (labels L0022 to L0030), added at the operator's request and labelled before any detector ran on them. They are hand-written from the cited LangChain and LangGraph patterns, so they test the patterns and the 0.02 rule, not real-world generality.
  - **The independent checks come later:** the Phase 13 fresh set (ADR-0003 A2) and the blind set (ADR-0026 O6).
  - **What the author holdout can show:** it has no positive labels, so it can only show false alarms.
- **Precision risk that remains:** a scope that binds tools, draws a tool from the bound collection and passes it to an unrelated call (for display, say) would count as execution. The binding, loop and feedback requirements limit this. Fixtures L0027 to L0030 test the neighbouring cases.
- **Implementation notes (2026-12-14):**
  - The delta ledger's fix ids accept a step letter (`F09a`), so each step gets its own line under the ADR-0014 rules.
  - The "precision risk" bullet above, about a structured-output retry in one scope, describes the earlier draft. Under O3 every match needs tool execution, so that shape stays negative (fixture L0030).
  - JS/TS draws include `X.find(v => v.name === k)`: an iteration over the collection that compares `.name` (O3, case 2), written as a method call.

## Sources

- LangChain, Models, "Tool calling" → "Tool execution loop" (`bind_tools`, `invoke`, `tool_calls`, `tool.invoke(tool_call)`, `ToolMessage`): https://docs.langchain.com/oss/python/langchain/models and https://docs.langchain.com/oss/javascript/langchain/models (accessed 2026-12-13).
- LangChain reference, `BaseChatModel` (`bind_tools`: "Create chat model that can call tools"; `invoke`, `ainvoke`): https://reference.langchain.com/python/langchain-core/language_models/chat_models/BaseChatModel (accessed 2026-12-13).
- LangGraph, Graph API (`StateGraph`, `add_node`, `add_edge`, `add_conditional_edges`, `START`, `END`; JS `addNode`, `addEdge`, `addConditionalEdges`): https://docs.langchain.com/oss/python/langgraph/graph-api and https://docs.langchain.com/oss/javascript/langgraph/graph-api (accessed 2026-12-13).
- LangGraph, quickstart, "Define tools and model" and "Define tool node" (`tools_by_name = {tool.name: tool for tool in tools}`, `tools_by_name[tool_call["name"]]`, `tool.invoke(...)`, `ToolMessage(...)`; JS `toolsByName[toolCall.name]`): https://docs.langchain.com/oss/python/langgraph/quickstart and https://docs.langchain.com/oss/javascript/langgraph/quickstart (accessed 2026-12-14).
- LangGraph, "Workflows and agents", Agents ("Using tools"): the same map and lookup next to `llm.bind_tools(tools)`. The JS page builds `toolsByName` with `Object.fromEntries(tools.map(...))`: https://docs.langchain.com/oss/python/langgraph/workflows-agents and https://docs.langchain.com/oss/javascript/langgraph/workflows-agents (accessed 2026-12-14).
- LangGraph, control flow ("similar to a ReAct agent in which node a is a tool-calling model, and node b represents the tools", `add_edge("b", "a")`): https://docs.langchain.com/oss/python/langgraph/graph-api-control-flow and https://docs.langchain.com/oss/javascript/langgraph/graph-api-control-flow (accessed 2026-12-13).
- ADR-0002 K1 and D2, ADR-0007 O8, ADR-0014 O4, ADR-0015 (O3, O4), ADR-0018, ADR-0026 (O2, O5).
- MERIDIAN at `7372bffe868b5b3f5325536204fb13193300e577`, author-dev labels L0001 to L0008 (read, not run).

## Status

Accepted, 2026-12-14 (operator approval, including the module-level binding and graph-cycle rules, and the requirement of tool execution for every match). Proposed 2026-12-13, revised 2026-12-14.
