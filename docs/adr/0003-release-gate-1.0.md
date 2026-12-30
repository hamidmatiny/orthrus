# ADR-0003: Release gate for 1.0.0 (pre-registered)

## Context

ORTHRUS's previous sibling project (JANUS) raised dev F1 from 0.20 to 0.79 through fixes that did not transfer: its independent holdout moved only from 0.31 to 0.33. To prevent a repeat, the conditions for calling a release `1.0.0` are written down here, in Phase 0, before any detector exists and before any result has been produced on any corpus. This gate was approved by the operator as drafted in the build spec (Phase 0 A4) and is reproduced exactly.

## Options considered

- **(a) Relative recall gate tied to the sealed baseline, plus absolute precision, regression, clean-corpus, transfer and quality conditions.** Chosen and approved by the operator.
- (b) Absolute thresholds only (for example holdout F1 ≥ 0.8). Rejected: the right absolute level cannot be known before the corpus exists, and an absolute bar invites tuning the corpus or the labels towards it.
- (c) No pre-registered gate; judge at release time. Rejected: this is how JANUS's non-transferring fixes went unnoticed.

## Decision

A release is `1.0.0` only if **every** condition below holds. Otherwise it is `0.x`.

- Holdout recall: $R_{\text{hold}} \ge \min\big(2R_{\text{base}},\; R_{\text{base}} + \tfrac12(1 - R_{\text{base}})\big)$. That means double the sealed baseline, or close at least half of the remaining gap to perfect recall, whichever is smaller, because "2×" is impossible once the baseline is above 0.5.
- Holdout precision $P_{\text{hold}} \ge 0.80$.
- No dev stratum loses more than 0.02 F1 relative to its value at the sealed-baseline commit.
- 0 findings on the clean corpus.
- **Transfer floor:** every holdout language stratum with at least 10 positive labels has recall ≥ $0.5 \cdot R_{\text{hold}}$.
- Mutation score 100% of named mutations, 0 open code-scanning alerts, all §9 tests green.
- If any condition fails, the release is `0.x`.

### Amendment A1: per-repository average (operator decision, 2026-12-10)

Added **before any holdout scoring**: no holdout ledger line exists, and no detector, scanner or scorer has run on `bench/oss_holdout/` or `bench/clean/`. It was prompted by the committed label distribution, not by any result: one repository (`cladius/agentic-ai`) holds more than a third of the holdout's positive labels, so a micro average can pass or fail on that repository alone. **The amendment only adds conditions, so it can only make the gate stricter.**

- Every holdout report shows two averages side by side: the **micro** totals (pooled over all labels, as before) and the **per-repository average**.
- **Per-repository average:** precision, recall and F1 are computed for each holdout repository from its own TP, FP and FN, then averaged with each repository weighted equally (arithmetic mean of exact fractions).
  - Recall and F1 are averaged over repositories with at least one positive label; repositories with zero positives are left out, because their recall is undefined.
  - Precision is averaged over repositories with at least one scored finding (TP or FP); a repository with no findings has undefined precision and is left out. A repository with zero positives but some findings has precision 0 and is included.
  - The report gives the number of repositories in each average. Per-repository values themselves are never reported (totals only, ADR-0007 O9).
- **The holdout recall and precision conditions above must each be met by both averages:**
  - $R^{\text{micro}}_{\text{hold}} \ge \min\big(2R^{\text{micro}}_{\text{base}},\; R^{\text{micro}}_{\text{base}} + \tfrac12(1 - R^{\text{micro}}_{\text{base}})\big)$ **and** $R^{\text{repo}}_{\text{hold}} \ge \min\big(2R^{\text{repo}}_{\text{base}},\; R^{\text{repo}}_{\text{base}} + \tfrac12(1 - R^{\text{repo}}_{\text{base}})\big)$, each against its own sealed baseline.
  - $P^{\text{micro}}_{\text{hold}} \ge 0.80$ **and** $P^{\text{repo}}_{\text{hold}} \ge 0.80$. A precision that is undefined (no findings at all) fails.
