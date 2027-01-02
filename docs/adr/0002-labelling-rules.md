# ADR-0002: Labelling rules, label schema, matching, holdout selection and independence review

## Context

ORTHRUS's accuracy claims rest on labelled corpora (spec §8). Labels are written by the builder (Claude Code), so the rules must be precise enough that a second person could reproduce them, and they must describe **ground truth**, not what ORTHRUS happens to detect. A label set tuned to the tool's blind spots would inflate every number.

The anchor for "what is an agent" is the bill's definition. H.R. 10362 (119th) IH §2(c)(4) defines an AI agent as a software-based system that (A) uses an AI model to perceive, plan, or make decisions; (B) autonomously interacts with other software, digital services, users, environments, or AI agents on behalf of a person or organization; and (C) involves minimal or no human interaction beyond its initial direction. All three conditions must hold.

Static evidence cannot observe behaviour, so this ADR translates the three conditions into observable code and configuration patterns.

## Options considered

### O1. Unit of labelling

- **(a) One label per agent construction site** (the statement, config entry or resource block that brings an agent into being), with a verbatim anchor. **Chosen.** It is countable, maps to a finding location, and survives refactors that move code around (anchors, not line numbers, are authoritative).
- (b) One label per file containing an agent. Rejected: loses multiplicity (two agents in one file count as one) and lets a detector score a hit for the wrong agent.
- (c) One label per repository ("contains agents: yes/no"). Rejected: far too coarse to measure precision.

### O2. Treatment of ambiguous cases

- **(a) Three-valued labels: `positive`, `negative`, `uncertain`.** Uncertain labels are neutral (D3). **Chosen** (accepted by the operator, 2026-12-06), with a cap: if any corpus goes over 10% uncertain labels, the rules are too vague and this ADR must be revised before that corpus is scored.
- (b) Force every case to positive or negative. Rejected: forces coin-flips that add noise in an unknown direction.

### O3. Match window

- (a) Exact line match. Rejected: harmless formatting differences (a multi-line constructor reported at its first vs last line) would count as misses.
- **(b) Anchor within the finding's span ± `window` lines, `window = 3`.** **Chosen** (accepted by the operator, 2026-12-06). Three lines absorb decorators, wrapped arguments and a leading comment, while staying smaller than the typical distance between two agents in the same file.
- (c) Same file only. Rejected: lets a finding on the wrong agent match.

### O4. Holdout selection

- (a) Hand-pick well-known agent repos. Rejected: cherry-picking, and well-known repos skew towards the frameworks' own examples.
- **(b) Scripted candidate search with fixed queries, committed candidate list, seeded random draw under per-stratum quotas.** **Chosen** (spec §8.3).

## Decision

### D1. What counts as an agent (positive labels)

A construction site is **positive** when it matches one of the following kinds and the agent would actually run as written (not commented out, not in a string, not in documentation).

**K1. `framework_agent`**: code that assembles all three of:

1. **Model client** (bill condition A): a client or model object from an LLM SDK or agent framework (for example an OpenAI, Anthropic, Gemini, Bedrock or local-model client, or a framework `model=`/`llm=` argument).
2. **Tool binding** (condition B): one or more tools the model can cause to be executed: functions passed as `tools=`, decorated with a framework tool decorator, registered on an agent, or MCP servers attached to the agent. *Clarification (operator, 2026-12-11):* tools defined by a prompt protocol also count: the prompt tells the model to answer in a fixed action format, and the code parses that answer, executes the named action and sends the result back to the model. This is consistent with an existing Phase 4 holdout label and with the dev-2 label at `antvis/AVA` `src/analysis/loop.ts`.
3. **Autonomous loop** (condition C): something that repeatedly calls the model and executes the tools it selects without a human step between iterations: a framework runner (`Runner.run`, `crew.kickoff`, `agent.run`, graph `invoke`), or a hand-written loop that sends tool results back to the model. *Clarification after the independence review (operator, 2026-12-10):* calling the model again with the result of a tool it chose satisfies condition C, even if this happens only once (one tool round). Code that runs a tool the model chose but never sends the result back to the model does not satisfy C, and neither does a model whose choice is carried out with no further model call on its result.

