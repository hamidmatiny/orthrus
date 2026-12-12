# ADR-0013: dev-2, a real-code dev set drawn from the holdout candidate pool

## Context

The sealed Phase 4 baseline (ADR-0003 Baseline appendix, ledger line `phase-4`) put OSS-holdout recall well below synthetic-holdout recall. The ledger's per-stratum totals put four language strata below config_only: python lowest, then jvm_dotnet, go and ts_js. The only dev set so far, `bench/dev/`, is hand-written (ADR-0007). Fixes tuned on hand-written code are the failure the operator saw in JANUS (BUILD_PROMPT §0.11): dev F1 rose and the holdout did not move.

Phase 5 makes accuracy fixes. They need a dev set of **real** code that resembles the holdout, may be read and scored freely, and shares nothing with the holdout. The operator asked for one (2026-12-11): about 20 repositories drawn from the existing candidate pools with a new committed seed, with the same strata and quota logic, excluding every holdout and clean repository and their reserves, and weighted towards the weak strata (Python, JVM/.NET, Go, TS/JS). It is labelled under ADR-0002 exactly as the holdout was.

Phase 5 is planned from the ledger totals only. No per-file holdout result is used here or anywhere (§0.11).

## Options considered

### O1. Source of candidates
- **(a) The committed OSS-holdout candidate pool, `bench/oss_holdout/candidates.json`, read-only.** Its queries (ADR-0012 O2) search framework imports, config file names and framework-agnostic raw-SDK tool use. A dev set drawn from it has the holdout's distribution, so a fix that works on dev-2 is tested on the kind of code it will meet. The file is not modified. Its SHA-256 is recorded in the dev-2 manifest, and the draw refuses to run if it changes. **Chosen.**
- (b) Run new queries. Rejected: new queries change the distribution, and choosing them after seeing the baseline invites queries that favour what the tool already does.
- (c) The clean-corpus candidate pool. Rejected as a source: it comes from language-only repository search, and its repositories were picked to have no agents, so it would add little to the agent strata. It is still excluded (O3).

### O2. Seed
- **(a) The full SHA of the commit that was `HEAD` when dev-2 selection started:** `d4c30462f3644d76f2b8de643307db2c37649495`, `chore(release): changelog, version 0.4.0 and the whole-suite cross-check`. It was pushed before this ADR or any dev-2 code existed. It is written to `bench/dev2/seed.txt`, and the draw refuses unless that commit is an ancestor of `HEAD` (as in ADR-0012 O1). **Chosen.**
- (b) Reuse the holdout seed. Rejected: with the same seed and the same pool, the shuffle would start in the same order as the holdout draw, so the excluded holdout repositories would decide which neighbours are drawn.

### O3. Disjointness from every holdout set
- (a) Exclude only the repositories in the OSS-holdout and clean manifests. Rejected: it leaves out the clean reserves and the swapped-out clean repository, which the operator named.
- **(b) Exclude:**
  - every repository named in `bench/oss_holdout/manifest.yaml` and `bench/clean/manifest.yaml`, including the clean `reserves` and the `removed` side of every clean `swaps` entry;
  - **every repository whose owner owns one of those.** Code by the same person or organisation often shares helpers and style, and a fix tuned on one would favour the other.

  A test reads the three manifests and fails if any dev-2 repository or owner appears in the holdout or clean set. **Chosen.**
- Future holdout draws exclude the dev-2 repositories through `DEV_REPOS` (ADR-0002 D6.3). The Phase 4 draw is left as it was. Changing its exclusions would change its pool and so every shuffle, and it could no longer be reproduced offline (ADR-0012 O10).