- The sealed baseline records both $R^{\text{micro}}_{\text{base}}$ and $R^{\text{repo}}_{\text{base}}$ in its single ledger line. The other conditions (dev regression, clean corpus, transfer floor, quality) are unchanged; the transfer floor stays on micro recall per language stratum.

### Amendment A2: a fresh final evaluation set (operator decision, 2026-12-13)

Added after the OSS holdout was scored twice (ledger lines `phase-4` and `phase-5`). For that reason the OSS holdout is now treated as a validation set (ADR-0012 O13, ADR-0026 O3). **The amendment only adds conditions, so it can only make the gate stricter.** No existing condition is changed.

**How the fresh set is drawn.** Everything in this list is fixed by this amendment, before any candidate is seen.
- **Topics.** A repository is a candidate if GitHub lists at least one of these topics on it: `ai-agent`, `ai-agents`, `agentic-ai`, `llm-agent`, `llm-agents`, `autonomous-agents`, `multi-agent-systems`. Topics that name a framework (for example `langchain`) are left out, because they would favour the frameworks the detectors already know. `mcp-server` is left out because MCP server implementations are tool providers, labelled negative under ADR-0002, and would use up the cap without adding positives (operator, 2026-12-13).
- **Candidate list.** It is captured once, after the commit that adopts this amendment, using GitHub repository search (`topic:<t>`, one query per topic). A query that reaches the API's result cap is split by creation date until no part does. The union of all queries is committed as `bench/fresh/candidates.json` before any repository is labelled.
- **Exclusions:**
  - forks;
  - archived repositories;
  - every repository already in any ORTHRUS set (dev, dev-2, synthetic holdout, OSS holdout, clean, author-dev, author holdout, runtime);
  - every repository owned by the operator (`hamidmatiny`).
- **Eligibility from ADR-0012.** The OSS holdout's eligibility rules also apply, unchanged:
  - a permissive licence (§0.11);
  - at least 10 stars;
  - a push within the last 12 months, counted from the capture date;
  - at most 2,000 files;
  - not a tutorial, course, book or sample collection (ADR-0012 O3 and O4);
  - not owned by a framework vendor.
  A candidate that fails these rules is skipped, and the reason is recorded in the manifest. A skipped candidate does not count towards the cap.
- **Order.** Candidates are sorted by the lowercase hex SHA-256 of the salt, a newline (`\n`) and `owner/name` in lowercase, in ascending order. The salt is `orthrus-adr-0003-a2-fresh-set`. It is fixed here, and the candidate list is captured after this text is committed, so the salt cannot be chosen to suit the list.
- **Stop rule.**
  - Repositories are taken in that order, and each eligible one is labelled in turn. None may be passed over once reached.
  - The draw stops at the first point where the labelled set holds at least 60 positive labels **and** at least 20 repositories that each have at least one positive label.
  - **Hard cap:** 80 labelled repositories.
- **Labelling.** The fresh set is labelled by the same independent labeller process as the author sets (ADR-0026 O1(a)):
  - one label file per repository from a labeller of a different AI family;
  - validated and never edited by Claude;
  - committed with the labeller's full report as `labeller_report.md`, in `bench(labels):` commits;
  - **all before any ORTHRUS detector, scanner or scorer runs on any fresh-set repository.**
- **Scoring.** It is scored exactly once, at Phase 13 (`ORTHRUS_FRESH_UNSEAL=phase-13`), in its own ledger. Results are totals only. Micro and per-repository averages are as defined in A1.

**Conditions.** A release is `1.0.0` only if, in addition to every existing condition:

| | Condition | Threshold | Reason |
|---|---|---|---|
| F1 | Size of the fresh set | the stop rule above is met within the cap of 80 labelled repositories; F1 fails only if the cap is reached first | the floors below need enough positive labels and repositories to mean anything; the fixed order and stop rule keep the size out of anyone's hands |
| F2 | Micro recall | ≥ 0.6380 | the bar the OSS holdout must clear (the ADR-0003 formula at the sealed baseline), so unseen code gets no easier bar than the validation set |
| F3 | Per-repository recall | ≥ 0.6912 | the A1 per-repository bar, for the same reason |
| F4 | Micro and per-repository precision | each ≥ 0.80; undefined precision fails | the same floor as ADR-0003 and A1 |
| F5 | Transfer gap | fresh micro recall ≥ OSS-holdout micro recall at Phase 13 − 0.10 | in Phase 5, recall on dev-2 rose by 0.4760 while recall on the OSS holdout rose by 0.1166 (ADR-0014, Results): gains on a set that guided the work overstate gains on unseen code. The OSS holdout has since guided planning (ADR-0026 O3), so a fresh recall well below it is the same overstatement |
| F6 | Transfer floor | every language stratum with at least 10 positives has recall ≥ 0.5 × fresh micro recall | the existing ADR-0003 floor, applied to the fresh set |
| F7 | Repositories with no positive label | no finding in any of them. A **finding** is any agent ORTHRUS reports, of any kind (the five kinds of ADR-0002), whatever its confidence | the clean-corpus condition, on unseen code. One false alarm on such a repository fails the release (operator, 2026-12-13) |

- **Where the numbers come from.** F2 and F3 are the ADR-0003 thresholds computed from the `phase-4` line of `bench/results/holdout_ledger.jsonl`. They are the values shown in the Phase 5 gate preview. F5's figures are the Phase 5 changes recorded in ADR-0014, Results: dev-2 from 0.2569 to 0.7329, OSS holdout micro recall from 0.3190 to 0.4356. F1's 60, 20 and 80, F5's margin of 0.10, and the topic list and salt are operator-approved choices. F4's 0.80 and F6's 0.5 repeat ADR-0003.
- **Known weakness.** ADR-0003 option (b) rejected absolute thresholds, because the right level cannot be known before the corpus exists. F2 and F3 reduce that risk by reusing bars set before any result, rather than choosing new ones.
- **The gate script** (Phase 13) prints F1 to F7 next to the existing conditions, each with pass or fail.

### Amendment A3: per-surface floors on the fresh set, and draw #2 (operator decision, 2026-12-30)

Added after fresh draw #1 was withdrawn unscored (ADR-0039), and before draw #2 is captured. **It only adds conditions.** No A2 condition is changed. Drafted in ADR-0041 O2 and its appendix, reviewed by the operator, and adopted without the draft's F13 (A2's F4 already covers precision).

**Why.** The ADR-0003 recall formula measures progress, not adequacy: it gave 0.6380 from a baseline of 0.3190. A3 adds absolute floors per surface on the fresh set.

**Draw #2.** A2's procedure, conditions and stop rule apply to draw #2 (ADR-0041 O1(a)). The salt is `orthrus-adr-0041-fresh-draw-2`. The candidate list is captured once, after the commit that adopts A3 and after the recall round of ADR-0040. A2's salt and capture record draw #1, which is dev set dev3 and is never scored as the fresh set. Labels stay "validated and never edited by Claude": the architect's review produces questions only, which the labeller answers (ADR-0041 O3(a)).

**Surfaces.** Each positive fresh-set label has exactly one surface, assigned mechanically by the gate script from its `kind`, its anchor and its `framework` attribute:

| Surface | Labels |
|---|---|
| S1 MCP config at a documented location | `mcp_server_config` in a file at a location listed in ADR-0001 Appendix A.1 |
| S1b MCP config by reference | any other `mcp_server_config` |
| S2 known CI agent action | `ci_agent` whose anchor is a `uses:` line naming an action in `policy/surfaces/ci.yaml` |
| S2b other CI agent step | any other `ci_agent` |
| S3 documented framework constructor | `framework_agent` whose `framework` is a framework value other than `custom`, `openai-sdk`, `anthropic-sdk` and the agent-CLI values |
| S4 agent-CLI launch | `framework_agent` whose `framework` names an agent CLI |
| S5 hand-written tool loop | `framework_agent` whose `framework` is `custom`, `openai-sdk` or `anthropic-sdk` |
| S6 other | `k8s_workload`, `managed_cloud_agent` |