A framework constructor whose documented semantics include all three (for example `create_agent(model, tools)`, `Agent(..., tools=[...])` in the OpenAI Agents SDK, CrewAI `Agent(..., tools=[...])`, ADK `LlmAgent(..., tools=[...])`) is positive at the constructor even if the runner call is in another file. The anchor is the constructor call.

A **raw SDK tool-use loop** (for example `anthropic` `messages.create(..., tools=...)` inside a loop that executes `tool_use` blocks and appends `tool_result`) is positive. The anchor is the `create` call inside the loop.

**Agent CLI launches** (operator decision, 2026-12-10, making code consistent with K3): code that launches a packaged agent CLI in an agent mode is **positive** as `framework_agent`. Agent modes are the non-interactive print or exec modes (for example `claude -p` / `--print`, `codex exec`, `gemini -p`, `kimi --print`) and agent-protocol sessions (for example ACP, `--acp` / `acp`). The CLI supplies the model client, the tools and the loop, which is why K3 already counts a `run:` step that invokes such a CLI. This rule applies the same reading to code and scripts.

- **One label per agent-mode command written in the repo:** a subprocess argument list, a command template, a default-argument string or a configuration value that names the agent-mode flag or subcommand. The anchor is the line that names that flag or subcommand.
- **Negative** when the invocation turns off every tool (for example `--tools ""`): D2's single call with no tools.
- **Mode settled by the vendor's documentation** (clarification after the independence review, operator, 2026-12-10). Whether an invocation runs in an agent mode is decided by the CLI vendor's documentation where it covers the case. The label note cites the page. For example, Gemini CLI documents that input piped to it runs headless, and GitHub's "Running GitHub Copilot CLI programmatically" page shows piping a prompt to `copilot` (`echo "…" | copilot`) as a way to run it programmatically. So a prompt piped on stdin to either is an agent mode even without `-p`. With no flag to anchor on, the anchor is the line that names the CLI executable. (The example first given here, "prompt piped on stdin with no agent-mode flag" as uncertain, was wrong for Gemini CLI: review item #13.)
- **Uncertain** (D3) only when neither the corpus nor the vendor's documentation settles the mode.
- **Not covered:** launches of a CLI's interactive session, which the user drives, and non-agent subcommands (`--version`, `doctor`, usage or rate-limit queries). They are not labelled by this rule.

A framework agent constructed **without any tools** is positive only if the framework's runner gives it built-in actions (for example handoffs to other agents, code execution, or built-in search tools). Otherwise it is a chat wrapper and negative (see D2).

**K2. `mcp_server_config`**: each server entry in an MCP client configuration file at a location listed in ADR-0001 Appendix A.1 (or a location documented by the client vendor). One label per server entry. The anchor is the server's key line (for example `"filesystem": {`). Rationale: the entry grants a tool to an agent harness; the harness itself is an agent and the entry is its tool binding, so the entry is the inventory unit that an operator would disable.

Entries that are explicitly disabled in the file (`"disabled": true`, `enabled = false`) are still **positive** (they exist and can be re-enabled), with attribute `enabled: false`.

