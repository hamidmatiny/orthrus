# ADR-0040: A recall round before the final evaluation

## Context

- **Operator decision (2026-12-30):** the detector must improve recall before the final evaluation. Fresh draw #1 became dev set dev3 for that reason (ADR-0039).
- **Where recall stands with the frozen detector (`static-v2`, tag `detector-frozen-phase13`):**

| Set | Role | Positives | Found | Missed | False positives | Recall | Source |
|---|---|---|---|---|---|---|---|
| dev-2 | dev | 146 | 107 | 39 | 0 | 0.7329 | `run_dev.build(corpus_set="dev2")`, 2026-12-30 |
| dev3 | dev | 17 | 5 | 12 | 0 | 0.2941 | `run_dev.build(corpus_set="dev3")`, 2026-12-30, after `bench(labels): dev3` (baea4fd) |
| author-dev | dev | 3 | 3 | 0 | 0 | 1.0000 | `run_dev.build(corpus_set="author_dev")`, 2026-12-30 |
| OSS holdout | validation, totals only (ADR-0026 O3) | 163 | 72 | 91 | 11 | 0.4417 | `holdout_ledger.jsonl`, line `phase-10` |

- **The OSS holdout stays totals-only (operator, 2026-12-30).** ADR-0026 O3 made it a validation set, but §0.11 still allows its results only as totals: no per-file result in the repository, in logs or in chat. Its misses are not grouped or read, and no fix is designed from them. It enters this round only as one totals line after the round (O4).
- **The dev3 recall of 0.2941 is the first measure from the topic draw**, whose bias is independent of the detectors' patterns (ADR-0026 O4). It is far below dev-2's 0.7329 and below the OSS holdout's 0.4417.

## The misses, grouped by general pattern

Each pattern is described by its code shape, not by a repository.

| # | Pattern | dev-2 repos / misses | dev3 repos / misses | Repos | Misses | Example shapes |
|---|---|---|---|---|---|---|
| P1 | **Hand-written tool loop with an indirect model call.** The model call goes through a wrapper method, an injected client or a helper in another file, so the same-file SDK-call predicate (ADR-0015 O3) never fires. The loop still sends tool results back. | 6 / 10 | 3 / 4 | 9 | 14 | `client.stream(conv, toolSchemas)` in a `while` loop; `callFunctionLlm(...)`; `a.chat(ctx, req{Tools: tools})`; `llm.chat_with_tools(messages=..., tools=...)` in a `for iteration` loop; `raw = call_model(conv)` with a JSON action protocol; a recursive `run()` after `processTools` |
| P2 | **Agents from frameworks or constructors not in `frameworks.yaml`, or a subclass of a listed agent class.** | 5 / 5 | 1 / 1 | 6 | 6 | a subclass of a smolagents agent returned by a factory; `new Agent({ initialState: { model, tools } })` of pi-agent-core (in one dev-2 and one dev3 repository); `defineAgent({...})`; deepagents sub-agent specs; `cogito.ExecuteTools(llm, ...)` |
| P7 | **An agent-CLI launch whose flags are in an argument array or shell array,** or a CLI the policy does not list. The executable and its `-p` / `exec` flag are on different lines or in a variable. | 0 / 0 | 3 / 6 | 3 | 6 | `const args = ['-p', '--input-format', 'stream-json', ...]`; `['exec', ...]` for codex; `args=( -p "${TASK_PROMPT}" ...)`; `exec qwen "$PROMPT" --approval-mode yolo` |
| P5 | **An MCP client config referenced explicitly,** not at a default location: `claude -p --mcp-config <path>`, or a plugin manifest that names the file. | 1 / 3 | 1 / 1 | 2 | 4 | `blog/pipeline/mcp.json` read by `draft.sh`; `mcp.json` named in `.cursor-plugin/plugin.json` |
| P3 | **Agents in Jupyter notebooks.** ADR-0002 D2 says notebook code cells are code, but the static scanner reads no `.ipynb` file. | 1 / 15 | 0 / 0 | 1 | 15 | `weather_agent = Agent(` in a cell's `source` lines |
| P4 | **Microsoft Agent Framework extension methods on an unrecognised receiver.** `AsHarnessAgent` and `AsAIAgent` are listed, but they are missed on a wrapper (`new TracingChatClient(...).AsHarnessAgent(...)`) or on a variable whose type comes from elsewhere. | 1 / 5 | 0 / 0 | 1 | 5 | `chatClient.AsHarnessAgent(new HarnessAgentOptions`, `client.AsAIAgent(new ChatClientAgentOptions` |
| P6 | **A repository's own agent CLI launched in a non-interactive mode.** | 1 / 2 | 0 / 0 | 1 | 2 | `java -jar {LICODE_JAR} --print ...` |
| | **All** | 15 / 39 | 8 / 12 | | 51 | |

