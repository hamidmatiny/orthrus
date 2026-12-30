# ADR-0038: Code scanning with CodeQL

## Context

ADR-0003 includes "0 open code-scanning alerts" in the 1.0.0 gate. The repository has never had a code-scanning analysis, and the Phase 5 gate preview listed the condition as unknown. The operator asked for a CodeQL workflow (docs/todo.md, Phase 12, operator 2026-12-13). That item was not done in Phase 12 and was carried to Phase 13, before the gate decision.

- The Action's own test workflow does not upload SARIF to this repository (ADR-0036), so no other tool writes alerts here.
- CodeQL is free for public repositories.
- Its built-in suites:
  - `default` is highly precise, with few false positives;
  - `security-extended` adds queries of slightly lower precision and severity;
  - `security-and-quality` adds maintainability and reliability queries on top.
- `actions` is a CodeQL language identifier, for GitHub Actions workflows.
- A configuration file can leave paths out of the analysis with `paths-ignore`.

## Options considered

### O1. Tool
- **(a) CodeQL through `github/codeql-action` `init` and `analyze`. Chosen.**
  - Pinned at the same commit the Action's SARIF upload already uses (v4.39.7).
  - **Languages:** `python` (all of ORTHRUS) and `actions` (the workflows and `action.yml`).
  - **When it runs:** on pushes to `main`, on pull requests, and weekly, so new queries reach code that has not changed.
  - **Permissions:** top-level `permissions: {}`. The job gets `contents: read` and `security-events: write` only.
- (b) Default setup, enabled in the repository settings. Rejected: its configuration lives outside the repository, so the pin test cannot check it, and a change to it leaves no commit.

### O2. What is analysed (Q3, for the operator)
- **(a) Everything except `bench/` and `tests/`. Recommended.**
  - `bench/` holds hand-made agents and the benchmark code. `tests/` holds hostile inputs written on purpose: path traversal, YAML bombs and fake secrets.
  - Alerts on those files would describe the fixtures, not ORTHRUS, and ADR-0003's condition is about the shipped code.
  - What remains is `src/`, `scripts/`, the workflows and `action.yml`.
  - **Operator decision (2026-12-29): (a).**
- (b) The whole repository. Stricter. Every alert in a fixture would then be dismissed by hand with a reason, and each dismissal is a judgement made after the result is seen.

### O3. Query suite (Q3, for the operator)
- **(a) `security-extended`. Recommended.** Security queries only, wider than the default suite.
- (b) `default`. The narrowest suite, which makes the gate condition easiest to meet.
- **Operator decision (2026-12-29): (a).**
- (c) `security-and-quality`. Rejected: its quality queries report maintainability issues, which ADR-0003's condition was not meant to cover.

## Decision

Adopt O1(a), O2(a) and O3(a) (operator, 2026-12-29): CodeQL `security-extended` on everything except `bench/` and `tests/`, configured in `.github/codeql/codeql-config.yml`.

## Consequences

- From the first analysis on `main`, alerts are open and visible at `/security/code-scanning`. At Phase 13, the gate script reads the open-alert count from the API.
- Each alert is either fixed in code or dismissed with a written reason, and the Phase 13 gate report lists every dismissal.
- The pin test (`tests/meta/test_pins.py`) covers the new workflow, as it covers every workflow.

## Dismissals

- **Alert #1, `py/overly-permissive-file`, `src/orthrus/identity/keys.py`** (operator, 2026-12-29). Dismissed with reason "won't fix" and the comment "trust file holds public keys only; private key is written 0o600".
  - The flagged mask is the `0o644` that `keygen` passes to `_write_exclusive` for the trust file, which holds public keys that verifiers are meant to read.
  - The private key goes through the same function with `0o600`.

## Sources

- GitHub Docs, "CodeQL query suites": https://docs.github.com/en/code-security/code-scanning/managing-your-code-scanning-configuration/codeql-query-suites (`default`, `security-extended`, `security-and-quality`), accessed 2026-12-19.
- GitHub Docs, "Customizing your advanced setup for code scanning": https://docs.github.com/en/code-security/code-scanning/creating-an-advanced-setup-for-code-scanning/customizing-your-advanced-setup-for-code-scanning (`config-file`, `paths-ignore`, `queries`), accessed 2026-12-19.
- CodeQL, "Supported languages and frameworks": https://codeql.github.com/docs/codeql-overview/supported-languages-and-frameworks/ (`actions` identifier), accessed 2026-12-19.
- `github/codeql-action` v4.39.7, commit `536ab0cf61cdc964bbc218ac93b5274e7c297b2c` (ADR-0036 Sources).
- ADR-0003 (Decision: 0 open code-scanning alerts); docs/todo.md (Phase 12, operator 2026-12-13).

## Status

Proposed 2026-12-19. Accepted 2026-12-29 (operator: O2(a), O3(a)). Amended 2026-12-29 (alert #1 dismissed).
