# ADR-0007: Benchmark corpus layout, label format, and scorer

## Context

Phase 2 builds the measuring instrument before anything is measured. BUILD_PROMPT §8.1 defines the unit of truth and matching. §8.2 lists the corpora. §0.11 requires labels to be committed before the tool runs on a corpus. ADR-0002 sets the labelling rules: kinds K1–K5, D2 negatives, D3 uncertain, the D4 label schema and D5 matching with `window = 3`. This ADR fixes what ADR-0002 left open:
- where corpora and labels live;
- how a file maps to a language stratum;
- the closed vocabulary for attributes;
- the scorer's input and output formats;
- the arithmetic;
- how label-before-results ordering is enforced.

## Options considered

### O1. Dev corpus layout
- **(a) One directory per stratum, `bench/dev/<stratum>/`, each with its own `labels.yaml` (`corpus: dev/<stratum>`), with file paths relative to that directory.** Chosen. The spec names this layout (§3.2: `bench/dev/<stratum>/…`). A stratum can be relabelled without touching the others, and per-stratum reports fall out of the layout.
- (b) One `bench/dev/labels.yaml` for everything. Rejected: one large file is harder to review, and a single edit invalidates every stratum's history.

Dev strata: `python`, `ts_js`, `go`, `java`, `csharp`, `mcp_config`, `ci`, `k8s`, `iac`.

### O2. Language stratum of a label or finding
- **(a) Derived from the file extension by a fixed table:**
  - `.py`, `.ipynb` → `python`
  - `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.mts`, `.cts` → `ts_js`
  - `.go` → `go`
  - `.java`, `.kt` → `java`
  - `.cs` → `csharp`
  - anything else (JSON, JSONC, TOML, YAML, HCL, Markdown, …) → `config_only`

  **Chosen.** It needs no extra label field, it applies identically to labels and findings, and it works for mixed corpora (synthetic holdout, OSS repos).
- (b) A `language` field on every label. Rejected: it duplicates information the path already carries, and findings would need the same field.

The holdout grouping `jvm_dotnet` = `java` ∪ `csharp` (ADR-0002 D5) is applied at report time.

### O3. Where the anchor must be (integrity check and matching)
ADR-0002 D4/D5 say the anchor must occur within ± `window` lines. Measuring that window from the whole span would give a 6-line label 6 + 2·3 lines of slack. A shifted fixture could then still pass the anchor check, and a finding on a neighbouring construction site could match.
- (a) Search `[line_start − window, line_end + window]` for the anchor. Rejected for the reason above.
- **(b) Each label declares one `anchor_line`, with `line_start ≤ anchor_line ≤ line_end`.** Chosen.
  - **Integrity:** the anchor text must occur **exactly once** in `[anchor_line − window, anchor_line + window]`. No occurrence is a "not found" error. Two or more is an "ambiguous" error. The line that matches is the label's **resolved anchor line**.
  - **Matching:** a finding matches when the resolved anchor line is in `[finding.line_start − window, finding.line_end + window]`. A long span gives no extra slack: shifting a fixture by more than `window` lines fails the check whatever the span length.

Ties follow ADR-0002 D5 exactly:
1. Candidate pairs are sorted by overlap descending. Overlap is the number of lines in both `[label.line_start, label.line_end]` and `[finding.line_start, finding.line_end]`.
2. Then by label `line_start` ascending.
3. Then by finding `id`, then label `id`.
4. Pairs are assigned greedily, one-to-one.

### O4. Arithmetic and output format
- (a) Floats. Rejected: §0.7 forbids floats for anything scored and serialised, and canonical JSON here is integers-only (ADR-0001).
- **(b) `fractions.Fraction` throughout. Serialised as raw integer counts plus fixed four-decimal strings, rounded half-even (`"0.8333"`). Output bytes are RFC 8785 canonical JSON.** Chosen. Output is byte-identical for identical inputs. `F1 = 0` when `P + R = 0`. P is reported as `null` when there are no findings, and R as `null` when there are no positive labels. F1 is `null` exactly when R is `null`. When there are positive labels but no findings, `TP = 0`, so R is 0 and F1 is 0, even though P is `null`.

### O5. Scorer location
- **(a) `bench/scorer/` (spec §3.2), as a plain Python package outside the shipped wheel, type-checked and linted like `src/`.** Chosen. The benchmark harness is not part of the product and must not ship to users.
- (b) `src/orthrus/bench/`. Rejected: it would ship benchmark code and label schemas in the wheel.

Label loading and validation live in `bench/labels.py`, which is separate from the scorer. Labels can be checked, including by the anchor-integrity test, without any scoring code existing.

