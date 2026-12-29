# To-do by phase

Agreed follow-ups that belong to a later phase. Each item names who decided it and when.

## Phase 5

- **Record failed holdout attempts in the ledger automatically** (operator, 2026-12-10). When `make bench-holdout` fails, the runner appends a "failed attempt" line to `bench/results/holdout_ledger.jsonl`: phase id, commit SHA and error type, with no totals. That records future failed attempts automatically instead of by hand, as was done for the Phase 4 attempt at `c943f4d` (ADR-0003 Baseline appendix). **Done in Phase 5 (F08, ADR-0022).**

## Phase 12

- **Set up GitHub code scanning** (operator, 2026-12-13). Add a CodeQL workflow (free for public repositories), with every action pinned by full commit SHA (§0.9, `tests/test_pins.py`), so the ADR-0003 condition "0 open code-scanning alerts" can be checked. Today the code-scanning API returns "no analysis found", and the Phase 5 gate preview listed that condition as unknown (ADR-0003, Appendix: Phase 5 gate preview). **Not done in Phase 12; carried to Phase 13, before the gate decision.** Drafted in Phase 13 as ADR-0038 and `.github/workflows/codeql.yml`; the operator chose `security-extended` on everything except `bench/` and `tests/` (2026-12-29).

- **`orthrus diff --fail-on`** (operator, 2026-12-13). An opt-in flag, for example `--fail-on added` and possibly `--fail-on changed-permissions`, that makes `orthrus diff` exit 1 when the diff contains that kind of change, so a CI job can block a new agent appearing. The default stays exit 0 (ADR-0024). **Not done in Phase 12; carried to Phase 13.**

## Phase 13

- **A fresh final evaluation set drawn by repository topic** (operator, 2026-12-13; ADR-0026 O4). The final evaluation uses a new set drawn by GitHub repository topic, not code search. It is pinned and labelled before any scan, scored exactly once at Phase 13, and reported as totals only. The OSS holdout is treated as a validation set from now on (ADR-0012 O13). The gate conditions and draw rules for the fresh set are ADR-0003 Amendment A2 (adopted 2026-12-13): capture the candidate list only after the commit that adopts A2.
- **Score the author holdout a second time** (operator, 2026-12-13; ADR-0026 O2). Its second and last scoring, id `phase-13` in `bench/results/author_holdout_ledger.jsonl`, totals only, reported next to the gate and outside it.

- **Score the blind set once** (operator, 2026-12-13; ADR-0026 O6). After all fixes, the operator hands over its manifest and labels. Check both committed fingerprints, validate the labels unchanged, score once into `bench/results/blind_ledger.jsonl` (id `phase-13`), totals only.

- **Label permission classes on the fresh set** (operator, 2026-12-14; ADR-0029 O8). The same independent labeller process that labels the fresh set's other attributes also labels each agent's permission classes, from the seven classes in `policy/risk/permission_taxonomy.yaml`, as ground truth. Commit them with the set's labels, before any scan. Report permission-class accuracy next to the release gate and outside it: no new gate condition.

## Later phase (not yet scheduled)

- **An incident window that ends at `--as-of`** (ADR-0035 O2, 2026-12-18). `incident report` covers `[as-of, as-of + window)`, so that "not seen before `--as-of`" keeps its meaning for new destinations. If operators prefer "the window before discovery", add it as a separate option with its own baseline cut, not by changing the default.

- **Run `make evidence-full` in GitHub Actions, split across parallel runners** (operator, 2026-12-18; ADR-0009). Standard GitHub-hosted runners are free for public repositories. The local run is now over four hours and grows with every phase, because each break runs the whole suite and both the break count and the suite grow. Recorded wall-clock times on the operator's Mac, `jobs=16`:
  - 16251.6 s at `e6cc357` (Phase 10, the run that failed);
  - 15569.9 s at `0c958ab` (Phase 10, the run that passed with 1150 breaks against 1517 tests).

  The plan: a manually triggered workflow that shards the break list across a matrix of runners, each writing its part of the kill table as an artifact, and one final job that merges the parts and applies the same N/N check. The local `make evidence-full` stays as the reference until a sharded run has matched it on the same commit.

  **CI timeout stopgap** (operator, 2026-12-19). The `checks` job in `.github/workflows/ci.yml` has `timeout-minutes: 40`, raised from 20 after the v0.11.0 release commit's run was cancelled at the limit on a slow runner. That is a stopgap until both `make evidence-full` and the CI checks (tests, coverage, mutation) are split across parallel runners; when they are, bring the limit back down.

- **DNS-based MCP discovery** (ADR-0034 O5, 2026-12-18). Roadmap only: the drafts are individual and expired or experimental. If a draft reaches working-group status, add it behind a flag, deny by default, with its own ADR.

- **Follow AI Catalog entries** (ADR-0034 O4, 2026-12-18). `probe wellknown --experimental` reports that a catalog is present but does not follow its entries to MCP Server Cards. Following them needs the catalog format verified and each entry's origin on the allowlist.

- **A harder runtime holdout** (operator, 2026-12-17; ADR-0032 O4, Coverage limits). The Phase 10 runtime holdout covers only simple cases: every positive is two contacts to two hosts seconds apart, no source mixes classes, Squid positives are all `CONNECT`, Zeek `dns.log` holds only positives and `http.log` only negatives, and MCP is a small share of positives. A new set, fixed and labelled by an independent labeller before the detector it tests, should add longer and interleaved sequences, mixed-class sources, plain-HTTP and Zeek HTTP positives, positives near the window edge and a larger MCP share. It is also the set that can validate any fix proposed from the Phase 10 score.

## Before Phase 13 (possible, not scheduled)

- **A possible second accuracy round** (operator, 2026-12-12). Only if the operator decides to run it, and not now. The Phase 5 fixes that relied on documented framework APIs transferred to the holdout, and the structural ones mostly did not (ADR-0014, Results). A further round:
  - needs a **fresh dev-3**: new real-code repositories, selected and labelled before any detector runs on them, disjoint from dev, dev-2 and the holdout;
  - targets **structural-detector generality**: one-round tool use (ADR-0002 K1 condition C, one tool round), raw tool loops in languages beyond those covered so far, and more agent-CLI launch forms;
  - never targets holdout-specific shapes. Fixes are designed from dev-3 and the existing dev sets only, under the same per-fix delta rules (ADR-0014).

## Roadmap, after 1.0

- **A human-gated rule-proposal loop** (operator, 2026-12-13). A dev-time tool, not part of the product:
  - it proposes policy YAML entries (detector signatures, endpoints, tool factories) from vendor documentation, each citing its source as every policy entry must (§0.6);
  - it evaluates each proposal on a training dev set and on a separate validation dev set;
  - it rejects any proposal whose validation gain is much smaller than its training gain;
  - it queues the survivors for operator approval, and nothing enters `policy/` without that approval;
  - the sealed holdout is never part of the loop;
  - any model it uses must be local and free.

  **Why the validation-set guard:** in Phase 5, fixes built from dev sets raised dev-2 recall far more than holdout recall, and the fixes built on structural patterns mostly did not transfer (ADR-0014, Results). A training-set gain alone does not show that a rule generalises.