### O4. Quotas and stratum order
- (a) The holdout's 8 per stratum. Rejected: 40 repositories cannot be labelled exhaustively by reading in one phase step, and that would leave label FNs (ADR-0012 O4).
- **(b) 20 repositories, weighted to the weak strata, drawn in this order:**

  | Stratum | Quota |
  |---|---|
  | `python` | 5 |
  | `jvm_dotnet` | 5 |
  | `go` | 4 |
  | `ts_js` | 4 |
  | `config_only` | 2 |

  `config_only` keeps two repositories, so the config and CI precision fix has real code to be tested on. Within each stratum the walk is the one in ADR-0012 O5:
  - sort the eligible candidates by name, then shuffle them with `random.Random(seed)`;
  - skip a repository already drawn for an earlier stratum, or one whose owner is already drawn in this stratum.

  There are no reserves. A drawn repository that turns out to hold no agent stays in with its negatives. **Chosen.**

### O5. Eligibility checks
- **(a) The same cheap and expensive passes as the holdout:** ADR-0002 D6.1 to D6.3, the ADR-0012 O10 amendment and the O4 cap of 2,000 files. The expensive checks and the pin are fetched again for dev-2 at its selection date, `2026-12-11`, so each repository is pinned at its current head. They are cached in `bench/dev2/checks.json`, so the draw can be repeated offline from the committed files. **Chosen.**
- (b) Reuse the holdout walk's cached checks. Rejected: they cover only the repositories that walk reached, and they pin heads from the day before.

### O6. Labelling
- **(a) ADR-0002 D1 to D7 unchanged, by reading the code.**
  - **Before the labels are committed:** no ORTHRUS detector, scanner or scorer runs on a dev-2 repository. The tools allowed are the GitHub API, `fetch_corpus.py` and reading the code. The history test enforces this for any result file that names `dev2`.
  - **The commit:** the labels go in their own `bench(labels):` commit, which touches `bench/dev2/` only.
  - **Uncertain labels:** the 10% cap applies to dev-2 as a whole set (ADR-0012 O8).
  - **Layout:** as the holdout, `bench/dev2/<owner>__<repo>/labels.yaml`, with `corpus: dev2` and `repo: <owner>/<repo>`.

  **Chosen.**

### O7. Review sample
- (a) No review, because dev labels may be fixed at any time. Rejected: a wrong dev label steers fixes the wrong way.
- **(b) A 10-label sample, reviewed by the operator before any fix uses dev-2.**
  - **Command:** `scripts/sample_labels.py --set dev2 --seed <SHA of the dev-2 bench(labels) commit>`. A seed fixed by the label commit cannot be chosen after seeing a sample (ADR-0002 D8.1).
  - **Composition:** 2 labels per stratum, at least 1 of them positive.
  - **Across the sample:**
    - at least 2 negatives;
    - an uncertain label if dev-2 has any;
    - at least 1 label made by the agent-CLI rule if dev-2 has any;
    - at most 1 label per repository.
  - **Draw:** the same hash ordering as D8.2. Attempt *n* orders each stratum by SHA-256 of `"<seed>:<n>:<repo>:<id>"`, and the first attempt that meets every constraint is the sample.
  - **Output:** the D8.2 format.
  - **Remedy:** if 2 or more of the 10 are wrong, the rule that produced the error is revised and the whole of dev-2 is relabelled, as D8.4 does for the holdout. A single wrong label is corrected in a `bench(labels)` commit, together with every dev-2 label made by the same reading. **Chosen.**

### O8. Role of dev-2
- **(a) dev-2 is a dev set.**
  - **What is allowed:** it may guide fixes, and its per-file and per-label results may be printed, logged and committed.
  - **Every fix commit** reports per-stratum deltas on both `bench/dev` and dev-2 in `bench/results/dev_deltas.jsonl`. A fix that improves one stratum and costs another more than 0.02 F1 is reverted or reworked (§0.11).
  - **Isolation:** dev-2 is never merged into a holdout set, and its results never enter the holdout ledger. **Chosen.**
- (b) Keep dev-2 as a second holdout. Rejected: the operator needs real code to develop against, and a holdout may not guide fixes.

## Decision

Adopt O1(a), O2(a), O3(b), O4(b), O5(a), O6(a), O7(b) and O8(a).

dev-2 **may guide fixes**. Its repositories and their owners are **disjoint from every holdout set**: the OSS holdout, the clean corpus, the clean reserves and the swapped-out clean repository. A test checks this.

## Review record