author-dev has no misses.

*P4's cause corrected (operator, 2026-12-31, before any F15 code; ADR-0048):* the receivers match. All five calls are already matched by their signatures, wrappers included. Each turns every built-in off and gives its tools as a call result, a call chain, a spread, a member of a local options variable, or through `FileAccessStore`, which the readers did not read as tools. F15 stays in its slot and within P4's five misses; ADR-0048 gives its rule.

## Recall per surface (the surfaces of the A3 draft, ADR-0041)

- **How surfaces are assigned.** Each positive label gets one surface from its `kind`, its anchor and its `framework` attribute:
  - `mcp_server_config` → S1;
  - `ci_agent` with a `uses:` anchor → S2, otherwise S2b;
  - `framework_agent` whose framework names an agent CLI (`claude-code`, `codex`, `gemini-cli`, `copilot-cli`, `antigravity`) → S4;
  - `framework_agent` whose framework is `custom`, `openai-sdk` or `anthropic-sdk` → S5;
  - any other `framework_agent` → S3.
- **The labels' own errors carry over.** dpolens's Qwen Code launch is labelled `custom`, because the schema has no Qwen value, so it counts as S5. mathmover's pi-agent-core agent is also labelled `custom`, and counts as S5.

| Surface | A3 floor (draft) | dev-2 | dev3 | author-dev | Pooled |
|---|---|---|---|---|---|
| S1 MCP config | 0.95 at documented locations | 0 / 3 (1 repo) | 4 / 5 (2 repos) | none | 4 / 8 = 0.5000 |
| S1, documented locations only | 0.95 | none | 4 / 4 | none | 4 / 4 = 1.0000 |
| S2 CI agent action (`uses:`) | 0.95 | 6 / 6 (2 repos) | none | none | 6 / 6 = 1.0000 |
| S2b CI run step | reported only | 3 / 3 (3 repos) | none | none | 3 / 3 = 1.0000 |
| S3 framework constructor | 0.95 | 60 / 86 = 0.6977 (11 repos) | 1 / 1 | 3 / 3 | 64 / 90 = 0.7111 |
| S4 agent-CLI launch | 0.90 | 19 / 19 (3 repos) | 0 / 5 (3 repos) | none | 19 / 24 = 0.7917 |
| S5 hand-written tool loop | 0.70, reported separately | 19 / 29 = 0.6552 (5 repos) | 0 / 6 (5 repos) | none | 19 / 35 = 0.5429 |

- **"Documented locations only"**: every S1 miss is a config read through an explicit reference (P5). The detector reads only documented locations, so the S1 labels it found are at documented locations, and the ones it missed are not.
- **Which floors look realistic now:**
  - **S1 (documented) and S2** already meet 0.95, on 4 and 6 positives.
  - **S3 is at 0.71.** Its misses are P3 (15, one notebook repository), P4 (5) and P2 (6). Reaching 0.95 needs P2, P3 and P4 fixed almost completely.
  - **S4 is at 0.79,** with all 5 dev3 misses being P7. A P7 fix is what decides 0.90.
  - **S5 is at 0.54.** P1 covers 14 of its 16 misses, so 0.70 needs most of P1.

## Options considered

### O1. Order of fixes
- **(a) Rank patterns by the number of repositories they cover, across dev-2 and dev3. Break ties by misses. Chosen (operator, 2026-12-30).** The order: P1 (9 repositories), P2 (6), P7 (3), P5 (2), then P3, P4, P6 (1 each; by misses 15, 5, 2).
- (b) Rank by misses. Rejected: P3 would come first on the strength of one repository, which is the overfitting ADR-0014 guards against.

