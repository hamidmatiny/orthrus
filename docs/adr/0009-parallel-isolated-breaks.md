# ADR-0009: Parallel, isolated mutation and evidence runs

## Context

`make evidence` applies every named mutation and evidence break (202 at the end of Phase 2), one at a time, and runs the **whole** suite under each (§0.3). `make mutation` applies each mutation and runs its targeted tests. Both edit files **in the working tree** and restore them afterwards (verified by SHA-256), and both run serially. The cost grows as breaks × suite time. At the end of Phase 2 a full evidence pass took about ten minutes, and both the break count and the suite will keep growing every phase.

Two other problems come from editing in place:
- An interrupted run (Ctrl-C, a crash, a full disk) can leave a mutant in the working tree.
- Nothing else may touch the repository during a run. Editing a file mid-run changes which tests fail under the break being applied.

The operator asked (2026-12-06) for:
- isolated temporary copies;
- a parallel pool (default: one worker per CPU core);
- deterministic output order;
- `make evidence-changed` for iteration, with the full pass still run once per phase before the STOP block;
- every existing guarantee kept;
- wall-clock time printed by the scripts.

## Options considered

### O1. Where a break is applied
- (a) In the working tree, as before. Rejected for the reasons above, and it rules out running in parallel.
- (b) A `git worktree` per worker. It shares objects with the main repository, but it checks out `HEAD`. Uncommitted and untracked changes, which are exactly what is being tested while iterating, would have to be overlaid by hand. It also writes metadata under `.git/worktrees/` that a crash leaves behind. Rejected.
- **(c) A plain copy per worker of what the tests see.** Each copy holds:
  - every file in `git ls-files --cached --others --exclude-standard` that exists on disk, so tracked files, plus untracked files that aren't ignored;
  - a copy of `.git` (under 10 MB), so history tests (`tests/bench/test_history.py`) and `git status` behave as in the working tree.

  Ignored files (`.venv/`, caches, coverage data) are not copied. Tests run with the main environment's interpreter and `PYTHONPATH=<copy>/src:<copy>`. That puts the copy ahead of the editable install's `.pth` entry. Before any break runs, each copy is checked: `orthrus`, `bench` and `tests` must import from inside the copy, or the run stops. **Chosen.**

### O2. How work runs in parallel
- (a) `concurrent.futures.ProcessPoolExecutor`, with each worker process owning a copy. Python worker processes have no clean exit hook, so removing the copies afterwards needs extra machinery.
- **(b) A pool of N dispatch threads, each owning one copy, and each break run as its own `pytest` subprocess.** The work is entirely in the subprocesses, which are separate processes, so N breaks really do run at once on N cores. The parent creates and removes the copies in a single `TemporaryDirectory`. **Chosen.** The operator asked for a "process pool". This gives N concurrent processes, but the pool object that hands out work uses threads.

`--jobs N` (Make: `JOBS=N`) sets the pool size, defaulting to `os.cpu_count()`. With `--jobs 1` the run is serial, but still isolated.

### O3. Determinism
- **Results are collected, then printed and written in natural ID order** (`M01 … M10`, then `E01 …`), whatever order they finish in. `docs/test-evidence/phase-N.md` contains no timings, worker numbers or paths, so it is byte-identical however many jobs ran. **Chosen.**
  - Amended 2026-12-10: failure messages are also normalised. Run-specific paths become `<repo>` and `<tmp>/`, and hex runs of 12 or more characters become `<hex>`. A break that injects nondeterminism (E18) makes its test quote fresh hashes, and these differ on every run. Before this, two phase-3 runs differed on that one line.
- (b) Stream results as they finish. Rejected, because the order would depend on scheduling.

### O4. Guarantees kept
- **Exact-once find, and the compile check.** Every `.py` mutant must compile, or the harness stops before running it.
- **Restore verified by SHA-256.** It happens inside the copy after each break, because a copy is reused for its worker's next break.
- **`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`, and `__pycache__` removed** (now including `bench/`) before each run.
- **For each mutant, its targeted tests must pass unmutated first.**
- **Mutation output in natural order, ending in `mutations: <caught>/<total> caught`.** The exit status is non-zero if any mutant survives.
- **Evidence:** the unbroken suite must pass, every collected test must fail under at least one break, and the exit status is non-zero otherwise.
- **New: the working tree is never written.** The SHA-256 of every file a break targets is recorded before the run and checked after it, and a mismatch fails the run.