**dev-2 review (2026-12-11).**
- **Sample:** drawn with seed `322e177e27e2859cf3899694cd9862eef98ad6ac`, the dev-2 `bench(labels)` commit. Accepted attempt 3; output SHA-256 `c7934d85c67d17bd37fb7bd24e7b37e7b5e6a4fb2ba0ae9c4dfa8cd14cb949fb`.
- **Result:** 10 of 10 correct, so the review passes and no relabelling is needed.
- **Reviewer:** the operator, together with a separate Claude session that read the pinned source for every row. It was not a purely human review.
- **Follow-up:** two clarifications from the review went into ADR-0002 (2026-12-11): prompt-protocol tools under K1 condition B, and the job key line as the anchor of a per-job K3 label. Neither changes a dev-2 label.

**Label correction (2026-12-11, after the first Phase 5 stop).**
- **Labels added:** two `tryethernal/ethernal` launches, `tweet-pipeline/scan-competitors.sh` line 75 (L0025) and `tweet-pipeline/scan-newsletter.sh` line 182 (L0026). Both are `claude -p` with default tools and none turned off, so they are positive under the ADR-0002 K1 agent-CLI rule.
- **How they were found:** **through detector false positives**. They were the only false positives of F02 (ADR-0016) on dev-2. The files had no labels, so the original reading missed them.
- **How they were judged:** by ADR-0002 K1 alone, not by what the detector reported. The operator decided to add them.
- **Records:** the labels went in their own `bench(labels)` commit, touching `bench/dev2/` only. Relabel line `R01` in `bench/results/dev_deltas.jsonl` records the score change, with no fix judged (ADR-0014 O7).
- **What it means:** labels found this way raise measured precision and recall for whatever detector found them. On dev that is acceptable, because dev labels may be corrected. It is one more reason a dev-2 score is never reported as a holdout result.

**Holdout labels left unchanged (operator decision, 2026-12-11, after the second Phase 5 stop).**
- **The Phase 4 agent-CLI sweep of the OSS holdout was incomplete.**
  - File types: it read `.sh` files, code and YAML, but not `.bash` or `.zsh` files, Makefiles, or scripts without an extension.
  - Pattern: it matched a launch only when the non-interactive flag came straight after the program name (for example `claude -p`), and only for some CLIs.
- **Consequence:** the holdout may hold real agent-CLI launches that have no label. If the detector finds one, the phase-5 scoring counts it as a false positive, so holdout precision for agent-CLI findings may be understated.
- **Decision:** no completion sweep. The holdout labels stay as committed. A sweep written now would be designed by the same session that built the agent-CLI detector (ADR-0016), and it could carry the detector's view of what a launch looks like into the ground truth.
- **When:** decided before the phase-5 holdout scoring, with no holdout file opened and no holdout result seen. README Limitations states the same caveat.

## Consequences

- Fixes are developed on real code from the same pool as the holdout, while the holdout stays sealed until the end of Phase 5 (one scoring, `phase-5`).
- dev-2 shares the holdout's query distribution, so a dev-2 gain predicts a holdout gain better than a gain on hand-written dev does. It is still not a holdout result, and it is never reported as one.
- Disjoint owners remove a channel by which a fix could carry knowledge of a holdout repository's code into dev-2.
- 20 repositories with per-stratum quotas of 2 to 5 give small strata. Per-stratum dev-2 deltas are noisy, and the 0.02 rule is applied to the pooled totals of `bench/dev` and dev-2 per stratum, as well as to each set alone.
- Labelling by one labeller has the limits that ADR-0002 D8.5 records: sampling labels cannot reveal agents the labeller missed.

## Sources

- BUILD_PROMPT §0.11 (benchmark discipline), §8; ADR-0002 D1 to D8; ADR-0003 Baseline appendix; ADR-0007 O8 and O9; ADR-0012 O1 to O11.
- Operator instruction for Phase 5, step 1 (2026-12-11).
- GitHub REST API, search, trees and licences, https://docs.github.com/en/rest (accessed 2026-12-11).

## Status

Accepted, 2026-12-11 (operator instruction for Phase 5, step 1).