### O2. What a fix may be
- **(a) General rules only. Chosen.**
  - A fix describes a code shape that occurs in more than one place. No rule names a repository, path, file name or project-specific identifier.
  - A pattern seen in one repository (P3, P4, P6) is fixed only in its general form: notebook cells for P3, any receiver for P4, any in-repository agent entry point for P6.
  - Each fix comes with dev fixtures (`bench/dev/`) that reproduce the shape and its nearest negative. For P1 that is a structured-output retry loop, a D2 negative since 2026-12-29.
- (b) Allow framework-specific entries for frameworks seen once. Rejected: that is the JANUS failure that §0.11 records.

### O3. How each step is judged
- **(a) The 0.02 rule per step, on four groups: dev, dev-2, author-dev and dev3, plus the pooled rows (ADR-0014). Chosen.**
  - One ledger line per fix: `F10`, `F11`, … A step in parts is `F10a`, `F10b` (ADR-0027).
  - **Before F10:** dev3 joins the ledger. Its frozen starting point is `bench/results/dev3_v1.json`, scored with the frozen detector, like `author_dev_v1.json` (ADR-0026 O5). `bench/scorer/deltas.py` gains the group.
  - A step that costs any stratum of any group more than 0.02 F1 is refused, and reworked or dropped.
- (b) Judge only the pooled row. Rejected: it hides a loss in one stratum.

### O4. The OSS holdout in this round
- **(a) One totals scoring after the round, under the unseal id `phase-13-recall`. Chosen (operator, 2026-12-30).**
  - It is reported only as totals, next to dev-2's result. The operator's reason: the gap between the two, dev-2 0.7329 against the OSS holdout's 0.4417 before the round, is the real measure of whether fixes transfer.
  - It comes with ADR-0026 O3's caveat that the holdout has been scored before and informed planning.
  - `phase-13` stays free for the final evaluation.
- (b) No holdout scoring in this round. Rejected by the operator.

## Predicted gains

- These are **upper bounds**: the gain if a fix catches every miss of its pattern and adds no false positive.
- dev-2 recall starts at 107 / 146 and dev3 recall at 5 / 17. The OSS holdout's gain cannot be predicted: its misses are not looked at.

| Step | Pattern | dev-2 recall if all caught | dev3 recall if all caught | Main risk to precision |
|---|---|---|---|---|
| F10 | P1 | 117 / 146 = 0.8014 | 9 / 17 = 0.5294 | structured-output retry loops (D2) and single calls in loops look like tool loops |
| F11 | P2 | 112 / 146 = 0.7671 | 6 / 17 = 0.3529 | classes named `Agent` that are not agents |
| F12 | P7 | 107 / 146 = 0.7329 | 11 / 17 = 0.6471 | argument arrays for non-agent CLIs, and `-p` meaning something else |
| F13 | P5 | 110 / 146 = 0.7534 | 6 / 17 = 0.3529 | config copies named only in documentation |
| F14 | P3 | 122 / 146 = 0.8356 | 5 / 17 = 0.2941 | notebook cells that only show code (D2 documentation) |
| F15 | P4 | 112 / 146 = 0.7671 | 5 / 17 = 0.2941 | low: the methods are specific to the framework |
| F16 | P6 | 109 / 146 = 0.7466 | 5 / 17 = 0.2941 | non-agent CLIs with a `--print` flag |
| all | P1 to P7 | 146 / 146 = 1.0000 | 17 / 17 = 1.0000 | |

- A realistic expectation is below the upper bound. If each step catches about half of its pattern, dev-2 recall would be about 0.87 and dev3 recall about 0.65. That is an estimate, not a measurement.

### O5. Rules against overfitting (operator, 2026-12-30)
- **A closed list.** The round consists of fixes F10 to F16 and nothing else:

