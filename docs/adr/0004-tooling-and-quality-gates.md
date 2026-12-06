# ADR-0004: Tooling, quality gates, mutation harness and test evidence

## Context

The standing rules require `make setup lint typecheck test cov mutation metrics`, `mypy --strict` on `src/`, named mutations with byte-exact restore (§0.3), every number in the README generated from real runs (§0.4), and proof that every new test fails when the code under test is broken (§0.3). CI must run the same gates with SHA-pinned Actions (§0.9).

## Options considered

### O1. Lint and format
- **(a) `ruff` (lint + format).** Chosen: one fast tool, replaces flake8/isort/black.
- (b) flake8 + black + isort. Rejected: three tools, slower, overlapping config.

### O2. Type checking
- **(a) `mypy --strict` on `src/`.** Chosen: required by the spec.
- (b) pyright. Rejected for the gate (the spec names mypy); usable locally.

### O3. Build backend and layout
- **(a) `hatchling`, `src/` layout, `uv` lockfile.** Chosen. `policy/` and `schemas/` stay at the repo root (spec §3.2) and are force-included into the wheel as `orthrus/_data/`; an editable checkout reads them from the repo root.
- (b) setuptools. Rejected: more configuration for data files.
- (c) Move `policy/` into the package. Rejected: the spec's tree keeps policy as a top-level, reviewable artefact.

### O4. Mutation testing
- (a) A general mutation tool (mutmut, cosmic-ray). Rejected: random mutants, slow, and the spec asks for **named**, targeted mutations tied to safety checks.
- **(b) Own harness `scripts/mutation.py` over `scripts/mutations.yaml`.** Chosen. Each mutation is an exact find/replace that must occur exactly once in its file, with a targeted pytest selection. The harness:
  - first runs the selection on unmutated code and refuses to continue if it fails (a failing baseline would make every mutant look "caught");
  - sets `PYTHONDONTWRITEBYTECODE=1`, passes `-p no:cacheprovider`, deletes `__pycache__` before each run;
  - restores the file byte-for-byte and verifies the restore by SHA-256, failing loudly on mismatch;
  - prints results in natural order (`M01 … M09, M10 …`) and a final line `mutations: <caught>/<total> caught`;
  - exits non-zero if any mutant survives.
- **Defence in depth gets one mutation per guard.** Where two independent guards defend the same case (lone surrogates: the code-point check and strict UTF-8 encoding; unsourced policy entries: the per-file schema and the envelope check; path traversal: the lexical check and post-resolution containment; policy/schema pairing: both directions), each guard has a unit test that exercises it alone and its own named mutation (M20–M25, M36–M37). Disabling either guard is caught even though the end-to-end behaviour still holds. Schema and pin-detector guards that a parametrized test covers case by case also get one mutation each (M26–M35), with the test case IDs naming the mutation that targets them.
- **M10 placement.** BUILD_PROMPT §9 defines M10 as "add `datetime.now()` in a scorer". No scorer exists in Phase 1, so M10 temporarily adds the call to `src/orthrus/model/ids.py`. M10 moves into the scorer in Phase 2, in the same commit that adds the scorer. *Update (Phase 2):* M10 now targets `bench/scorer/score.py`, caught by `tests/meta/test_wallclock.py::test_no_wall_clock_in_bench_code` (ADR-0007 O11). *Update (2026-12-06):* ADR-0009 moves mutation and evidence runs into isolated, parallel copies of the repository. Every guarantee in O4 and O5 is kept.

### O5. Proving every test can fail (§0.3)
- (a) Hand-run each break and paste output into an evidence file. Rejected: does not scale and is easy to get wrong.
- **(b) `scripts/test_evidence.py`.** Chosen. It applies every mutation in `scripts/mutations.yaml` plus every break in `scripts/evidence_breaks.yaml` (same format; breaks may target test files or repo files, for example inverting an assertion or adding a digit to the README), runs the **whole** suite under each, and records which test IDs failed and the first failure line. It writes `docs/test-evidence/phase-N.md` and exits non-zero if any collected test never failed under any break.

### O6. README metrics
- **(a) `scripts/metrics.py`** runs the suite with coverage and the mutation harness, then rewrites only the text between `<!-- metrics:start -->` and `<!-- metrics:end -->`. Chosen.
- (b) Hand-maintained badges. Rejected by §0.4.

### O7. CI
- **(a) One GitHub Actions workflow (`ci.yml`)** running lint, typecheck, tests and mutation on Python 3.12, with `permissions: contents: read`, `persist-credentials: false` on checkout and every `uses:` pinned by 40-character SHA with a version comment. Chosen.

## Decision

Adopt O1(a), O2(a), O3(a), O4(b), O5(b), O6(a), O7(a). Python floor is 3.12 (`.python-version`).

CI pins (resolved 2026-12-06 with `gh api repos/<owner>/<repo>/git/ref/tags/<tag>`; both are lightweight tags pointing at commits):

| Action | Tag | Commit SHA |
|---|---|---|
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `astral-sh/setup-uv` | v10.4.2 | `36300bab3f61b84e19f32b6bd26b7897f3c7e951` |

## Consequences

- Mutations are only as good as the breaks someone thinks of. The evidence script makes gaps visible (a test that no break fails is reported), but it cannot prove a test is *meaningful*.
- `make metrics` and `make evidence` re-run the suite many times. That is acceptable while the suite runs in seconds; revisit if it grows past a few minutes.
- Pinned Action SHAs need deliberate updates; Dependabot (Actions ecosystem) can propose them later.

## Sources

- Build spec `docs/BUILD_PROMPT.md` §0.3, §0.4, §0.9, §10 Phase 1.
- GitHub Actions security hardening ("Pin actions to a full-length commit SHA"; tags "can be moved or deleted"), accessed 2026-12-06: https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions
- Release tags: https://github.com/actions/checkout/releases/tag/v7.0.1 ; https://github.com/astral-sh/setup-uv/releases/tag/v10.4.2 (accessed 2026-12-06)

## Status

Proposed (Phase 1).