### O5. `make evidence-changed`
- (a) Run every break whose `tests` selection covers a changed test. Most evidence breaks select the whole suite (`tests: [tests]`), so this would select almost everything.
- **(b) Select a break if any of these holds:**
  - its target file changed relative to `HEAD`;
  - its YAML entry is new or differs from `HEAD`;
  - it made a test in a changed test file fail in the last full evidence pass, read from `docs/test-evidence/phase-N.md`;
  - its `tests` selection names a changed path more narrowly than the whole suite.

  "Changed" means `git diff --name-only HEAD` plus untracked files that aren't ignored. Each selected break runs its declared selection (Amendment A1; before it, the whole suite). The run reports, and fails on, any test in a changed test file that no selected break made fail. It never writes `phase-N.md`. **Chosen.** It is a fast check while iterating and does not replace the full pass. The full `make evidence` runs once per phase, just before the STOP block, and its output is the evidence of record.

### O6. Timing
- **Both scripts measure their own wall-clock time with `time.perf_counter()`** and print it on the line just before their summary line: `wall-clock: <seconds> s (jobs=<n>)`. The summary line stays last, so the `tail -1` checks are unchanged. **Chosen.** §0.7 restricts wall-clock reads in `src/` (and, by ADR-0007 O11, `bench/`). Developer scripts in `scripts/` are not product code, timing is never written into a file, and it does not affect any result.

### O7. Amendment A1: declared test selections (operator decision, 2026-12-10)
The Phase 4 full pass took 1270.6 s with 16 jobs, over the 15-minute rule, because each of 444 breaks ran the whole suite. 215 evidence breaks declared `tests: [tests]`, and the mutations, whose YAML already names targeted tests, ran the whole suite too. The operator approved the following in advance, to apply if the pass stayed over 900 s after the slowest test was fixed (it did):
- **Each break runs the test selection declared in its YAML entry** (`tests:`), in `make evidence` and `make evidence-changed`. The harness never guesses a selection at run time. A selection may still be the whole suite (`tests: [tests]`); it is then declared, not assumed.
- **Coverage is still checked over the whole suite.** The unbroken baseline still runs the whole suite and lists every collected test. The run fails if any collected test is never made to fail by some break, and `docs/test-evidence/phase-N.md` still reports `N/N`.
- **Release cross-check.** Once per release, before tagging, `make evidence-full PHASE=N` runs every break against the whole suite, as before this amendment. It applies the same never-killed check and writes `docs/test-evidence/phase-N-whole-suite.md`. The release routine in `CLAUDE.md` gains this step.
- **How the 215 selections were set.** Each `tests: [tests]` evidence break got the test files that failed under it in the whole-suite pass at commit `760a814` (`docs/test-evidence/phase-4.md`, the "Every test" table), written once into `scripts/evidence_breaks.yaml`. This was a one-off authoring step, not run-time logic. A break that made no test fail there (E291) keeps `tests: [tests]`. One test, `tests/unit/test_policy_loader.py::test_yaml_aliases_not_allowed_in_policy`, was made to fail only by M15 outside M15's declared tests, so M15's selection gains that file.
- **Every declared path must exist.** A test fails if a selection names a missing path, because pytest would then error on every run and every test in it would look "killed".
- A selection narrower than the whole suite can miss a test outside it that the break would also fail. That only loses extra kills; it cannot hide a test that no break fails, because the coverage check fails on that. The release cross-check restores the full picture once per release.

## Decision

Adopt O1(c), O2(b), O3, O4, O5(b), O6 and Amendment A1 (O7).
- `make mutation` and `make evidence` run in isolated parallel copies.
- `make evidence-changed PHASE=N` runs the changed subset.
- Phase STOP blocks report the full pass from `make evidence`.

## Consequences

- A full evidence pass takes roughly the serial time divided by the number of cores, plus the cost of copying (one copy per worker, made once).
- The working tree may be edited, or a run interrupted, without risk to the repository. Interrupting a run deletes its copies.
- Peak disk use is N copies of the repository. Peak memory is N concurrent pytest processes. `JOBS=` limits both.
- Tests that run `git` or a fresh interpreter run inside the copy, against the copy, so they keep testing the code under the break.
- `make evidence-changed` can miss a test that is new and that no earlier break was recorded as making fail. It reports such a test as never failing, which is the safe direction. The full pass stays the authority.

## Sources

- Python `concurrent.futures` documentation, https://docs.python.org/3.12/library/concurrent.futures.html (accessed 2026-12-06).
- Python `site` module (`.pth` files are appended after `PYTHONPATH` entries), https://docs.python.org/3.12/library/site.html (accessed 2026-12-06).
- git-ls-files(1), `--cached --others --exclude-standard`, https://git-scm.com/docs/git-ls-files (accessed 2026-12-06).
- ADR-0004 (mutation harness and evidence), ADR-0007 O11 (no clock in `bench/`).

## Status

Accepted, 2026-12-06. Operator decision (2026-12-06). Amendment A1 (O7) accepted 2026-12-10, operator decision.