| Fix | Pattern | Predicted dev gain, written before any code (upper bound) |
|---|---|---|
| F10 | P1 | dev-2 +10 (to 0.8014), dev3 +4 (to 0.5294) |
| F11 | P2 | dev-2 +5 (to 0.7671), dev3 +1 (to 0.3529) |
| F12 | P7 | dev-2 +0, dev3 +6 (to 0.6471) |
| F13 | P5 | dev-2 +3 (to 0.7534), dev3 +1 (to 0.3529) |
| F14 | P3 | dev-2 +15 (to 0.8356), dev3 +0 |
| F15 | P4 | dev-2 +5 (to 0.7671), dev3 +0 |
| F16 | P6 | dev-2 +2 (to 0.7466), dev3 +0 |

  - Each gain is that pattern's misses, from the starting point. A step taken in parts (F10a, F10b) counts as one fix.
  - No step is added, changed or repeated after its results are seen without a new ADR. A step that the 0.02 rule refuses may be reworked once within its pattern's rule; otherwise it is dropped and recorded as dropped.
  - These fix ids are ledger ids (ADR-0014). They are not the gate conditions F8 to F12 of ADR-0003 Amendment A3.
- **One round.** If draw #2 then fails any condition, it is not rescored after further changes. A new evaluation needs a new fresh draw.
- **Each fix is general:**
  - its rule is written in words and committed (this ADR, or an ADR it names) before its code;
  - the record says why the rule is not fitted to the repositories that motivated it.
- **The report after the round.** dev-2, dev3 and the single OSS-holdout scoring (`phase-13-recall`) are reported side by side. The gap between dev recall and OSS-holdout recall is stated plainly as the transfer measure.
- **Every scoring run on dev-2 and dev3 during the round is counted and recorded.**
  - `bench/scorer/run_dev.py` appends one line to `bench/results/dev_scoring_runs.jsonl` for each run on dev-2 or dev3. The line holds:
    - the corpus (`dev2` or `dev3`);
    - a sequence number;
    - the git commit and whether the working tree had changes;
    - the detector and the totals.
  - **From 2026-12-30 (operator):** when the working tree has changes, the line also holds `diff_sha256`. Every run is then tied to exact code. Delta runs are preferably scored on committed code. Runs 1 to 9 came before this rule and carry no hash.
    - The hash covers the bytes of `git diff HEAD --binary`, then every untracked file git does not ignore, as sorted paths with their bytes. The log itself is excluded.
    - That covers new files under `src/`, `bench/`, `scripts/` and `policy/` (operator, 2026-12-30). A run never carries the hash of an empty diff while new files are present.
    - The first version (a1c7cd6) hashed the diff alone and left untracked files out. It recorded no run before it was corrected.
- **Runs outside the log, and the logged inspection path (operator, 2026-12-31).**
  - **What ran outside the log.** During the F14 and F15 work, the detector was run on dev-2 and dev3 repositories by direct calls to the scanner, not through `run_dev`, so none of these runs is in `dev_scoring_runs.jsonl`:
    - the F15 diagnosis (2026-12-31): four scans of single dev-2 repositories, three of elbruno/mafclaw and one of Zhu1Li/li-code, two of them matched against the repositories' labels;
    - the two F15 listings for ADR-0048's removed-findings table: every finding on dev, dev-2, dev3 and author-dev, once at `6c4538b` and once at `4d61273`, without labels;
    - scans of Azure-Samples A2A_ADK_MCP during the F14 diagnosis, matched against its labels. Their number was not kept.
    - None of them changed a label, a predicted bound or a committed result. The bounds of F14 and F15 were written from the labelled misses, and their deltas were scored through `run_dev`.
  - **The rule from now on.** Every detector run on dev-2 or dev3 goes through `run_dev`, including diagnosis and before/after lists, and so is recorded. `python -m bench.scorer.run_dev --set <set> --list <file>` is the only inspection path: it writes every finding of every repository, with the scored details, and the run takes its sequence number in the log (`scoring_run` in the file). Direct calls to the scanner on those sets are not used.