**Conditions.** A release is `1.0.0` only if, in addition to every existing condition:

| | Condition | Threshold | Minimum positives to judge |
|---|---|---|---|
| F8 | S1 recall | ≥ 0.95 | 20 |
| F9 | S2 recall | ≥ 0.95 | 20 |
| F10 | S3 recall | ≥ 0.95 | 20 |
| F11 | S4 recall | ≥ 0.90 | 10 |
| F12 | S5 recall, printed in its own section of the gate report | ≥ 0.70 | 10 |

- **Judged or reported only.** The gate report lists every surface either as judged, with pass or fail, or as "reported only (n < minimum)". A surface that was not judged never counts as passed. S1b, S2b and S6 are always reported only.
- **Why these minimums:** each is the smallest count at which the floor tolerates at least one miss: 1 / (1 − 0.95) = 20 and 1 / (1 − 0.90) = 10. For S5 the formula gives 4, raised to 10 so that one repository cannot decide it.
- **Labelling.**
  - The prompt tells the labeller to use an agent-CLI `framework` value for every agent-CLI launch, and `custom` only for hand-written loops.
  - The labels schema gains values for agent CLIs it does not list yet, before draw #2 is labelled.
- **Fix ids.** These condition ids are not the ledger's fix ids (F10 to F16 in ADR-0040).

### Terms (interpretation only; the conditions above are unchanged)

- "Holdout" is the real-OSS holdout (`bench/oss_holdout/`), scored micro-averaged over positive labels per ADR-0002 D5 and, since Amendment A1, also as a per-repository average.
- $R_{\text{base}}$ is the holdout recall from the sealed baseline (`ORTHRUS_HOLDOUT_UNSEAL=phase-4`), recorded once in the ledger and never re-scored.
- $R_{\text{hold}}$ and $P_{\text{hold}}$ come from the final scoring (`ORTHRUS_HOLDOUT_UNSEAL=phase-13`).
- "Clean corpus" is `bench/clean/`.
- "§9 tests" are the security tests S1–S10 of the build spec.
- The gate is evaluated by a script (Phase 13 A2) that prints each condition with pass/fail and the version it implies.

## Consequences

- The gate can fail. If it does, ORTHRUS ships as `0.x` and the README says which condition failed.
- Because the recall bar is relative, a low baseline makes the bar easier to reach in absolute terms; the precision floor, transfer floor and clean-corpus condition stop that from rewarding a weak detector set.
- This ADR's Decision section must not be edited after any result exists. Only the Baseline appendix below may be filled in. Amendment A1 was made before any holdout result existed and only adds conditions. Amendment A2 was made after the OSS holdout had been scored twice, but before anything was drawn for the fresh set it governs, and it only adds conditions. Amendment A3 was made after fresh draw #1 was withdrawn unscored and before draw #2 is captured, and it only adds conditions.
- With A1, a detector set that does well on one dominant repository and poorly on the rest fails the gate, even if its micro totals pass.

## Sources

- Build spec `docs/BUILD_PROMPT.md`, §0.11, §8.4 and §10 Phase 0 A4 (gate text approved by the operator).
- JANUS outcome figures as stated by the operator in the build spec §0.11.
- Amendment A1: operator instruction at the Phase 4 label-commit stop, 2026-12-10, after reviewing the per-repository label counts (`bench/oss_holdout/*/labels.yaml`, uncommitted at the time).
- Amendment A2: ADR-0026 (O3, O4 and its appendix), drafted 2026-12-13 and approved by the operator after review the same day, before any candidate for the fresh set was captured. ADR-0014, Results, for the Phase 5 figures in F5.
- Amendment A3: ADR-0041 (O2 and its appendix), drafted 2026-12-30 and adopted by the operator the same day without its F13. ADR-0040 for the per-surface recall on the dev sets.

