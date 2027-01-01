# ADR-0044: A second P1 step, tool loops recognised from the K1 definition

## Context

- **Operator decision (2026-12-30), after F10 and F11.** Continue with F12 to F16 as listed. Amendment A3 stays as drafted, and a failure of draw #2 is reported as a failure. Before F12, analyse why F10's rule (ADR-0042) missed each P1 label, and propose one general P1 step written from the K1 definition, not from the miss list. That step runs last in the round, under the 0.02 rule. Draw #2 stays untouched until the freeze.
- **ADR-0040 O5 closed the list at F10 to F16.** This ADR is the new ADR that O5 requires for any further step. Its ledger id is **F17**.
- **Counting the P1 misses again, by label.** ADR-0040's table gives dev-2 P1 as 6 repositories / 10 misses. The 39 dev-2 misses at the round's start (`run_dev.build(corpus_set="dev2")`, 2026-12-30) hold 9 P1 labels in 5 repositories. The 10 / 6 in ADR-0040 was an error of one; F10's predicted +10 was too high by the same one.
  - F10 found one of the 9: travisjeffery/radar L0001 (`acr_fireworks.go`). It has a `Tools:` key on the call and a loop over the calls that passes `call.Function.Name` to the executor.
  - The P1 misses now: dev-2 8, dev3 4 (dev3 from scoring run 16, 2026-12-30).

### Why F10's rule did not match each P1 miss (read-only analysis, 2026-12-30)

F10 needs three things in one function: (1) a call in a loop carrying a tool list (a tool key, a literal with one, or a positional argument named `tools` / `function_declarations`); (2) feedback names in the scope; (3) a dispatch, a loop over the model's tool calls that uses each call's `name`. It covers Python, TypeScript/JavaScript, Go and Java.

| Set | Label | Main reason | Also |
|---|---|---|---|
| dev-2 | ruanrongman/IntelliConnect L0001 | prompt protocol: the actions are described in the prompt; the reply is parsed as JSON and the named action runs. No tool list on the call, and no loop over tool calls | |
| dev-2 | ruanrongman/IntelliConnect L0003 | prompt protocol (the same shape in `McpAgent.java`) | |
| dev-2 | antvis/AVA L0002 | prompt protocol: an action tag and code blocks parsed from the reply text, and the queries run | |
| dev3 | c362305404-dot/wechat-group-ai L0001 | prompt protocol: a JSON action parsed from `call_model(conv)` | |
| dev-2 | ruanrongman/IntelliConnect L0002 | one tool call per turn (`result.getFunctionName()`), with no loop over a collection of calls | tool list under a name F10 does not list (`toolSpecs`) |
| dev-2 | ruanrongman/IntelliConnect L0004 | one tool call per turn | tool list from a call (`registry.toolSpecs()`) |
| dev-2 | Zhu1Li/li-code L0001 | the tool calls go to an executor helper (`StreamingExecutor.executeAll(toolCallInfos, ...)`); no name is read in the loop's function | tool list under an unlisted name (`toolSchemas`); the reply is a stream of events, collected into a map |
| dev3 | solid-shuwen/shuttleslide L0004 | the whole call goes to a dispatcher (`tools.dispatch(call, ...)`); the only name read is a literal stop check, which ADR-0042 A1 rules out | |
| dev3 | solid-shuwen/shuttleslide L0005 | the same | |
| dev-2 | travisjeffery/radar L0002 | the tool list is built inside a helper (`send(ctx, a.params(d, messages))`), not on the call | |
| dev-2 | bakks/butterfish L0001 | the loop spans functions: the request runs in a goroutine, and the reply, the tool run and the next request are handled elsewhere, driven by events | |
| dev3 | MaestroError/LarAgent L0001 | a language F10 does not cover (PHP) | the loop is recursion (`return $this->run();`), not a loop statement |

| Category (main reason) | dev-2 | dev3 | All |
|---|---|---|---|
| prompt protocol, with no tool list on the call | 3 | 1 | 4 |
| one tool call per turn, no loop over calls | 2 | 0 | 2 |
| tool calls handed whole to an executor or dispatcher helper | 1 | 2 | 3 |
| tool list built inside a helper | 1 | 0 | 1 |
| loop across functions, driven by events | 1 | 0 | 1 |
| language not covered (PHP), and recursion | 0 | 1 | 1 |
| **All** | **8** | **4** | **12** |