*Clarification (operator, 2026-12-31, after fix F13 was scored; recorded as architect relabel R12 in `bench/dev3/architect_relabel.md`):* a plugin's MCP config at the plugin location the client vendor documents is **positive**, because the client loads it when the plugin is installed. Examples are an inline `mcpServers` entry in a Claude Code plugin's `.claude-plugin/plugin.json` (https://code.claude.com/docs/en/plugins-reference) and the `mcp.json` at the root of a Cursor plugin whose manifest is `.cursor-plugin/plugin.json` (Cursor's plugin specification, https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/README.md#repository-structure), both accessed 2026-12-31. The label note cites the vendor page. A location the vendor does not document stays negative. A template that users copy and edit (into `.cursor/mcp.json`, `.vscode/mcp.json`, `~/.codex/config.toml`, or a framework's default config) stays D2, as with LarAgent in R04.

**K3. `ci_agent`**: a CI job step that runs an agent: a step using a known agent action (for example `anthropics/claude-code-action`, `openai/codex-action`, `google-github-actions/run-gemini-cli`), a `run:` step that invokes an agent CLI in non-interactive agent mode, or a `run:` step that executes a script that is itself a K1 agent in the same repo (including a script that launches an agent CLI under the K1 agent-CLI rule). The `copilot-setup-steps` job in `.github/workflows/copilot-setup-steps.yml` is positive (it provisions the Copilot coding agent). One label per step (per job for Copilot). The anchor is the `uses:` or `run:` line. *Clarification (operator, 2026-12-11):* for a per-job label (the Copilot `copilot-setup-steps` job), the anchor is the job key line (`copilot-setup-steps:`).

**K4. `k8s_workload`**: a Deployment, StatefulSet, DaemonSet, Job or CronJob whose container runs an agent: its image is a known agent runtime, or its command/entrypoint runs a K1 agent from the same repo, or it is documented in the repo as running an agent. Holding an LLM API key alone is **not** enough. One label per workload. The anchor is the `kind:` line's `metadata.name` value line.

**K5. `managed_cloud_agent`**: an IaC resource that creates a managed agent: `aws_bedrockagent_agent`, `aws_bedrockagentcore_agent_runtime`, `google_vertex_ai_reasoning_engine` (and equivalents in CloudFormation/CDK/Bicep where the resource type is the same service object). One label per resource block. The anchor is the `resource "<type>" "<name>"` line. Action groups, aliases, gateways, gateway targets, memory, browser and code-interpreter resources are **attributes** of an agent, not separate agents. Azure Foundry accounts and projects are not agents (ADR-0001 A.5).

**K6. `runtime_observed`** and **K7. `wellknown_card`**: labelling rules for log corpora and agent cards are written in the Phase 10 runtime ADR, before those corpora are labelled. In outline: a runtime positive is a source (workload or host) that sends traffic to an LLM or MCP endpoint in a pattern consistent with tool-use (repeated calls within a session window); a well-known positive is a reachable, schema-valid agent card.

### D2. What is not an agent (negative labels)

Labellers record negatives where a plausible detector might fire, so precision is measured on hard cases, not only on empty files.

- A single LLM call with no tools, or with a tool schema used only to force structured output (the tool is never executed).
- *Clarification (operator, 2026-12-29, made before any fresh-set scoring and consistent with the existing labels MERIDIAN L0004, BOURSE L0001–L0002 and dev fixture L0030):* A loop that gives the model one or more "answer" tools and returns as soon as one call succeeds, feeding the tool result back only after a failed or invalid call, is structured output with retries: negative (D2, note starting "structured-output retry"). It is a positive only when the loop continues after successful tool calls, so the model takes further steps using their results.
- A chat loop where a human supplies every turn and no tools are executed.
- Prompts, agent descriptions or code in documentation: Markdown, reStructuredText, docstrings, comments, string literals.
- Commented-out code or config.
- **Tests** (rule accepted by the operator, 2026-12-06): agents constructed under test paths (`test/`, `tests/`, `__tests__/`, `*_test.go`, `*Test.java`, `*.test.ts`, `*.spec.ts`, `test_*.py`, `*_test.py`, `conftest.py`) are **negative** whether or not the model is mocked: they are not deployed and do not act on anyone's behalf. Example and sample directories (`examples/`, `samples/`, `cookbook/`) are **in scope** and labelled normally, because they are runnable.
- **MCP server implementations** (code that builds an MCP server with the TS, Go, Python or C# SDK) are **not agents**: they are tool providers. They are labelled `negative` with `note: tool_provider`. ORTHRUS may record them as tool evidence attached to agents, but a finding that reports one *as an agent* is an FP. **Accepted by the operator, 2026-12-06:** the MCP TypeScript SDK server was removed from the agent detectors in BUILD_PROMPT.md §5.2. Reporting server implementations as a separate finding kind, outside agent metrics and the ADR-0003 gate, is on the roadmap (BUILD_PROMPT.md §12).
- The framework's own source code (for example the library that defines `Agent`) and vendored copies of it.
- `actions/ai-inference` steps and similar single-inference actions with no tool execution.
- Kubernetes workloads or CI steps that only hold an LLM key and make single calls.
- Azure Foundry accounts/projects, Bedrock knowledge bases, model endpoints and other platform resources that are not agents.
- Jupyter notebooks are code: their code cells are labelled under the same rules (an agent in a notebook is positive).

### D3. Uncertain

Use `uncertain` only when the evidence in the corpus cannot settle the question (for example a K8s workload whose image is built elsewhere and has no in-repo documentation, or a factory whose output depends on runtime config). Each uncertain label states why in `note`.

Uncertain labels are **neutral** (accepted by the operator, 2026-12-06):

- they are excluded from both the TP and FN counts;
- a finding that matches an uncertain label is not an FP (and not a TP);
- uncertain counts are reported separately, per corpus and per stratum, next to P/R/F1;
- **cap:** if any corpus goes over 10% uncertain labels, the rules in this ADR must be revised (and that corpus relabelled) before it is scored.

### D4. Label schema

One `labels.yaml` per corpus (or per holdout repo), validated by `bench/scorer/labels.schema.json` (written in Phase 2):

```yaml
corpus: oss_holdout            # dev/<stratum> | synthetic_holdout | oss_holdout | clean | runtime/{dev,holdout}
repo: owner/name               # holdout only; plus commit SHA from manifest.yaml
labels:
  - id: L0001                  # unique within corpus, never reused
    file: src/agent.py         # relative to corpus or repo root, '/' separators
    line_start: 42
    line_end: 47
    anchor: "Agent(name=\"triage\""   # verbatim substring of the source at line_start..line_end (± window)
    polarity: positive         # positive | negative | uncertain
    kind: framework_agent      # D1 kinds; for negatives, the kind a detector might wrongly report
    attributes:                # positives only; omitted attribute = not assessed
      framework: openai-agents
      model_provider: openai   # openai | anthropic | google | aws | azure | mistral | ... | unknown
      tools: [lookup_order, refund]          # names as declared; sorted
      permission_classes: [net, pay]         # from policy/risk/permission_taxonomy.yaml
      credential_refs: [OPENAI_API_KEY]      # names only, never values; sorted
      enabled: true            # K2 only
    rule: D1.K1                # the clause of this ADR that justifies the label
    note: ""                   # required for uncertain and for tool_provider negatives
```

**Anchors.** An anchor is a short verbatim fragment (≤ 120 characters, no line breaks) that uniquely identifies the construction site within ± `window` lines of `line_start`. Anchors must not contain secret values. The Phase 2 anchor-integrity test fails if an anchor is not found at its declared lines ± window.

### D5. Matching and attributes

- **Match:** same file, same kind, and the label's anchor occurs within the finding's reported line span extended by `window = 3` lines on each side. Each label matches at most one finding and vice versa; ties are broken greedily by largest span overlap, then smallest `line_start`, then finding ID (deterministic).
- **Scoring:** positive matched → TP; positive unmatched → FN; finding matched to nothing or to a negative → FP; a finding matched to an uncertain label is neutral (D3: neither TP nor FP, and the label is not an FN). Clean corpus: every finding is an FP.
- **Attributes** (scored over TPs only, reported separately from P/R/F1): `framework`, `model_provider` exact string match after lower-casing; `tools`, `permission_classes`, `credential_refs` exact set match; per-attribute exact-match rate.
- **Strata:** language (`python`, `ts_js`, `go`, `java`, `csharp`, `config_only`) and framework. Holdout quotas group `java` and `csharp` as `jvm_dotnet`.

### D6. OSS holdout selection criteria and quotas

1. **Licence:** MIT, Apache-2.0, BSD-2-Clause or BSD-3-Clause, as reported by the GitHub licence API and confirmed in the repo's licence file at the pinned SHA.
2. **Activity** (≥ 10 stars rule accepted by the operator, 2026-12-06): at least one commit in the 12 months before the selection date, and at least 10 stars (filters throwaway repos without favouring famous ones).
3. **Exclusions:** forks; archived repos; tutorial-only or course repos (README self-describes as tutorial/course/workshop, or more than half the files are docs); the agent frameworks' own repositories and any repo vendoring a framework's source; awesome-lists; repos owned by the operator or containing ORTHRUS; repos whose tarball exceeds the `policy/limits.yaml` total-bytes limit; any repo used in `bench/dev/`.
4. **Diversity** (accepted by the operator, 2026-12-06): at most one repo per owner (user or org) per stratum.
5. **Quotas:** strata `python`, `ts_js`, `go`, `jvm_dotnet`, `config_only`; target at least 8 repos per stratum where enough eligible candidates exist; any shortfall is recorded with the candidate count in `bench/oss_holdout/manifest.yaml`. Clean corpus: at least 10 repos with no agents under D1, drawn from the same licence/activity filters, spread across the language strata.
6. **Procedure:** `scripts/select_holdout.py` runs fixed `gh search code` / `gh search repos` queries written into the script, writes `bench/oss_holdout/candidates.json`, applies criteria 1–4, and draws per-stratum samples with a seed committed in `bench/oss_holdout/seed.txt` **before** the draw. Candidates, seed and manifest are committed before any labelling (spec §8.3 step 4).
7. **Pinning:** each holdout entry records repo, commit SHA, tarball SHA-256, licence and stratum; tarballs are fetched and verified at bench time and never vendored.
8. **Search-query neutrality:** the candidate queries search for framework *imports and config file names* across all supported frameworks, not for ORTHRUS-specific patterns; the query list is committed with the script and does not change after the first run.

### D7. Labelling procedure

- Label every agent and every hard negative in each holdout repo by reading the code, not by running ORTHRUS. ORTHRUS must not be run on a corpus before its labels are committed (§0.11; enforced by the Phase 2 git-history test).
- Labels for a corpus are committed alone (`bench(labels): …`).
- Each label cites the D-clause that justifies it.
- *Clarification (operator, 2027-01-02, ADR-0054):* from the fresh set's draw #2 on, files of these types are **out of scope**. They can never hold a positive under D1 (none of them runs an agent), so they are not given to the labeller and are never labelled, not even as D2 negatives:
  - documentation: `.md`, `.mdx`, `.rst`, `.txt`;
  - data: `.csv`, `.tsv`;
  - images: `.svg`;
  - lockfiles: `package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock`, `pnpm-lock.yaml`, `bun.lock`, `poetry.lock`, `uv.lock`, `Pipfile.lock`, `Cargo.lock`, `Gemfile.lock`, `composer.lock`, `go.sum`;
  - minified bundles and source maps: `.min.js`, `.min.css`, `.map`.

  `.json`, `.yaml`, `.yml`, `.toml` and shell files stay in scope, because MCP client configs and CI live there. The list is data (`bench/label_scope.json`), and the fresh-set prompt template says the same. Draw #2's folders 04 and 08, answered before this clarification, keep their labels in these types (ADR-0054). Earlier sets are unchanged.

### D8. Independence review

1. **Seed** (operator decision, 2026-12-10): the review seed is the full commit SHA of the OSS holdout label commit (`bench(labels): OSS holdout ground truth`). It is written to `bench/oss_holdout/review_seed.txt` and committed with this procedure, before any draw. A seed fixed by the labels themselves cannot be chosen after seeing a sample.
2. **Sampling procedure** (operator decision, 2026-12-10; replaces the proportional draw first written here, before any review). `scripts/sample_labels.py --seed <committed seed>` draws 20 labels from `bench/oss_holdout/*/labels.yaml`. Each label's stratum is its repository's stratum in `bench/oss_holdout/manifest.yaml`.
   - **4 labels from each of the 5 strata** (`python`, `ts_js`, `go`, `jvm_dotnet`, `config_only`).
   - In each stratum, **at least 1 negative**, and **an uncertain label wherever the stratum has one**.
   - **At most 2 labels from any one repository.**
   - **At least 3 labels made by the agent-CLI rule** (D1 K1 "Agent CLI launches" and the K3 script clause), because that rule is new. They are the labels whose `note` cites "agent-CLI rule": the 22 labels added under the rule and the 1 label it changed from uncertain to positive.
   - **Draw.** Attempt *n* = 0, 1, 2, … orders each stratum's labels by SHA-256 of `"<seed>:<n>:<repo>:<label id>"`, which needs no random-number library and gives the same result on every platform and Python version. In that order, take the first uncertain label (if the stratum has any), then the first negative not yet taken, then the next labels until the stratum has 4. The first attempt that also meets the repository cap and the agent-CLI minimum is the sample. If no attempt below 100,000 meets them, the script fails and nothing is drawn.
   - **Output.** For each label: number, label id, repository, stratum, polarity, kind, file and line range, a GitHub permalink at the pinned commit (`https://github.com/<repo>/blob/<sha>/<path>#L<start>-L<end>`), anchor, attributes and note. The last line gives the accepted attempt number. The output is deterministic, so its SHA-256 lets the operator confirm the sample.
3. The operator reviews each sample and marks it *correct* or *wrong*. A label is **wrong** if its polarity is wrong, its kind is wrong, or its location/anchor does not identify the construction site. Attribute errors are recorded separately.
4. If **2 or more** of the 20 are wrong: revise this ADR (the rule that produced the error), relabel the **whole** holdout, commit, and repeat the review with a new committed seed. No scoring happens until a review passes.
5. Limitation: sampling labels cannot reveal agents the labeller missed entirely (label FNs). As a partial check, the operator may additionally pick any one file per stratum and look for unlabelled agents; findings are reported in the review record.
6. **Review record, phase 4 (2026-12-10).** Sample drawn with seed `3c252c78ead14810f6859c65dfda6e59f9c4cf44` (accepted attempt 6, output SHA-256 `c45e51bd584ef9ad46bdff18762c1c18075896a159839f47184bd205bf85179c`). Result: 19 correct, 1 wrong (#13, DevoxxGenie L0008: labelled uncertain under the agent-CLI rule's uncertain branch, but Gemini CLI's documentation settles that piped input runs non-interactively). That is below the threshold of 2, so the review passes. **The review was done by the operator together with a separate Claude session that had no part in labelling and read the pinned source for every row. It was not a purely human review.** After the review, two clarifications were written into this ADR (D1 K1 condition C and the agent-CLI rule's documentation clause), and the labels they settle were relabelled in their own `bench(labels)` commit before any scoring.

## Consequences

- Recall is measured against what is really in the corpus, including agents ORTHRUS cannot see (dynamic assembly, notebooks, unusual frameworks). Expect a modest baseline.
- Excluding tests and MCP servers from positives makes ORTHRUS's job harder in a predictable way: detectors must learn path context and must not treat tool providers as agents.
- The 10% uncertain cap forces rule revisions rather than silent dumping of hard cases.
- Quotas may not be met for `go` and `jvm_dotnet`; shortfalls are reported, not padded.
- The single-human review is a real but limited independence check; the README's Limitations say so.

## Sources

- H.R. 10362 (119th) IH, §2(c)(4) and §2(c)(7), accessed 2026-12-05: https://www.govinfo.gov/bulkdata/BILLS/119/2/hr/BILLS-119hr10362ih.xml
- ADR-0001 Appendix A (surface locations and framework signatures, accessed 2026-12-05/06).
- Spec `docs/BUILD_PROMPT.md` §0.11, §8.
- Gemini CLI, "Automation" tutorial ("Positional arguments without the flag default to interactive mode, unless the input or output is piped or redirected") and "Headless mode" reference ("Headless mode is triggered when the CLI is run in a non-TTY environment"), accessed 2026-12-10: https://geminicli.com/docs/cli/tutorials/automation, https://geminicli.com/docs/cli/headless
- GitHub Docs, "Running GitHub Copilot CLI programmatically" ("Pipe a prompt to the `copilot` command:" followed by `echo "Explain this file: ./complex.ts" | copilot`), accessed 2026-12-10: https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/run-cli-programmatically. This is the page cited by the label note (operator decision, 2026-12-10).
- Supporting only: GitHub Copilot CLI programmatic reference (`--trust-folder`: "for a single new non-interactive session (`-p` or piped standard input)"; `-p`: "Execute a prompt in non-interactive mode"), accessed 2026-12-10: https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference

## Status

Proposed (Phase 0). Becomes Accepted when the operator confirms Phase 0.
