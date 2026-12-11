# To-do by phase

Agreed follow-ups that belong to a later phase. Each item names who decided it and when.

## Phase 5

- **Record failed holdout attempts in the ledger automatically** (operator, 2026-12-10). When `make bench-holdout` fails, the runner appends a "failed attempt" line to `bench/results/holdout_ledger.jsonl`: phase id, commit SHA and error type, with no totals. That records future failed attempts automatically instead of by hand, as was done for the Phase 4 attempt at `c943f4d` (ADR-0003 Baseline appendix).