- F10's three conditions are three proxies for the definition: a tool list, the names `tool_calls` and `results`, and a name read. Eleven of the twelve misses satisfy the definition but break at least one proxy.

## The rule, in words (written from ADR-0002 D1 K1, not from the misses)

K1 condition C, as a hand-written loop: the model is called repeatedly; the tool requests in its reply are run; and their results go back into the next model call. Condition B covers tools passed to the call and tools defined by a prompt protocol (D1, clarification of 2026-12-11).

**F17.** A model call is a K1 hand-written tool loop (framework `custom`, signature `tool-result-loop`) when all of these hold inside one loop statement, in one function:

1. **The model call `R`.** A call inside the loop. It is a model call when at least one of the following holds:
   - (a) it matches a raw-SDK call signature in `policy/surfaces/raw_sdks.yaml`;
   - (b) it passes a tool list, under a listed tool key or tool-list name;
   - (c) the conversation of rule 3 holds chat messages. Some item added to it has a message role, as a `role` key or field, a `role` argument, or a role constant (an identifier whose last part ends in `role` or `Role`, for example `ModelMessageRole.TOOL`). Or the item is built by a call into an imported LLM-SDK module from `raw_sdks.yaml`, for example `anthropic.NewToolResultBlock`.
2. **The tool requests run.** A value taken from `R`'s result is an argument of another call `E` in the same loop: the result itself, a member of it, an element of a collection in it, or a value parsed from it by a call. `E` is the executor.
3. **Their results go back.** The value returned by `E`, or a value built from it in the loop (a string, a message object or a collection), is added to a conversation `C`. Adding means an append, push, add or extend, or rebuilding `C` with the value included. `C` then reaches `R`'s arguments in the loop, directly or through locals, string templates and calls.
4. **Results, not errors.** What goes back is `E`'s return value. An exception caught around `E` does not count, and neither does `R`'s own reply sent back unchanged.
5. **The reply chooses the code (selection; operator, 2026-12-30).** Under K1 a tool is code the model's reply chooses to run. So `E`, or the code that picks `E`, must depend on a **selector**: a value taken from `R`'s result (directly, or through locals and calls) that is read under a name, action or type field. That means a key, member or getter whose name contains the word `name`, `action` or `type`, split on case changes and underscores (`call.name`, `parsed.get("action")`, `getFunctionName()`, `res.get("action_name")`). A value derived from the selector (split, trimmed, lower-cased) is still the selector. `E` is selected in one of these ways:
   - (a) **lookup:** `E` is, is called on, or is passed a value looked up with the selector: an index or a get on a dict or map (`handlers[name]`, `refMap().get(name)`), `getattr(obj, name)`, or reflection (`getMethod(name)`, `MethodByName(name)`);
   - (b) **branch:** `E` lies inside a branch of a `switch` / `match`, or of an `if` / `else if` chain, whose condition compares the selector;
   - (c) **registry:** the selector is itself an argument of `E` (`runTool(name, args)`, `Tools.Exec(ctx, call.Name, input)`): `E` dispatches by name.
   - **An executor that is itself a model call does not count.** A call that passes rule 1's model-call test is never `E`, so a second model call that reviews, critiques or rewrites the reply does not make a tool loop.
   - Not counted as selection: an early exit (`continue`, `return`) on the selector before an unguarded `E`, and selection done inside a callee in another function. Both need control or interprocedural flow that this step does not build.

- At most one finding per function, at `R`. No finding in a function that already holds a K1 finding, including an F10 finding.
- Languages: Python, TypeScript/JavaScript, Go and Java. C# loops are not handled (README Limitations, ADR-0042).
- **What it drops from F10:** tool-list names and feedback names. **What it adds:** a data-flow cycle from the reply to an executor and back into the next call, with a model-call test that does not depend on how the tool list is named. F10's name read becomes rule 5, which also accepts a lookup, a branch or an action/type field, and does not need a loop over a collection of calls.

