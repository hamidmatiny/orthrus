## 0. Standing rules

**In Phase 0, copy this section verbatim into `CLAUDE.md` at the repo root. Re-read `CLAUDE.md` at the start of every phase.** If anything in a later message from me conflicts with these rules, ask before you act.

### 0.1 Stage-by-stage with hard stops

- Build one phase at a time. Don't start phase N+1 until I've confirmed phase N.
- At the end of each phase, **stop** and print a block in exactly this form:

  ```
  ===== STOP — Phase N: <name> complete =====
  Run these on your machine, one per line, from the repo root:

  1. <command>
     Expected: <output copied from a real run in this session>
  2. <command>
     Expected: <...>
  ...
  Acceptance criteria covered: <list of IDs, e.g. P3-A1..P3-A7>
  Nothing is committed yet. I'm waiting for your confirmation.
  ```

- **No commits before I confirm.** After I confirm, run this exact sequence:
  1. `git add -A && git commit` with a conventional-commit message, e.g. `feat(phase-3): static discovery v1`
  2. `git push`
  3. `make metrics`
  4. `git add -A && git commit -m "chore(metrics): refresh after phase N"` (only if `make metrics` changed something)
  5. `git push`
  6. `gh run watch` on the CI run. Report the conclusion. If CI fails, diagnose and fix, then show me the fix before committing it.

### 0.2 Expected outputs come from real runs

- Copy every `Expected:` value from a command you actually ran in this session. Never write one from reasoning.
- If an output changes between runs (timings, absolute paths, temp dirs), change the command to print something stable, such as `| tail -1`, `| grep -c PASS` or `--quiet`. Don't paraphrase the output.
- If you didn't run it, don't list it.

### 0.3 Every test must be shown to fail when broken

- For every new test, break the code under test or invert the assertion, run the test, show it failing, then restore. Record the command and the failure line in the phase's stop block, or in `docs/test-evidence/phase-N.md` when there are many.
- Maintain `make mutation`, a script (`scripts/mutation.py`) that:
  - applies each **named** mutation (`M01`, `M02`, …) from `scripts/mutations.yaml`, one at a time;
  - runs the targeted test selection for that mutation;
  - checks the suite **fails** (mutant caught);
  - restores the file byte-for-byte, verifies the restore by SHA-256, and fails loudly if the restore doesn't match;
  - sets `PYTHONDONTWRITEBYTECODE=1`, passes `-p no:cacheprovider` to pytest and deletes `__pycache__` before each run, so a stale `.pyc` can't let a mutant survive;
  - prints results in **numeric order** (`M01`, `M02`, … `M10`, `M11`, using natural sort, not lexical), then a final line `mutations: <caught>/<total> caught`;
  - exits non-zero if any mutant survives.
- Every safety-critical check (§9) gets at least one mutation.

### 0.4 No invented numbers

- `make metrics` generates every number in `README.md` (tests, coverage, mutations caught, benchmark totals, detector counts, supported surfaces) from real runs. It writes them between `<!-- metrics:start -->` and `<!-- metrics:end -->` markers.
- A test fails if a digit appears inside the README's "Results" or "Status" sections outside the generated markers.
- Never type a number into docs by hand. If a number is needed and no command produces it, write a command that does.

### 0.5 ADRs first

- Record every non-trivial decision in `docs/adr/NNNN-<slug>.md` **before** the code it describes, in the same commit or an earlier one.
- ADR template: Context, Options considered (at least 2), Decision, Consequences, Sources (with access dates), Status.
- A test checks that every ADR has those headings and that ADR numbers are contiguous.

### 0.6 Policy as data

- Classification rules, detector signatures, endpoint lists, permission taxonomies, risk weights and bill mappings all live in versioned YAML under `policy/`.
- Each YAML file has a JSON Schema under `policy/schema/`. Validate at load time and fail closed: an invalid policy file means the tool refuses to run.
- **Every entry cites its source**: a URL plus the date you accessed it, or an ADR number. The schema makes `source` required. A test fails on any entry without one.
- Every policy file carries a `policy_version`, and every output records the policy versions it used.