### O6. Scorer input: findings
- **(a) A findings document: `{"findings": [{"id", "file", "line_start", "line_end", "kind", "attributes"}]}`, with `file` relative to the corpus root and `attributes` using the label vocabulary (O7).** Chosen. Phase 3 adds the conversion from `inventory.json` (`locations` → findings), so the scorer stays independent of detector internals. A **null detector** (`bench/scorer/null_detector.py`) emits `{"findings": []}`. It is the floor that every corpus must score against.
- (b) Score inventories directly. Rejected: that couples the scorer to the inventory schema's evolution.

### O7. Attribute vocabulary
The ADR-0002 D4 attributes are `framework`, `model_provider`, `tools`, `permission_classes`, `credential_refs` and `enabled`. The `framework` value is a closed list, defined in the label schema (`bench/scorer/labels.schema.json`). It is shared across languages: the same framework in Python and TS uses one id.
- K1 framework ids:
  - `openai-agents`, `langchain`, `crewai`, `anthropic-sdk`, `openai-sdk`, `llamaindex`, `google-adk`
  - `claude-agent-sdk`, `pydantic-ai`, `smolagents`, `strands`, `agent-framework`, `autogen`, `semantic-kernel`
  - `vercel-ai`, `mastra`, `langchain4j`, `spring-ai`, `langchaingo`, `custom`
  - `custom` means a hand-written loop over an SDK not otherwise listed.
- K2 uses the MCP client id as `framework`: `claude-desktop`, `claude-code`, `cursor`, `vscode`, `copilot-cli`, `codex`, `gemini-cli`, `antigravity`, `kiro`, `cline`, `zed`, `devin`. `tools` is the server name. `enabled` is required.
- K3 uses the action or agent id: `claude-code-action`, `codex-action`, `run-gemini-cli`, `copilot-coding-agent`, or a K1 id when the step runs an in-repo agent script.
- K5 uses `bedrock-agents`, `bedrock-agentcore` or `vertex-agent-engine`.
- K4 uses a K1 id when the workload runs an in-repo agent, otherwise omitted.

`model_provider` ∈ `openai`, `anthropic`, `google`, `aws`, `azure`, `mistral`, `xai`, `groq`, `openrouter`, `ollama` or `unknown`.

`credential_refs` are the names of environment variables, CI secrets, Kubernetes secrets or files that the corpus explicitly references **for that agent** and that hold a credential (API key, token, password). Endpoints, URLs and other non-secret configuration are not credentials. An SDK's implicit default (for example a client that reads `OPENAI_API_KEY` without the code naming it) is not counted. An empty list means "assessed: none referenced". `tools` are the tool names as the model sees them: the declared `name` if there is one, otherwise the function or method name. For an MCP server entry, the server key.

**Unassessed attributes are neutral**, the same idea as uncertain labels (ADR-0002 D3):
- An attribute the label omits is *unassessed* for that TP.
- It counts as neither right nor wrong: it is excluded from both the numerator and the denominator of that attribute's exact-match rate.
- For each attribute, the report gives `assessed`, `matched`, `rate` (matched / assessed, or `null` when nothing was assessed) and a separate `unassessed` count, so the reader can see how much of the rate rests on how many labels.

`permission_classes` are **not assessed in v1 labels**, because the taxonomy (`policy/risk/permission_taxonomy.yaml`) is written in Phase 9. They will be added in a later `bench(labels)` commit once it exists. An omitted attribute is "not assessed" (ADR-0002 D4).

### O8. Enforcing "labels before results" (§0.11)
A **corpus set** is a directory directly under `bench/` that holds labelled corpora: `bench/dev/` (all dev strata), `bench/synthetic_holdout/`, and later `bench/oss_holdout/`, `bench/clean/` and `bench/runtime/`.
- **(a) A test that reads git history.** For every corpus with results it requires the following.
  - The first commit that added the corpus's `labels.yaml` is a strict ancestor of the first commit that added any result for that corpus.
  - That label commit's subject starts with `bench(labels):`.
  - **Every path the label commit touches is inside one corpus set's directory, `bench/<set>/`.** Nothing outside it is allowed: no scorer, detector, test, schema, script or doc. `bench(labels): dev v1` may touch all of `bench/dev/`, but nothing else.

  Results are identified by a `corpus` field inside each file in `bench/results/` (JSON or JSONL). Any result file on disk must name corpora whose labels are tracked in `HEAD`. CI checks out full history (`fetch-depth: 0`), and the test fails rather than skips on a shallow clone. **Chosen.**
- (b) A CI-only check on pull requests. Rejected: it doesn't protect pushes to `main`, and it can't be run locally.

**Label commits are a mid-phase stop** (operator decision, 2026-12-06). Before any `bench(labels): …` commit, Claude Code stops and shows the operator:
- the label diff stats (files and lines, labels added, changed and removed, per corpus);
- the label-integrity results.