**Not covered, and reported as missed:**
- Loops that span functions or are driven by events (butterfish). Rule 1 needs one loop statement.
- Recursion instead of a loop statement, and PHP (LarAgent).
- Data flow through more than the loop's own function: a conversation filled by a callee, such as `conv.addToolResultsMessage(...)` with `apiConv` built from `conv` by a helper. li-code L0001 is predicted to stay missed. Its reply reaches the executor through a stream, a pattern match and a map, which this rule does not follow.
- Selection inside a callee in another file (shuttleslide L0004, L0005): the loop passes each whole tool call to `tools.dispatch(call, ...)`, and the lookup by `call.name` happens in `registry.py`. Rule 5 sees no selector in the loop's function.
- Selection by early exit (antvis/AVA L0002): the action tag comes from a regular expression over the reply text, not from a field, and the query runs after `continue` / `return` on the other tags, not inside a branch.

## Why the rule is not fitted to the misses

- It is the definition written as data flow: reply → executor → result → next call. It names no framework, repository, method or variable name.
- The model-call test, rule 1(c), uses message roles and SDK message builders. Every chat API in `raw_sdks.yaml` uses them, so it is not taken from one repository.
- Rule 5 is the definition's "the model chooses the tool", written as the three ways code picks a function by a value: a lookup, a branch or a dispatch call. Its field words come from the operator's wording of the condition, not from the misses.
- **Single-repo evidence (ADR-0040 O5):** the "one call per turn" and "tool list in a helper" categories each come from one repository (IntelliConnect, radar). The rule does not single them out. Any gain there is still reported as unproven until draw #2. Under the final prediction, all of dev-2's gain comes from two repositories (IntelliConnect 4, radar 1) and all of dev3's from one (wechat-group-ai): the whole F17 gain is marked single-repo evidence.

## Predicted gain (final upper bound, written before any code; not changed after scoring)

Applied to each current P1 miss under rules 1 to 5. The corpus code at each labelled loop was read on 2026-12-30.

| Label | Predicted | Selection (rule 5) |
|---|---|---|
| IntelliConnect L0001 | found: `process_llm_result(obj)` → `manage.runTool(...)` → `new ModelMessage(ModelMessageRole.USER.value(), "Observation: " + toolResult)` → `taskContext.append` → `taskContext.prepare(...)` → `callLLMForThought(question, messages, ...)` | (c) `res.get("action_name")` is an argument of `runTool` |
| IntelliConnect L0002 | found: `result.getFunctionName()` → `runTool` → a `ModelMessageRole.TOOL` message → `taskContext` → `callFunctionLlm` | (c) `functionName` is an argument of `runTool` |
| IntelliConnect L0003 | found: `action.getString("name")` split into `toolName` → `bashTool.run(args, ...)` and the other skill tools → an `Observation:` message with a role → `taskContext` | (b) an `if` / `else if` chain on `toolName.equals(...)` |
| IntelliConnect L0004 | found: `registry.refMap().get(result.getFunctionName())` → `callMcpFunction(functionRef, ...)` → a `ModelMessageRole.TOOL` message → `taskContext` | (a) map lookup |
| travisjeffery/radar L0002 | found: `msg.Content` → `repoCalls` → `a.Tools.Exec(toolCtx, call.Name, ...)` → `anthropic.NewToolResultBlock` → `messages` → `send(ctx, a.params(d, messages))` | (c) `call.Name` is an argument of `Exec` |
| c362305404-dot/wechat-group-ai L0001 | found: `_extract_json_block(raw_reply)` → `args` → `store.select_messages(spec)` and the other branches → `tool_result_text` → `tool_msg_text` → `conv.append({"role": "user", "content": tool_content})` → `call_model(conv)`. Read to the end on 2026-12-30: the result goes back at line 479 | (b) an `if` / `elif` chain on `action = str(parsed.get("action") ...)` |
| antvis/AVA L0002 | missed | none: the tag is a regex match on the text, and `engine.execute` runs after early exits, not in a branch |
| shuttleslide L0004, L0005 | missed | none in the loop's function: `tools.dispatch(call, ...)` looks up `call.name` in another file |
| li-code L0001, butterfish L0001, LarAgent L0001 | missed | (rules 1 to 3 already fail) |

| | dev-2 | dev3 |
|---|---|---|
| F17, final upper bound | **+5** (to at most 115/146 = 0.7877, from today's 110) | **+1** (to at most 7/17 = 0.4118, from today's 6) |

