# ADR-0039: Fresh draw #1 is withdrawn and becomes dev set dev3

## Context

- ADR-0037 drew the fresh final evaluation set (ADR-0003 Amendment A2) by repository topic. The first 15 repositories of the walk were pinned and labelled, with the architect's corrections (ADR-0037 O7, relabel R04), and committed in `bench(labels): fresh, folders 01-15 with architect relabel R04` (a9b18c5).
- The detectors and policy were frozen at the tag `detector-frozen-phase13` before the capture (ADR-0037 O6). Under that freeze no fix can go into the detectors or policy until the fresh set is scored.
- **Operator decision (2026-12-30).** Draw #1 is withdrawn before any scoring and becomes a dev set. The operator's reason: the detector must improve recall before the final evaluation.
- **Nothing on draw #1 was ever scanned or scored.** No detector, scanner or scorer ran on any of its trees. The tools that did run were the fetch and pin steps, the tree hashes, the zip step and the mechanical label check (ADR-0037 O5).
- The first labels already show the recall gap: in the first 15 repositories the labellers found 17 positives in 8 repositories.

## Options considered

### O1. What draw #1 becomes
- **(a) A dev set, `dev3`: seen, and allowed to guide fixes. Chosen (operator, 2026-12-30).**
  - Its labels were committed before any scan, so it is a labelled dev set like dev-2 (ADR-0013). Unlike dev-2, it comes from the topic draw, whose bias is independent of the detectors' patterns (ADR-0026 O3, O4).
  - Using it for fixes is what the operator wants: the recall round (ADR-0040) groups its misses with those of dev-2 and author-dev.
- (b) Keep draw #1 as the final evaluation set and continue the walk, with the detectors frozen. Rejected by the operator: the final evaluation would measure a detector whose recall is known to need work.
- (c) Discard draw #1. Rejected: its labels were made before any scan and are a new, independently biased dev set. Discarding them wastes the labelling.

### O2. How the set moves
- **(a) Copy to `bench/dev3/` in its own `bench(labels): dev3 …` commit, then register it and remove `bench/fresh/` in a later commit. Chosen.**
  - A label commit may touch one set directory only (ADR-0007 O8, `bench/history.py`), so the copy and the removal cannot share a commit.
  - **What changes in the copy:** each `labels.yaml` gets `"corpus": "dev3"` in place of `"fresh"`, and nothing else. The manifest header gets `set: "dev3"` and a new `role`. Everything else is byte for byte: the pins, `candidates.json`, `walk.json`, `architect_relabel.md`, and each `labeller_report.md` (the labeller's answer, which still says `fresh`).
  - **Registration:**
    - `dev3` joins `REMOTE_SETS` (`bench/labels.py`, `bench/corpora.py`, `bench/history.py`), the labels schema's `corpus` pattern, and the dev sets of `bench/scorer/run_dev.py`.
    - It joins the exclusions of `scripts/select_fresh.py` (`OTHER_SETS`), so draw #2 cannot take a dev3 repository again.
- (b) `git mv` in one commit. Rejected: the commit would touch two set directories.

### O3. The freeze guard
- **(a) Retire it for draw #1. Chosen (operator, 2026-12-30).**
  - The guard (`bench/freeze.py`, ADR-0037 O6) applies while `bench/fresh/` exists. When `bench/fresh/` is removed, the guard stops applying.
  - The tag `detector-frozen-phase13` stays, as the record of what draw #1 was labelled against. It is not moved or deleted.
  - Before draw #2 is captured, a new freeze tag is set and `FREEZE_TAG` names it (ADR-0041).
- (b) Keep the guard on with an empty `bench/fresh/`. Rejected: it would block the recall round, which is the point of the change.

## Decision

Adopt O1(a), O2(a) and O3(a) (operator, 2026-12-30). Draw #1 is withdrawn before any scoring and is dev set `dev3`. The ADR-0003 A2 fresh-set conditions are met only by a later draw (ADR-0041).

## Consequences

- **dev3 is seen.** Its per-repository results may appear in the repository and in chat, like dev-2's (ADR-0014 O7). It can never again serve as a final test.
- **Per-fix deltas:** from the recall round on, fixes are judged on dev, dev-2, author-dev and dev3, under the 0.02 rule (ADR-0040).
- **ADR-0037** keeps its record of draw #1 (O1 to O7). Its capture, salt and walk are not reused.
- **Phase 13's fresh-set scoring** waits for draw #2. Until then the README Status cannot report a fresh-set result.
- `scripts/fresh_kit.py` keeps `fresh` as its corpus, for draw #2. The 15 folders in `~/orthrus-labelling/` are left as they are.

## Sources

- ADR-0003 Amendment A2; ADR-0007 O8 (one set per label commit); ADR-0013 (dev-2); ADR-0014 O7 (dev sets may name repositories); ADR-0026 O3, O4; ADR-0037 O5 to O7.
- Commit a9b18c5, `bench(labels): fresh, folders 01-15 with architect relabel R04`.

## Status

Accepted 2026-12-30 (operator).
