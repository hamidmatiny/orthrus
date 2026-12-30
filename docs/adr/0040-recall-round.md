# ADR-0040: A recall round before the final evaluation

## Context

- **Operator decision (2026-12-30):** the detector must improve recall before the final evaluation. Fresh draw #1 became dev set dev3 for that reason (ADR-0039).
- **Where recall stands with the frozen detector (`static-v2`, tag `detector-frozen-phase13`):**

| Set | Role | Positives | Found | Missed | False positives | Recall | Source |
|---|---|---|---|---|---|---|---|
| dev-2 | dev | 146 | 107 | 39 | 0 | 0.7329 | `run_dev.build(corpus_set="dev2")`, 2026-12-30 |
| author-dev | dev | 3 | 3 | 0 | 0 | 1.0000 | `run_dev.build(corpus_set="author_dev")`, 2026-12-30 |
| dev3 | dev | 17 | not yet scanned | | | | after its `bench(labels): dev3` commit |
| OSS holdout | validation, totals only (ADR-0026 O3) | 163 | 72 | 91 | 11 | 0.4417 | `holdout_ledger.jsonl`, line `phase-10` |

- **The OSS holdout stays totals-only.** ADR-0026 O3 made it a validation set, but §0.11 still allows its results only as totals: no per-file result in the repository, in logs or in chat. Its misses are therefore not grouped by pattern, and no fix is designed from them. It enters this round only as one totals line after the round (O4).

## The misses, grouped by general pattern (dev-2; dev3 to be added)

Each pattern is described by its code shape, not by the repository. The counts are dev-2 misses.

| # | Pattern | Repositories | Misses | Example shapes |
|---|---|---|---|---|
| P1 | **Hand-written tool loop with an indirect model call.** The model call goes through a wrapper method, an injected client or a helper in another file, so the same-file SDK-call predicate (ADR-0015 O3) never fires. The loop still sends tool results back. | 6 | 10 | `client.stream(conv, toolSchemas)` in a `while` loop; `callFunctionLlm(...)`; `a.chat(ctx, req{Tools: tools})`; `send(ctx, a.params(...))` in a `for turn` loop; a goroutine `CompletionRoutine(request, LLMClient, ...)`; `generateText` in a query/execute/feedback loop |
| P2 | **Agents from frameworks or constructors not in `frameworks.yaml`, or a subclass of a listed agent class.** | 5 | 5 | a subclass of a smolagents agent returned by a factory; `new Agent({...})` of pi-agent-core; `defineAgent({...})`; deepagents sub-agent specs; `cogito.ExecuteTools(llm, ...)` |
| P3 | **Agents in Jupyter notebooks.** ADR-0002 D2 says notebook code cells are code, but the static scanner reads no `.ipynb` file. | 1 | 15 | `weather_agent = Agent(` in a cell's `source` lines |
| P4 | **Microsoft Agent Framework extension methods on an unrecognised receiver.** `AsHarnessAgent` and `AsAIAgent` are listed, but they are missed when called on a wrapper (`new TracingChatClient(...).AsHarnessAgent(...)`) or on a variable whose type comes from elsewhere. | 1 | 5 | `chatClient.AsHarnessAgent(new HarnessAgentOptions`, `client.AsAIAgent(new ChatClientAgentOptions` |
| P5 | **An MCP client config passed explicitly to an agent CLI.** `claude -p --mcp-config <path>` makes the file at `<path>` a read location, though it is not a default one. | 1 | 3 | `blog/pipeline/mcp.json` read by `draft.sh` |
| P6 | **A repository's own agent CLI launched in a non-interactive mode.** `java -jar <repo jar> --print <prompt>`, where the jar is the repository's own K1 agent. | 1 | 2 | `command=f"java -jar {LICODE_JAR} --print ..."` |

## Options considered

### O1. Order of fixes
- **(a) Rank patterns by the number of repositories they cover, across dev-2 and dev3. Break ties by misses. Chosen (operator, 2026-12-30).** On dev-2 alone: P1 (6), P2 (5), then P3, P4, P5, P6 (1 each; by misses P3, P4, P5, P6). dev3's misses are added to the table before the first fix, and may change the order.
- (b) Rank by misses. Rejected: P3 would come first on the strength of one repository, which is the overfitting ADR-0014 guards against.