It commits only after the operator replies "go". This way §0.1 (no commits before confirmation) and §0.11 (labels committed before the tool touches them) don't conflict: the label commit gets its own confirmation, and scorer and detector work starts only after it.

### O9. Report shape
The scorer report has:
- `corpus`, `window` and `label_files` (path → SHA-256 of the labels file);
- `totals`: tp, fp, fn, uncertain_matched, uncertain_total, labels_positive, labels_negative, P, R and F1;
- `by_language`, `by_framework` and `by_kind`, each with the same counters;
- `attributes`: for each attribute, `assessed`, `matched`, `rate` and `unassessed` (O7).

Dev reports also list unmatched positives and false positives by file and line. **Holdout reports are generated with `--totals-only`.** It omits every per-file and per-label detail: no file names, line numbers, label ids or finding ids. It keeps the aggregate counters for `totals`, `by_language`, `by_framework` and `by_kind`. Per-stratum totals are aggregates, not per-file results, and §8.4 requires them: "the stratified holdout report must show transfer". The ADR-0003 transfer floor needs per-language holdout recall (§0.11: totals only, no per-file results). **Small strata are merged** (operator decision, 2026-12-06):
- In `--totals-only` reports, every stratum with fewer than 10 positive labels is merged into one `other` bucket. This applies within each of `by_language`, `by_framework` and `by_kind`.
- A stratum with only a handful of labels could otherwise reveal per-file results.
- 10 is the ADR-0003 transfer-floor threshold, so every stratum the gate judges is still reported on its own.
- The merged bucket lists how many strata it contains, but not their names.
- Since ADR-0003 Amendment A1, a holdout report over several repositories also carries `per_repo_average` (precision, recall and F1 averaged with equal weight per repository, plus the number of repositories in each mean) next to the micro `totals`. It reports no per-repository values.
- Dev reports are not merged. FPs are stratified by the matched negative label's framework if there is one, otherwise by the finding's framework, otherwise `none`. TPs and FNs are stratified by the label's framework.

### O10. Holdout guard in the scorer
- **(a) The scorer refuses a holdout corpus (`synthetic_holdout`, `oss_holdout`, `clean`, `runtime/holdout`) unless both conditions hold: `--totals-only` is given, and `ORTHRUS_HOLDOUT_UNSEAL` is set in the environment.** Chosen. It fails closed: a mistaken dev-style run on a holdout produces no report at all. Phase 4's `make bench-holdout` adds the per-phase ledger and its refusal to score the same phase twice.
- (b) Rely on discipline only. Rejected: §0.11 exists because discipline failed before (JANUS).

### O11. Determinism of benchmark code
- **(a) The §0.7 wall-clock grep also covers `bench/` Python, excluding the corpora. Benchmark code may not read the clock at all, not even through `orthrus.clock`.** Mutation M10 ("add `datetime.now()` in a scorer", BUILD_PROMPT §9) now targets `bench/scorer/score.py`. A golden test runs the scorer CLI twice in-process and once in a fresh process and compares SHA-256 values. The committed null-detector dev result must equal a fresh run byte for byte. Chosen.
- (b) Grep `src/` only. Rejected: scorer output is committed (`bench/results/`) and must be byte-identical.

### O12. Null detector run (P2-A6)
- **`make bench-null` runs the null detector on the dev set only.** It scores every `bench/dev/<stratum>` and writes one report, `bench/results/dev_null.json`: per-corpus reports plus micro totals over the set. Every corpus in it is named in a `corpus` field (O8). It never touches a holdout. Chosen.

## Decision

Adopt O1(a), O2(a), O3(b), O4(b), O5(a), O6(a), O7, O8(a), O9, O10(a), O11(a) and O12. ADR-0002 D4 gains these constraints:
- every label has an `anchor_line` (O3), and the anchor is tied to that one line, not to the span;
- `labels` may be empty (the clean corpus);
- a corpus file may set `clean: true`, which makes every finding an FP;
- the label schema is closed (`additionalProperties: false`).

## Consequences

- Every number later reported in the README traces back to committed labels, committed findings and a deterministic scorer.
- Line shifts in fixtures are caught by the anchor-integrity test, not silently absorbed.
- The framework vocabulary is closed. A new framework needs a schema change and a new `bench(labels)` commit, which keeps label sets comparable over time.
- Permission-class accuracy can't be reported until Phase 9.
- Full-history checkout in CI makes the checkout slightly slower.

## Sources

- Build spec `docs/BUILD_PROMPT.md` §0.7, §0.11, §3.2, §8.1, §8.2.
- ADR-0002 (labelling rules, D4 schema, D5 matching).
- Python `fractions` module, accessed 2026-12-06: https://docs.python.org/3/library/fractions.html
- `actions/checkout` `fetch-depth` input, accessed 2026-12-06: https://github.com/actions/checkout#usage

## Status

Proposed (Phase 2).
