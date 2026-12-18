# ADR-0014: Phase 5 fix protocol: the dev-2 starting point and per-fix deltas

## Context

Phase 5 makes general accuracy fixes to the static detectors (BUILD_PROMPT §10 Phase 5, A1 to A4). §0.11 and §8.4 require every fix commit to append one line to `bench/results/dev_deltas.jsonl` with the fix id and per-stratum ΔP, ΔR and ΔF1. A fix that costs a stratum more than 0.02 F1 is reverted or reworked. ADR-0013 O8 adds dev-2 as a second dev set: the rule applies to each set alone and to both sets pooled per stratum.

Three things are not yet fixed:
- the scores every delta starts from;
- what a "stratum" is in each set, and how the two sets pool;
- how a reader can check that the ledger's numbers are real.

The operator's instruction for Phase 5 Step 2 (2026-12-11) asks for dev-2 to be scored once with the current detectors and committed as `bench/results/dev2_v1.json`, the starting point for every per-fix delta. Only dev and dev-2 are scored. The holdout is never scored for a fix.

## Options considered

### O1. Starting points
- **(a) `bench/results/dev_v1.json`, the untuned Phase 3 dev score (ADR-0010), and a new `bench/results/dev2_v1.json`, dev-2 scored with the same detectors (`static-v1`) before any Phase 5 fix.**
  - A fresh run reproduces `dev_v1.json` byte for byte at the start of Phase 5, so no detector change happened between Phase 3 and now.
  - Both files are frozen from this commit on: a test pins their SHA-256 and checks that they name `static-v1`.
  - **Chosen.**
- (b) Re-score dev at the start of Phase 5 into a new file. Rejected: the result would equal `dev_v1.json`, and a second file with the same numbers invites confusion over which one deltas start from.

### O2. dev-2 scoring
- **(a) `python -m bench.scorer.run_dev --set dev2`.**
  - Scans each fetched dev-2 repository (ADR-0013) as its own root, with `continue_on_limit` (ADR-0011).
  - Scores it with the unchanged scorer and keeps the full per-repository report, which a dev set allows (ADR-0013 O8).
  - Sums the totals per manifest stratum into `by_stratum`, with **no** merging of small strata: the ADR-0007 O9 merge exists to protect holdout totals and does not apply to a dev set.
  - Refuses any set other than `dev` and `dev2`, a manifest repository without labels, and a repository that is not fetched and verified.
  - **Chosen.**
- (b) Reuse the holdout runner with a dev-2 flag. Rejected: that runner exists to print totals only and to refuse most things. Mixing a dev path into it weakens the guard it is built around.

### O3. Strata and pooling
- (a) Pool by language of the labelled file. Rejected: dev-2 strata are repository strata (ADR-0013 O4). A Python repository can hold CI labels, and the per-repository strata are what the holdout ledger reports.
- **(b) Three groups.**
  - **dev:** each `bench/dev/<stratum>` corpus, plus an `all` row.
  - **dev2:** each manifest stratum, plus an `all` row.
  - **pooled:** dev and dev-2 summed per language family, plus an `all` row:

    | Pooled stratum | dev | dev-2 |
    |---|---|---|
    | `python` | `python` | `python` |
    | `ts_js` | `ts_js` | `ts_js` |
    | `go` | `go` | `go` |
    | `jvm_dotnet` | `java`, `csharp` | `jvm_dotnet` |
    | `config_only` | `ci`, `mcp_config`, `k8s`, `iac` | `config_only` |

  A stratum with no row in this table is an error, not a silent omission. **Chosen.**

### O4. Ledger line and consistency
- **(a) One canonical JSON line per fix**, written by `python -m bench.scorer.deltas --fix Fnn --title "…" --append`.
  - **Content:** for every stratum of every group, the counts before and after (positives, TP, FP, FN), P, R and F1 after, and the signed ΔP, ΔR and ΔF1.
  - **Undefined metrics:** a metric undefined on either side (precision with no findings) has no delta.
  - **"Before":** the previous line's "after", or the O1 starting points for the first line.
  - **Refusal:** the command refuses, and appends nothing, when any stratum in any group loses more than 0.02 F1 (exactly 0.02 is allowed: "more than"). It also refuses a fix id already in the ledger.
  - **The check a reader can run:** a test walks the committed ledger. Each line's "before" must equal the previous "after", no line may break the 0.02 rule, and the last "after" must equal a fresh dev and dev-2 run of the current code. A hand-edited line, or a fix committed without its line, fails that test.
  - **Chosen.**
- (b) Store only the deltas. Rejected: a delta cannot be checked without the counts it came from.

### O5. Reporting
- **(a) Each fix reports its table in the STOP block.** The line carries `helps_only_dev2`: true when `bench/dev` is unchanged and dev-2 F1 rose. The operator asked to be told plainly when a fix only helps dev-2. **Chosen.**
- (b) Leave that judgement to prose. Rejected: a computed flag cannot be forgotten.

### O6. Detector name
- **(a) `static-v1` until the first Phase 5 fix lands, then `static-v2` for the rest of the phase.** The Phase 5 holdout line (`phase-5`) records `static-v2`. **Chosen.**
- (b) A new name per fix. Rejected: the fix id in the ledger already identifies each step.

