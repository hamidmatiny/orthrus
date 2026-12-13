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
- This ADR's Decision section must not be edited after any result exists. Only the Baseline appendix below may be filled in. Amendment A1 was made before any holdout result existed and only adds conditions.
- With A1, a detector set that does well on one dominant repository and poorly on the rest fails the gate, even if its micro totals pass.

## Sources

- Build spec `docs/BUILD_PROMPT.md`, §0.11, §8.4 and §10 Phase 0 A4 (gate text approved by the operator).
- JANUS outcome figures as stated by the operator in the build spec §0.11.
- Amendment A1: operator instruction at the Phase 4 label-commit stop, 2026-12-10, after reviewing the per-repository label counts (`bench/oss_holdout/*/labels.yaml`, uncommitted at the time).

## Status

Accepted (gate text approved by the operator before Phase 0; recorded 2026-12-06). Amended by A1 on 2026-12-10, before any holdout scoring.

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
