# ADR-0022: failed holdout attempts in the ledger, and tests for two silent breaks (F08)

## Context

F08 of Phase 5 has two parts (operator decision, 2026-12-11).

**Part 1: tests for evidence breaks E203 and E291.** Both have shown "0 tests failing" in every evidence pass since Phase 3 and Phase 4 (`docs/test-evidence/phase-4.md`, `phase-5.md`). Each is a gap in the suite:

- **E203** makes `chain_matches` accept a fluent chain that has the constructor but no tool-binding method. Today `bound_tools` rejects such a chain as well, because no chain signature has another way to bind tools. So no scan-level test can tell the two apart. The predicate's own rule is untested. A chain signature that gained a decorator, registration call or built-in action would then accept a chain with no tool method, and nothing would fail.
- **E291** removes the early return for a corpus that is already extracted. The second `fetch` then re-extracts from the cached tarball. The existing test checks that the second call returns the same root and downloads nothing more, and both still hold. Nothing checks that a completed tree is reused without work.

**Part 2: failed-attempt lines.** `make bench-holdout` (ADR-0012 O9) appends one line of totals per phase and refuses a second scoring of the same phase. A failed attempt leaves no trace: a scan error, a missing tree, a dirty working tree. A run that failed after the holdout was unsealed could therefore be retried until it suited, and the ledger would show only the last run. The operator asked that every failure of `make bench-holdout` append a line with the phase id, the commit SHA and the error type, and no totals.

## Options considered

1. **E203: a direct unit test of `chain_matches` (chosen).** It covers a chain with the constructor and no tool method, a tool method with an empty argument, and an inner link of a chain. **E291: a cache-hit test** that deletes the cached tarball after the first fetch, so any re-extraction fails or re-downloads.
2. **E203: remove the check from `chain_matches` as redundant.** Rejected. The predicate is the documented rule for chain signatures (ADR-0010 O3), and its correctness should not depend on another function's current policy.
3. **Failed attempts: one line per failure, with the same phase key (chosen).**
   - The line is `{"phase", "commit", "outcome": "failed", "error"}`. A scoring failure adds `"exception"`, the exception's type name.
   - A failed line does not count as a scoring of its phase, so a retry stays possible.
   - The appended line leaves the working tree dirty. The next attempt is refused until the line is committed, so every failure enters git history before a retry.
4. **Failed attempts: refuse any retry after a failure.** Rejected. One transient error (a cache path, a missing fetch) would cost the phase its only holdout scoring.
5. **Failed attempts: a separate log file, not the ledger.** Rejected. The ledger is the one place the record of holdout use is read from, and a second file could be left out of a commit.

## Decision

Options 1 and 3.

- **Error codes** are a closed set:
  - `already_scored`;
  - `dirty_tree`;
  - `missing_labels`;
  - `not_fetched`;
  - `missing_synthetic`;
  - `scoring_failed`, with `exception`;
  - `unexpected`, with `exception`, for any other error.

  A message never goes into the line, because a message can name a repository or a file (§0.11). The commit is `git rev-parse HEAD`, or `unknown` when git cannot answer.
- **When nothing is recorded:** a run without a valid `ORTHRUS_HOLDOUT_UNSEAL=phase-<n>`. It has no phase to record under, and it never reads a holdout file.
- **Readers.**
  - `ledger_phases` counts only scored lines, which are lines without `outcome` (the Phase 4 line) or with `outcome: scored`.
  - New scored lines carry `outcome: scored`.
  - `make metrics` reads only scored lines.
  - The label-history check (`bench/history.py`) is unchanged: a failed line names no corpus.

## Consequences

- E203 and E291 each fail at least one test, and `make evidence` shows them as caught.
- Every failure of an unsealed holdout run is in the ledger, and in git once committed. A refusal that read no holdout file is also recorded, for example a dirty tree or a phase already scored. It is noise, but it is honest noise: the record shows each time the holdout command was run for a phase.
- After a failure, the operator commits the ledger line (a `chore(holdout)` commit) and retries. The retry's totals are the phase's result. The failed lines before it stay visible.

## Addendum, 2026-12-12: the six remaining silent breaks

After the Phase 5 STOP, the operator asked for each remaining break that caught nothing to get a test, or for its code to be removed as dead with a note.

- **E201** (framework import gate skipped). Bare constructor names already resolve through imports in `callee_matches`, so every test passed. Gap: a dotted constructor (`AgentExecutor.from_agent_and_tools`) or a fluent chain (`AiServices.builder(...).tools(...)`) with no framework import. Two negatives added to `tests/discover/test_frameworks.py`.
- **E310** (truncated tarball hash in a manifest). `tarball_sha256` is informational (ADR-0012 O12), so nothing read its form. `test_committed_manifests_are_pinned` now requires 64 lowercase hex digits.
- **E407** (tree pairs hashed in archive order). Extraction already returned paths in sorted order, so the existing reordered-archive test could not see the change. A direct test calls `tree_sha256` with the files out of order.
- **E456** (C# initializer members not recorded as keys). The existing C# fixture uses `new ChatCompletionOptions { … }`, whose keys the constructor call also carries. Gap: a target-typed `new() { Tools = … }` has no constructor call, and only the scope keys show its tools. A positive added to `tests/discover/test_raw_sdk.py`.
- **E479** (Go keyed fields keep their `literal_element` wrapper): **dead code, removed.** In tree-sitter-go a wrapped key has exactly the text of its child, and the key is read as text, so the unwrap changed nothing reachable. The one difference was a raw-string (backtick) map key, which no binding lookup reads, because lookups use identifiers. The value unwrap stays. The break was removed with the code.
- **E492** (per-repository mean counts repositories without positives): **dead code, removed.** Every positive label adds exactly one TP or one FN, so `prf` returns no recall exactly when a repository has no positive label. The `labels_positive` test in `deltas.per_repo_average` repeated that, and the break was removed with it. The same guard in `bench/scorer/score.py` was left unchanged, because the holdout scorer is not edited before a holdout run, and mutation M80 covers it.

`run_dev --set dev` and `--set dev2`, scores and attribute rates, are byte-identical before and after these changes.

## Sources

- BUILD_PROMPT §0.3 (every test shown failing), §0.11 (totals only, one scoring per phase); ADR-0009 (evidence breaks); ADR-0010 O3; ADR-0012 O8 and O9.
- Operator instruction for Phase 5 (2026-12-11): "failed-attempt lines in the ledger".

## Status

Accepted, 2026-12-11.