### O2. What a fix may be
- **(a) General rules only. Chosen.**
  - A fix describes a code shape that occurs in more than one place. No rule names a repository, path, file name or project-specific identifier.
  - A pattern seen in one repository (P3 to P6) is fixed only if its rule is the general form: notebook cells for P3, any receiver for P4, any `--mcp-config` path for P5, any in-repository agent entry point for P6.
  - Each fix comes with dev fixtures (`bench/dev/`) that reproduce the shape and its nearest negative. For P1 that is a structured-output retry loop, which is a D2 negative since 2026-12-29.
- (b) Allow framework-specific entries for frameworks seen once. Rejected: that is the JANUS failure that §0.11 records.

### O3. How each step is judged
- **(a) The 0.02 rule per step, on four groups: dev, dev-2, author-dev and dev3, plus the pooled rows (ADR-0014). Chosen.**
  - One ledger line per fix: `F10`, `F11`, … A step in parts is `F10a`, `F10b` (ADR-0027).
  - **Before F10:** dev3 joins the ledger. Its frozen starting point is `bench/results/dev3_v1.json`, scored with the frozen detector, like `author_dev_v1.json` (ADR-0026 O5). `bench/scorer/deltas.py` gains the group.
  - A step that costs any stratum of any group more than 0.02 F1 is refused, and reworked or dropped.
- (b) Judge only the pooled row. Rejected: it hides a loss in one stratum.

### O4. The OSS holdout in this round
- **(a) One totals scoring after the round, under a new unseal id. For the operator.**
  - Proposed id: `phase-13-recall`. The ledger refuses a second scoring for an id, and `phase-13` stays free for the final evaluation.
  - It is reported only as totals, with ADR-0026 O3's caveat that the holdout has been scored before and informed planning.
- (b) No holdout scoring in this round. Then the round is judged only on dev sets, which all of its fixes have seen.

## Predicted gains

- These are **upper bounds**: the gain if a fix catches every miss of its pattern and adds no false positive.
- Recall here is dev-2 recall, from 107 / 146. The OSS holdout's gain cannot be predicted: its misses are not looked at.

| Step | Pattern | dev-2 recall if every miss is caught | Main risk to precision |
|---|---|---|---|
| F10 | P1 | 117 / 146 = 0.8014 | structured-output retry loops (D2) and single calls in loops look like tool loops |
| F11 | P2 | 112 / 146 = 0.7671 | classes named `Agent` that are not agents |
| F12 | P3 | 122 / 146 = 0.8356 | notebook cells that only show code (D2 documentation) |
| F13 | P4 | 112 / 146 = 0.7671 | low: the methods are specific to the framework |
| F14 | P5 | 110 / 146 = 0.7534 | config copies passed only in documentation |
| F15 | P6 | 109 / 146 = 0.7466 | non-agent CLIs with a `--print` flag |
| all | P1 to P6 | 146 / 146 = 1.0000 | |

- A realistic expectation is below the upper bound. If each step catches about half of its pattern, dev-2 recall would be about 0.87. That is an estimate, not a measurement.

## Decision

Proposed. Plan the round as O1(a), O2(a) and O3(a). O4 is for the operator. The dev3 rows are added before any code.

## Consequences

- No code is written until the operator has seen this ADR with the dev3 rows.
- Until the round is complete and draw #2 is pinned (ADR-0041), the README cannot report a fresh-set result.
- **Every fix changes `src/orthrus/discover/` or `policy/`.** That is allowed once `bench/fresh/` is removed (ADR-0039 O3), and it ends before draw #2's capture, under a new freeze tag.

## Sources

- ADR-0002 D1, D2 (and its 2026-12-29 clarification); ADR-0014 (fix protocol, 0.02 rule); ADR-0015 O3 (the same-file SDK-call predicate); ADR-0026 O3, O5; ADR-0027 (fixes in steps); ADR-0039.
- `bench/results/holdout_ledger.jsonl` (the `phase-10` line); `bench/results/dev_deltas.jsonl` (R04).

## Status

Proposed 2026-12-30.