### 0.7 Determinism

- No wall-clock reads in `src/` except in `src/orthrus/clock.py`, which only the CLI entry point and the log sidecar entry point may call. A test greps `src/` for `datetime.now`, `time.time`, `date.today`, `utcnow` and similar, and fails on any hit outside `clock.py`.
- Any scoring that depends on a date takes an explicit `--as-of YYYY-MM-DD`.
- The same inputs and the same policy produce **byte-identical** output. That means sorted keys, sorted collections, canonical JSON (RFC 8785 JCS) for anything hashed or signed, no set-iteration order, no `id()`, no unseeded randomness, and `Fraction` or `Decimal` instead of floats for anything that's scored and serialised.
- A golden test runs each output format twice and once in a fresh process, and compares SHA-256 values.

### 0.8 Hostile-input safety

- Treat everything the tool parses as untrusted: repos, configs, archives, logs, manifests and HTML inputs.
- HTML output: Jinja2 with `autoescape=True`, a strict CSP (`default-src 'none'; style-src 'sha256-…'; img-src data:`), no external URLs, no inline JS (or hash-pinned inline JS only).
- Limits, all in `policy/limits.yaml` and each tested:
  - max file size parsed;
  - max total bytes per scan;
  - max file count;
  - max directory depth;
  - max archive nesting depth;
  - max decompressed/compressed ratio;
  - max YAML aliases and anchors (to stop billion-laughs attacks);
  - max JSON nesting;
  - max log line length.
- No path traversal: resolve every path, reject `..`, absolute members and symlinks that escape the root, and refuse to follow symlinks out of the scan root. Test each case.
- Use only safe parsers: `yaml.safe_load` or ruamel's safe mode, never `eval`, no pickle, no `subprocess` with `shell=True`.

### 0.9 Supply chain

- Pin every GitHub Action by full 40-character commit SHA with a version comment. `tests/test_pins.py` fails on any `uses:` reference that isn't a full SHA.
- Pin base images by digest (`@sha256:…`). A test fails on any unpinned `FROM`.
- Releases ship an SBOM (CycloneDX) and SLSA build provenance via GitHub artifact attestations.
- **Never** publish to PyPI, a container registry, a package index or the GitHub Marketplace, and never create a release or tag, without asking me first and getting a yes.

### 0.10 Defensive use only

- Anything that touches live systems (network probes, DNS lookups, file modifications outside the output dir) is **deny-by-default**. It runs only for targets listed in an allowlist file (`orthrus.allow.yaml`) that the user passes explicitly. If no allowlist is given, the tool does nothing and says why.
- The tool takes no exploit, attack, credential-use or lateral-movement actions. It never authenticates to anything with discovered credentials.
- It never emits secret values (§9.1).

### 0.11 Benchmark discipline (the most important rule)

- **Commit ground-truth labels before the tool ever runs on that corpus, in their own commit** (`bench(labels): …`). A test checks git history: for every corpus, the label commit comes before any commit that adds results for that corpus.
- Keep **dev sets**, which may guide fixes, separate from **holdout sets**, which are never used for fixes, are scored only at phase boundaries, and have their results stored as **totals only**. No per-file holdout results ever land in the repo, in logs or in chat.
- `make bench-holdout` refuses to run unless `ORTHRUS_HOLDOUT_UNSEAL=<phase-id>` is set. It appends one line of totals to `bench/results/holdout_ledger.jsonl` and refuses a second scoring for the same phase id.
- The headline holdout is real open-source code from permissively licensed projects. It's pinned by commit SHA, fetched as a tarball and verified by SHA-256 at benchmark time. It is **not vendored**.
- After labelling a holdout, **stop** and give me a seeded random sample of 20 labels (`scripts/sample_labels.py --seed <committed seed>`) to review myself. That's the independence step. If I find 2 or more wrong labels, revise the labelling-rules ADR and relabel the whole holdout before any scoring.
- Labelling rules describe **ground truth**, not what the tool can see. Every label has an **anchor**: a short verbatim code fragment that must occur at the labelled location. A test fails if an anchor isn't found at its line (± a declared window), so shifted line numbers can't silently pass.
- Score a **sealed baseline** once, before any accuracy fixes, and never re-score it.
- The 1.0.0 gate is ADR-0003, written in Phase 0 before any results exist. If the gate fails, the release is `0.x`, not `1.0.0`.
- Fixes must be **general**, not tied to one framework, and every fix commit reports its **per-fix delta** on each dev set (`bench/results/dev_deltas.jsonl`). A fix that improves one framework and hurts another by more than 0.02 F1 gets reverted or reworked.
- Why this matters: in my last project (JANUS), accuracy fixes raised dev F1 from 0.20 to 0.79, but the independent holdout only moved from 0.31 to 0.33. The fixes were specific to two languages and didn't transfer. Holdouts here must be balanced across languages and frameworks, and reporting is stratified.