### O7. Per-repository view and label corrections (operator, 2026-12-11, after the first stop)
- **Per-repository average.** Each line also carries the dev-2 per-repository average, in the ADR-0003 A1 style: P, R and F1 per repository, then the plain mean. Recall and F1 are averaged over repositories with a positive label, and precision over repositories with a finding. The line keeps every dev-2 repository's counts (`dev2_repos`) so the average can be recomputed. A dev set may name its repositories (ADR-0013 O8). Micro totals weight a repository by its number of labels, so a fix that helps one large repository can move micro F1 a lot and the per-repository mean a little. Showing both makes that visible.
  - **Backfill.** F01 and F02 were backfilled with values from real runs. For F01: dev-2 scored at commit `5512d72` in a separate worktree. For F02: the code at `d09f1ff`, on the labels of that commit. Both runs reproduce the totals already in their lines.
  - **Repository names.** dev-2 reports now name their repository. The frozen `dev2_v1.json` predates this, so its reports are matched to repositories in manifest order (sorted by repository), the order the scorer used.
- **Label corrections.** A `bench(labels)` commit that changes dev or dev-2 labels changes the scores without any detector change. It is followed by a **relabel line** with id `R01`, `R02`, … and `relabel: true`, so that the chain from the starting points to the current state stays unbroken.
  - The 0.02 rule does not apply to a relabel line, because no fix is being judged.
  - The next fix's deltas start from the relabelled state.
  - The ledger test checks a relabel line's chain exactly as it checks a fix line.

  **Chosen**, over (b) editing earlier lines to the new labels, which would rewrite a measured history.

## Decision

Adopt O1(a), O2(a), O3(b), O4(a), O5(a), O6(a) and O7.

The 0.02 rule is enforced by the tool that writes the ledger, and re-checked by a test over the committed ledger. No holdout corpus is read by any part of this protocol.

## Consequences

- Every per-fix number in a STOP block comes from a command whose output is committed, and a test can recompute it.
- The consistency test scans dev and dev-2 (about 20 s), so it needs `make fetch-corpora`, as the label-integrity checks already do.
- Small dev-2 strata (go has 5 positive labels) move in large steps: one label changes their F1 by more than 0.02. A fix that trades one go label for another can therefore be refused on noise. That is accepted. The rule is the operator's, and a refused fix is reworked, not forced.
- `dev_v1.json` no longer has to match a fresh run once the first fix lands. Its role moves from "the current dev score" to "the frozen starting point".

## Results (Phase 5, recorded 2026-12-12)

The phase-5 holdout scoring (ledger line `"phase":"phase-5"`, commit `404c724`) against the sealed baseline (`"phase":"phase-4"`, commit `e4baa02`). Totals only. Recall counts are TP / positive labels in the OSS holdout's `by_framework` breakdown.

**Fixes built on a documented API transferred:**

| Framework | Phase 4 | Phase 5 |
|---|---|---|
| agent-framework | 5/15 | 11/15 |
| langchain4j | 5/13 | 11/13 |
| langchain | 0/11 | 4/11 |

**Fixes built on structural patterns mostly did not:**

| Group | Phase 4 | Phase 5 |
|---|---|---|
| Custom tool loops (`custom`) | 0/19 | 0/19 |
| Agent-CLI launches (`claude-code`) | 0/12 | 2/12 |
| Go (`by_language`) | 3/12 | 3/12 |
| TS/JS (`by_language`) | 7/18 | 7/18 |

**Dev-set gains overstate the holdout gains.** Dev-2 recall rose from 0.2569 to 0.7329 over the phase, while OSS holdout micro recall rose from 0.3190 to 0.4356 (per-repository average 0.3824 to 0.5028). The ADR-0003 recall conditions were not met in the preview (ADR-0003, Appendix: Phase 5 gate preview).

**Reading.** The fixes that transferred taught the detector a framework's documented constructor or builder, which looks the same in every repository. The fixes that did not transfer generalised from the shapes that dev-2's repositories happen to use: how a hand-written tool loop is spelled, how a CLI is launched, how Go and TS/JS code wires tools. This is the JANUS failure (§0.11) in a milder form. A further accuracy round would need a fresh dev set and would target structural-detector generality (see `docs/todo.md`).

### Appendix: Phase 10 regression re-score (recorded 2026-12-18)

P10-A5 re-scores the static holdouts once, as a regression check: `phase-10` in `bench/results/holdout_ledger.jsonl`, at commit `cf3c6a0`, detector `static-v2`, totals only. The static detector is the one in use since the Phase 5 line, with the later changes up to that commit (F09, ADR-0027). No fix was made in response to this score, and none will be in Phase 10.

| Set | Phase 5 (`404c724`) | Phase 10 (`cf3c6a0`) |
|---|---|---|
| OSS holdout micro: TP / FP / FN | 71 / 11 / 92 | 72 / 11 / 91 |
| OSS holdout micro P / R | 0.8659 / 0.4356 | 0.8675 / 0.4417 |
| OSS holdout per-repository average P / R | 0.8258 / 0.5028 | 0.8258 / 0.5083 |
| Clean corpora findings | 0 | 0 |
| Synthetic holdout: TP / FP / FN | 100 / 0 / 10 | 100 / 0 / 10 |

No regression: no set lost a true positive or gained a false positive. The OSS holdout gained one true positive. The OSS holdout remains a validation set, not a final test (ADR-0026 O4). It has now been scored three times.

## Sources

- BUILD_PROMPT §0.11, §8.4, §10 Phase 5; ADR-0007 O9; ADR-0010 A5; ADR-0011; ADR-0013 O4 and O8.
- Operator instruction for Phase 5 Step 2 (2026-12-11).

## Status

Accepted, 2026-12-11 (operator instruction for Phase 5 Step 2).
