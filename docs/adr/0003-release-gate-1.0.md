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

### Terms (interpretation only; the conditions above are unchanged)

- "Holdout" is the real-OSS holdout (`bench/oss_holdout/`), scored micro-averaged over positive labels per ADR-0002 D5.
- $R_{\text{base}}$ is the holdout recall from the sealed baseline (`ORTHRUS_HOLDOUT_UNSEAL=phase-4`), recorded once in the ledger and never re-scored.
- $R_{\text{hold}}$ and $P_{\text{hold}}$ come from the final scoring (`ORTHRUS_HOLDOUT_UNSEAL=phase-13`).
- "Clean corpus" is `bench/clean/`.
- "§9 tests" are the security tests S1–S10 of the build spec.
- The gate is evaluated by a script (Phase 13 A2) that prints each condition with pass/fail and the version it implies.

## Consequences

- The gate can fail. If it does, ORTHRUS ships as `0.x` and the README says which condition failed.
- Because the recall bar is relative, a low baseline makes the bar easier to reach in absolute terms; the precision floor, transfer floor and clean-corpus condition stop that from rewarding a weak detector set.
- This ADR's Decision section must not be edited after any result exists. Only the Baseline appendix below may be filled in.

## Sources

- Build spec `docs/BUILD_PROMPT.md`, §0.11, §8.4 and §10 Phase 0 A4 (gate text approved by the operator).
- JANUS outcome figures as stated by the operator in the build spec §0.11.

## Status

Accepted (gate text approved by the operator before Phase 0; recorded 2026-12-06).

## Appendix: Baseline

To be filled in at Phase 4 A5 with the sealed-baseline commit SHA and the ledger line reference. Empty until then.