- **Restated in today's counts (2026-12-31, before any F17 code; the labels and the bound are unchanged).** Confirmed with the logged listing (`run_dev --list`, scoring runs 55 and 56, committed code `b957942`): the six predicted labels are still misses (IntelliConnect L0001 to L0004, radar L0002, wechat-group-ai L0001).
  - dev-2: at most +5, from 134 to **139/146 = 0.9521**. IntelliConnect tp 0 to at most 4 of 4 (fn 4 to 0); radar tp 2 to at most 3 of 3 (fn 1 to 0). Per-repository average (18 repositories): from 0.7370 to at most **0.8111**.
  - dev3: at most +1, from 11 to **12/19 = 0.6316** (dev3 grew from 17 to 19 positives in R12).
  - dev: at most +3, the three F17 positive fixtures (python L0035, ts_js L0015, go L0007), from 81 to 84 of 86; the six negative fixtures stay negative.
  - Single-repo evidence: dev-2's gain comes from two repositories (IntelliConnect 4, radar 1) and dev3's from one (wechat-group-ai).
- The draft's bound was +6 / +3. Rule 5 removes AVA L0002 from dev-2 and both shuttleslide labels from dev3. wechat-group-ai L0001 is now read in full and stays in.
- The gains are counted against today's misses. F12 to F16 run first and do not touch P1, so the P1 gain does not depend on their order.
- **dev3's S5 is reported only.** dev3 has 6 S5 positives, under A3's minimum of 10 for S5 (ADR-0003 Amendment A3, condition F12). Under this bound it would rise from 1/6 to 2/6 (0.3333). That number is reported, not judged: A3 is judged on draw #2 only.

**Main risk to precision:** any loop that sends a computed value back into a call. Rule 1 must show that `R` is a model call, rule 4 excludes retries, and rule 5 excludes loops where the reply does not choose the code.

## Fixtures (written from the definition, labelled before any F17 code runs)

In `bench/dev/`, committed as `bench(labels): dev fixtures for ADR-0044 F17` after the operator's "go".

- **Positives**, each with a different selection form:
  - Python (`python/toolloop/backend_loop.py`): an injected backend whose `complete(messages, tools=...)` passes the tool list under an unlisted name; the tool is picked by a dict lookup on `call["name"]`; results go back as `{"role": "tool", ...}`.
  - TypeScript (`ts_js/src/toolloop/planner.ts`): a prompt protocol; a JSON action is parsed from the reply, a `switch` on `step.action` runs the function, and an `Observation:` message with a role is pushed.
  - Go (`go/internal/toolloop/runner.go`): the tool list is built in a helper; `r.Reg.Run(ctx, block.Name, block.Input)` dispatches by name; results go back through `anthropic.NewToolResultBlock` and `anthropic.NewUserMessage`.
- **Negatives that must stay negative:**
  - a **structured-output retry**: the parsed answer is returned on success, and only a validation exception goes back;
  - a **single tool call with no loop**: the model picks a tool, the tool runs, and its result is returned to the caller without another model call;
  - a **plain retry-on-error loop**: the same model call is repeated after an exception or a rate limit, with nothing executed;
  - a **non-model cycle**: a crawler that fetches a page, parses its links and queues them for the next fetch, with no roles and no SDK. It tests rule 1;
  - a **chat loop with clean-up** (operator, 2026-12-30): the reply is cleaned up and formatted, appended to the history with a role, and the model is called again. Rules 1 to 4 hold; only rule 5 fails;
  - a **self-critique loop** (operator, 2026-12-30): a second model call reviews the first reply and its critique goes back into the next call. Rules 1 to 4 hold if the critic counts as an executor; rule 5 fails twice, because the critic is a model call and nothing selects it.
- **Shown staying negative, and the break.** When F17's code exists, every negative is a test that asserts no finding. Rule 5 is one function. A break that makes it accept every executor (the model-call exclusion included) must make both the clean-up and the self-critique tests fail. A second break that removes only the model-call exclusion leaves the self-critique test passing, because rule 5's selection also rejects it. That is defence in depth, and it is recorded as such in the evidence file.