- **No detector on an uncommitted corpus (operator, 2026-12-30).**
  - **The breach.** On 2026-12-30, the F11 dev fixtures were written into `bench/dev/` with their labels, uncommitted. The full test suite was then run. `tests/bench/test_deltas.py::test_committed_ledger_chains_and_matches_a_fresh_run` ran the detector over `bench/dev`, including those files, and failed.
    - Only the failing test's name was read, never its output.
    - The fixtures were stashed before the next run.
    - The fixtures and their labels were not changed afterwards. The operator kept them.
  - **The guard.** `bench/scorer/run_dev.py` refuses to score a set when any of its labelled corpus directories, inside a git work tree, has uncommitted or untracked changes. The refusal names the files, and it comes before any scan.
    - It covers every caller: `make bench-dev`, the delta ledger, and every test that scores the repository's own bench.
    - The holdout runners already refuse a dirty tree.
  - The round's report gives the counts.
  - Test-suite runs on the repository's own bench are not recorded, because tests may not change `bench/results/`. Two lines that early test runs wrote were removed before the log was first committed.
- **One override of the 0.02 rule (operator, 2026-12-30), a one-off and not a new rule.** F10b was refused by the 0.02 rule (dev3/all dF1 −0.1288) and accepted by the operator after seeing the refused line. It only reverses F10's own gain on the same repository, a gain that came through a stop check ADR-0042 A1 identified as not being dispatch. Against the state before F10, no stratum on any dev set is worse. The ledger line is marked `operator_override`. Reasons and numbers are in ADR-0042 A2. Every other step in the round stays under the 0.02 rule and the one-rework limit above.
- **F10's result:** dev-2 +1, dev3 +0, against the predicted +10 / +4.
- **Evidence for committed fixes (operator, 2026-12-30).** A fix is committed before its delta line, so that the line is scored on committed code. Its breaks are then shown with `make evidence-changed BASE=<the commit before the fix>`, never by moving HEAD. F11a and F11b were shown by soft-resetting HEAD and then restoring it, which left their commits unchanged. Every later step uses `BASE`.
- **F11's result (ADR-0043):** dev-2 +2, dev3 +1. That equals ADR-0043's narrowed prediction, against this table's +5 / +1. The three dev-2 misses that ADR-0043 left out are still missed.
- **F12's result (ADR-0045, scored on committed code `59ddb2c`, scoring runs 23 to 26):** dev-2 +0, dev3 +3 (to 9/17 = 0.5294). That equals ADR-0045's bound, against this table's +0 / +6. The three dev3 misses that ADR-0045 left out are still missed. F12 was built from dev3 misses alone, so its dev3 gain is not transfer evidence; F12b's part is single-repo evidence.
- **F12d's result (ADR-0045, Qwen Code's positional prompt from the vendor's source; scored on committed code `bcf95d6`, scoring runs 29 and 30):** dev-2 +0, dev3 +1 (dpolens L0002; to 10/17 = 0.5882), equal to its bound. Single-repo evidence, spotted through a dev3 label; not transfer evidence.
- **F13's result (ADR-0046, scored on committed code `aea4e61`, scoring runs 33 and 34):** dev-2 +3 (to 113/146 = 0.7740), dev3 +1 (to 11/17 = 0.6471), equal to its bound and to this table's. No new false positive. F13a and F13b each rest on one repository (single-repo evidence); not transfer evidence. The four labels are S1b, reported only.
- **F14's result (ADR-0047, scored on committed code `5ea5519`, scoring runs 45 and 46):** dev-2 +15, pooled recall 113 to 128/146 = 0.8767, per-repository average 0.6796 to 0.7175; dev3 +0 (11/19 = 0.5789); equal to its bound and to this table's. No new false positive. The whole dev-2 gain comes from one repository (A2A_ADK_MCP, 7/22 to 22/22): single-repo evidence, not transfer evidence.
- **F15's result (ADR-0048, scored on committed code `4d61273`, scoring runs 49 and 50):** dev-2 +5, pooled recall 128 to 133/146 = 0.9110, per-repository average 0.7175 to 0.7259; dev3 +0 (11/19); equal to its corrected bound. No new false positive; the empty-collection change removed only two dev fixture false positives and no true positive. The whole dev-2 gain comes from one repository (mafclaw, 28/33 to 33/33): single-repo evidence, not transfer evidence.
- **F16's result (ADR-0049, scored on committed code `0d65f4d`, scoring runs 53 and 54):** dev-2 +1, pooled recall 133 to 134/146 = 0.9178, per-repository average 0.7259 to 0.7370; dev3 +0 (11/19); equal to ADR-0049's bound, which was corrected from this ADR's +2 before any code (li-code L0005 is a keyword-argument launch, left unread). No new false positive. The gain comes from one repository (li-code): single-repo evidence, not transfer evidence.
- **F17's result (ADR-0044; refused on `d54ced0`, scoring runs 57 and 58; reworked once; scored on committed code `17f95fd`, scoring runs 60 and 61):** dev-2 +4, pooled recall 134 to 138/146 = 0.9452, per-repository average 0.7370 to 0.7926; dev3 +1 (to 12/19 = 0.6316) with one new false positive, a K3 `ci_agent` on a workflow step that compiles and imports the newly found agent file. One short of the restated bound on dev-2 (radar L0002 still missed); equal to it on dev3. Branch sealing lost no true positive on any dev set. Single-repo evidence on dev-2 (IntelliConnect) and on dev3 (wechat-group-ai), not transfer evidence. F17 is the round's last fix.
- **Single-repo evidence (operator, 2026-12-30).** A fix whose only evidence on a pattern comes from one repository is marked "single-repo evidence" in its ADR. It is reported as unproven until draw #2 is scored, whatever its delta line shows.