## Status

Accepted (gate text approved by the operator before Phase 0; recorded 2026-12-06). Amended by A1 on 2026-12-10, before any holdout scoring. Amended by A2 on 2026-12-13, before the fresh set was drawn; A2 only adds conditions. Amended by A3 on 2026-12-30, before draw #2 is captured; A3 only adds conditions.

## Appendix: Baseline

Filled in at Phase 4 A5 (2026-12-10). The gate text above is unchanged.

- **Sealed baseline:** `ORTHRUS_HOLDOUT_UNSEAL=phase-4 make bench-holdout`, run once at commit `e4baa02246ed4b7c32ba7f28048a0e48567390f1` with a clean working tree. The detector code and policy were unchanged since the Phase 3 commit `f03a972` (`git diff --stat f03a972 e4baa02 -- src/orthrus/discover policy/` is empty).
- **Ledger line:** the line with `"phase":"phase-4"` in `bench/results/holdout_ledger.jsonl` (its first line). $R^{\text{micro}}_{\text{base}}$ is `sets[corpus=oss_holdout].micro.recall` and $R^{\text{repo}}_{\text{base}}$ is `sets[corpus=oss_holdout].per_repo_average.recall` in that line. The values are not retyped here (§0.4).
- **Failed attempt before the baseline (recorded by hand):** the first run, at commit `c943f4d`, stopped with `LimitExceeded` in the scorer's anchor lookup, before any set was scored. The scorer read labelled files with the scan's 1 MiB file limit instead of the anchor cap (ADR-0012 O8), and two labelled files exceed 1 MiB. Nothing was scored, written or shown: the runner reports only the error type and appends nothing on failure. The scorer was fixed in `e4baa02` (`fix(bench): scorer reads anchors with the anchor cap (ADR-0012 O8)`), which changed no detector code. The operator agreed (2026-12-10) that the rerun at `e4baa02` is the one sealed baseline.


## Appendix: Phase 5 gate preview

**Preview; the release decision is made at Phase 13.** Recorded 2026-12-12 from the `"phase":"phase-5"` line of `bench/results/holdout_ledger.jsonl` (scored once at commit `404c7245ed4dff75a8d429a6cc472cbd2aea8762`, detector static-v2). The gate text above is unchanged. The table is as shown to the operator at the Phase 5 holdout stop.

| ADR-0003 condition | Threshold from the baseline | Phase 5 | Result |
|---|---|---|---|
| Micro recall ≥ min(2R, R + (1−R)/2), with R = 0.3190 (52/163) | 0.6380 | 0.4356 | **FAIL** |
| A1: per-repo recall, same formula, R = 0.3824 | 0.6912 | 0.5028 | **FAIL** |
| Micro precision ≥ 0.80 | 0.80 | 0.8659 | pass |
| A1: per-repo precision ≥ 0.80 | 0.80 | 0.8258 | pass |
| No dev stratum loses more than 0.02 F1 vs the sealed-baseline commit | each stratum's baseline F1 | no stratum lost F1 (smallest change 0.0000) | pass |
| 0 findings on the clean corpus | 0 | 0 | pass |
| Transfer floor: languages with ≥10 positives have recall ≥ 0.5 × micro recall | 0.2178 | config_only 0.7917, go 0.2500, java 0.5000, python 0.3467, ts_js 0.3889 | pass (go by a small margin) |
| Mutation score 100% | 100% | 103/103 | pass |
| §9 tests green | all pass | 952 passed | pass |
| 0 open code-scanning alerts | 0 | not checked: my `gh` token lacks the scope this API needs | unknown |

- The dev baseline for the regression row was checked by scoring dev at the sealed-baseline commit `e4baa02` in a separate worktree. The result was identical to `bench/results/dev_v1.json`.
- Dev-2 did not exist at the baseline. It has no stratum loss against its own starting point (`bench/results/dev2_v1.json`).