*Readings made while writing the code (recorded 2026-12-31, before F17 was scored):*
- **Where the model-call exclusion sits.** It is the first test inside the rule-5 function (`tool_loop._Loop.selected`), so one break that makes rule 5 accept every executor also drops the exclusion (E1427: the clean-up, self-critique, early-exit, dispatcher, router and unchanged-reply tests fail). A break that drops only the exclusion (E1428) fails only the router test, where a reply field picks a second model call; the self-critique test keeps passing because nothing selects the critic. That is the defence in depth this ADR describes.
- **Values and names.** A value is followed by the dotted names it reads and the calls written in it. A read of `msg.content` counts as reading `msg`. A loop variable takes its collection's value. A field read through an index or a call (`msg.content[0].type`) counts on the dotted name at its root.
- **Rebuilding.** `C = append(C, x)`, `C = C + [x]` and `C += [x]` add to `C` as an append does.
- **A while loop's own test is not a branch** for rule 5b; `if`, `else`, `switch` and `match` are.
- **One finding per function**, at the first `R` in source order of its first loop that qualifies.

## Rework (operator decision 2026-12-31: one rework under ADR-0040 O5)

F17 on committed code `d54ced0` (scoring runs 57 and 58) was refused by the 0.02 rule: dev3/all lost more than 0.02 F1, from two new false positives, and the delta tool wrote no ledger line. The operator chose one rework: one logged listing of dev3, a general fix within rules 1 to 5 for each false-positive cause, the wechat-group-ai miss fixed only if its cause lies inside rules 1 to 5 as written, then one rescore on committed code. If that rescore is refused too, F17 is reverted and recorded as dropped.

**The listing.** Scoring run 59 (`run_dev --set dev3 --list`) on `06f8a28` gave the two false positives at solid-shuwen/shuttleslide L0008 and L0009 (both negative, ADR-0002 D2, structured-output retries), and the miss at c362305404-dot/wechat-group-ai L0001. The causes were then found on paraphrases written in the scratchpad, never by running the detector on the corpus files.

**R1, the cause of both false positives (rule 3).** In each loop the model chooses between an edit tool and a reject tool. The reject branch parses the reply's arguments into the same names the later edit path uses, and then returns. The data flow merged the two assignments, so the parse in the returning branch looked like an executor chosen by a branch on the tool name (rule 5b) whose result went back in the later tool message (rule 3). Rule 3 as written asks that *E's* return value be added to the conversation, and a value assigned in a body that leaves the function never is. Fix: a branch body whose last statement is `return`, `raise` or `throw` is sealed. Every name it assigns is renamed inside that body, from the assigning event on, so no read after the branch sees it. Neither false positive is an agent under K1, so neither goes to the operator: each loop offers one edit tool and one reject tool, returns as soon as a call succeeds, and sends back only parse and validation errors. That is the D2 structured-output retry.

**R2, the cause of the miss (rule 3 with rule 1c).** The loop filters a result list in place (`rows = [r for r in rows if word in r]`) before it renders the list into the conversation. The filter reads a value taken from the reply, so it counted as a rebuild of `rows` that carries E's result, and `rows` reaches `R` through the conversation. `returns_to` returned only the first such collection, `rows`. Rule 1c then failed (`rows` holds no message roles), and the conversation itself was never tried. Rule 3 names *a* conversation `C` that reaches `R`, and rule 1c asks whether it holds chat messages. Fix: rule 3 yields every qualifying collection, and rule 1 holds if any of them is a chat conversation. This lies inside rules 1 to 5 as written, so the miss is fixed rather than listed as a known limit.

**Left out.** `break` does not seal a body. Inside a C-style `switch`, a Go `select` or an inner loop it does not leave the outer loop, and a body ending in `continue` can hand its value back only from inside itself, which sealing does not touch. A switch body is never sealed as one body, even when its last case returns.

**Fixture (written from the cause, labelled before the rework code runs).** `bench/dev/python/toolloop/query_draft.py`, L0058, negative D2: a SQL query drafted with a submit tool or a decline tool through a passed-in backend. The decline branch computes `note` and returns; a later `note` from a syntax check is what goes back. It is not copied from the corpus file: the domain, names, the SDK shape (content blocks, `is_error`) and the control flow differ. A first draft that called an SDK directly was reported by the raw-SDK detector, not by F17, so it was changed to a passed-in backend. Both drafts were scanned in the scratchpad before the label commit, to confirm that the fixture shows the cause.

**Tests and breaks.** Five tests in `tests/discover/test_tool_result_loop.py`: a Python branch that returns, a TypeScript branch that throws, branches that fall through, a switch whose last case returns, and a filtered result list. Breaks E1446 to E1451. E1430 to E1432 are re-pointed to the changed rule 3 and rule 1 lines, with the same meaning.