## Result of the round (2027-01-01)

The OSS holdout was scored once after the round, under `phase-13-recall`, at `36ff740` (`bench/results/holdout_ledger.jsonl`, totals only).

| Measure | Before the round (`phase-10`) | After the round (`phase-13-recall`) |
|---|---|---|
| OSS holdout micro recall | 0.4417 | 0.4540 |
| OSS holdout micro precision | 0.8675 | 0.8222 |
| OSS holdout per-repository precision | 0.8258 | 0.7740, below the 0.80 floor |
| dev-2 recall | 0.7329 | 0.9452 |
| dev3 recall | 0.2941 (5 of 17) | 0.6316 (12 of 19) |

- **The round's dev gains did not transfer to the holdout.** dev-2 recall rose by 0.2123; OSS-holdout recall rose by 0.0123.
- **The round added false positives on the holdout.** Micro precision fell, and per-repository precision is now below the 0.80 floor of ADR-0003 A1 and A2 F4.
- **Which fixes caused either change is unknown.** The holdout is read as totals only: its misses and its false positives are not listed, grouped or read, and no per-file result exists.
- This is the JANUS pattern that §0.11 warns about: fixes built from dev sets raised dev recall and did not carry over to unseen code. The README's gate row shows the fail, generated from the ledger.

## Decision

Adopt O1(a), O2(a), O3(a), O4(a) and O5 (operator, 2026-12-30).

## Consequences

- Until the round is complete and draw #2 is pinned (ADR-0041), the README cannot report a fresh-set result.
- **Every fix changes `src/orthrus/discover/` or `policy/`.** That is allowed now that `bench/fresh/` is removed (ADR-0039 O3), and it ends before draw #2's capture, under a new freeze tag.
- dev3's 17 positives are few: one dev3 miss moves its recall by 0.0588. Its row is a signal, not a stable estimate.

## Sources

- ADR-0002 D1, D2 (and its 2026-12-29 clarification); ADR-0014 (fix protocol, 0.02 rule); ADR-0015 O3 (the same-file SDK-call predicate); ADR-0026 O3, O4, O5; ADR-0027 (fixes in steps); ADR-0039; ADR-0041 (A3 draft).
- `bench/results/holdout_ledger.jsonl` (the `phase-10` line); `bench/results/dev_deltas.jsonl` (R04).

## Status

Accepted 2026-12-30 (operator): O1(a) to O4(a), and the O5 rules. Each fix's rule is recorded before its code.
The single-repo-evidence rule was added to O5 on 2026-12-30 (operator).
The `diff_sha256` field was added to the scoring-run record on 2026-12-30 (operator). On the same day it was extended to untracked files, and the uncommitted-corpus breach and its guard were recorded (operator).