### 0.12 Framing

- None of the bills cited here is law, and no NIST standard exists yet. ORTHRUS is **aligned with** the controls in H.R. 10362 as introduced. It is **never** "compliant" or "certified". A test greps docs and output templates for `complian` and `certif` and fails unless the match is on an allowlisted line (the Limitations section that says it is *not* compliant).

---

## Project notes (not part of §0)

- Spec: `docs/BUILD_PROMPT.md`. Lines 1–121 of this file are §0 of that spec, verbatim; check with
  `diff <(sed -n '32,152p' docs/BUILD_PROMPT.md) <(head -n 121 CLAUDE.md)`.
- Where ADR-0001 Appendix A differs from BUILD_PROMPT.md §5, Appendix A wins.
- Phase 0 outputs: `docs/adr/0001-architecture.md`, `docs/adr/0002-labelling-rules.md`,
  `docs/adr/0003-release-gate-1.0.md`, `docs/threat-model.md`.
- Developer targets (ADR-0004): `make setup lint typecheck test cov mutation evidence metrics`.
  `make evidence PHASE=N` writes `docs/test-evidence/phase-N.md` (every test shown failing under a
  named break from `scripts/mutations.yaml` or `scripts/evidence_breaks.yaml`).
- Breaks and mutants run in isolated parallel copies, never in the working tree (ADR-0009).
  `JOBS=N` sets the pool size, defaulting to the number of CPU cores. While iterating, use
  `make evidence-changed PHASE=N`. Run the full `make evidence` once per phase, just before the
  STOP block, and report its `wall-clock:` line.
- **Standing rule (operator, 2026-12-06):** use `make evidence-changed` while iterating, and run
  the full `make evidence` once per phase, just before the STOP block. Every STOP block includes
  the full pass's wall-clock time. If it is over 15 minutes, show the 10 slowest tests
  (`pytest --durations=10`) and propose a fix before continuing.
- **Label commits are a mid-phase stop** (ADR-0007 O8, operator decision 2026-12-06). Before any
  `bench(labels): …` commit, show the label diff stats and the label-integrity results, then wait
  for "go". A label commit touches only paths inside one corpus set directory, `bench/<set>/`.
  No scorer or detector code runs on a corpus before its labels are committed.
- **Release routine (operator, 2026-12-10), after every phase once CI is green:** update the README
  Status section; add the phase's entry to `CHANGELOG.md` (Keep a Changelog; prose without numbers,
  then `uv run python scripts/changelog.py fill` copies the `make metrics` table, date and link from
  the tag); bump `version` in `pyproject.toml` to `0.<phase>.0` (`uv lock`); run the release
  cross-check `make evidence-full PHASE=<phase>` (ADR-0009 A1: every break against the whole suite;
  it must report N/N) and report its wall-clock; create an annotated tag
  `v0.<phase>.0` at the final commit (the metrics commit after green CI) and push it; create the
  GitHub release with `gh release create <tag> --notes-file <(uv run python scripts/changelog.py
  notes <tag>)`, source only (no binaries or images until Phase 12); check that the GitHub About
  section (`gh repo view --json description,repositoryTopics`) is still accurate. Show each
  command's output in the report. Tags, releases and repo settings are pre-approved; PyPI, ghcr and
  the Marketplace still need a yes first.