## Result (scored once on committed code after the rework)

The first scoring (`d54ced0`, scoring runs 57 and 58) was refused by the 0.02 rule and is recorded above. After the rework (`5e70020`), F17 was scored once more, on committed code `17f95fd` (the rework plus the run-59 log line; scoring runs 60 and 61), and accepted: no stratum on any dev set lost more than 0.02 F1. The ledger line is `F17` in `bench/results/dev_deltas.jsonl`.

| Set | Predicted bound (restated 2026-12-31) | Actual |
|---|---|---|
| dev-2 pooled recall | at most 139/146 = 0.9521 | 134 to 138/146 = 0.9452 |
| dev-2 per-repository average recall | at most 0.8111 | 0.7370 to 0.7926 |
| dev3 | at most 12/19 = 0.6316 | 11 to 12/19 = 0.6316; false positives 0 to 1 |
| dev | at most 84/86 | 81 to 84/86, false positives 1 to 1 |

- **Where it came from.** dev-2: IntelliConnect 0 to 4 of 4. Radar L0002 is still missed, so dev-2 stops one short of the bound. dev3: wechat-group-ai L0001 (R2). dev: python L0035, ts_js L0015 and go L0007. All of it is single-repository evidence on dev-2 (IntelliConnect) and on dev3 (wechat-group-ai): not transfer evidence.
- **Branch sealing lost no true positive.** Logged listings before F17 (runs 55 and 56, on `b957942`, and the dev listing on the same code) and after the rework (runs 62 and 63, and the dev listing, on `17f95fd`; 62 and 63 are marked dirty only because the new ledger and null-result lines were not yet committed) were compared per label and per finding. No set has a newly missed label, and no finding present before is missing after.
- **The remaining dev3 false positive is not a tool loop.** wechat-group-ai's workflow `.github/workflows/ci.yml` line 28 runs `python -m py_compile … agent_engine.py` and then imports the modules. Once `agent_engine.py` holds its K1 finding, K3's third clause (`src/orthrus/discover/static/ci.py`, `script_paths` over the `run:` step) reports the step as a `ci_agent`. A syntax check and an import do not run the agent, and the line is unlabelled, so it counts as a false positive. It comes from the existing CI rule, not from rules 1 to 5, and is left as it is: no new fixes after F17. Both shuttleslide false positives (L0008, L0009) are gone.

## Options considered

- **(a) F17 as above. Proposed.**
- (b) Widen F10's proxies (more tool-list names, dispatch through a helper). Rejected: it adds names taken from the misses, which is the fitting ADR-0040 O2 rejects.
- (c) No second P1 step. P1 then stays at F10's gain, and dev3's S5 stays at 1/6.

## Decision

Adopt (a), F17, with rule 5 (operator, 2026-12-30). The fixtures are labelled first, at a label stop. F17's code is written last in the round, after F12 to F16, and is scored once under the 0.02 rule.

## Consequences

- One IR addition: per loop, the calls and the flow of values between them (each call's argument sources and result targets, and the adds to collections). This is the largest IR change of the round.
- Rule 5 also needs, per call, the enclosing branches and the selector they compare, and the lookups (index, get, getattr, reflection) whose key is a selector.
- F17 runs after F16 under the 0.02 rule, and it may be reworked once (ADR-0040 O5). Draw #2 stays untouched until the freeze.

## Sources

- ADR-0002 D1 K1 (conditions B and C, and the clarifications of 2026-12-10 and 2026-12-11), D2 (the structured-output retry clarification of 2026-12-29).
- ADR-0040 (P1, O2, O5), ADR-0042 (F10, A1, A2), ADR-0043.
- Scoring run 16 (`bench/results/dev_scoring_runs.jsonl`), and the dev-2 misses at the round's start (`run_dev.build(corpus_set="dev2")`, 2026-12-30). The fetched corpus code at the labelled lines, read 2026-12-30.

## Status

Accepted 2026-12-30 with the operator's changes (rule 5, the two negatives, the final bounds, the S5 note). F17's code runs last. First scoring refused by the 0.02 rule (2026-12-31); one rework (operator, 2026-12-31); accepted on its rescore (2027-01-01).
