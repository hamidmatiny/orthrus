# ADR-0011: Parse-limit hits in real repositories (`--continue-on-limit`)

## Context

ADR-0010 O6 decided that a per-file parse-limit breach stops `orthrus scan` with exit code 3 and writes no inventory. Per-file limits cover JSON nesting, YAML aliases and YAML expanded nodes from `policy/limits.yaml`. This follows §9 S5: a hostile input must stop the tool, not slip past behind a successful exit.

Real repositories can trip these limits without being hostile, for example:

- generated JSON fixtures nested deeper than `max_json_depth`;
- Helm or CI YAML that uses many anchors;
- test data for a YAML parser.

Phase 4 scans pinned open-source projects for the headline holdout. With stop-on-first-hit as the only behaviour, two things go wrong:

- One such file would produce no inventory at all for the whole repository, so an operator learns nothing about the agents in the rest of it.
- One such file would sink a whole benchmark corpus, so the score would measure the limit, not the detectors.

The question is how to let a scan continue past such a file without hiding that the scan was incomplete.

## Options considered

### O1. Keep stop-on-first-hit as the only behaviour
- Simple, and S5 holds trivially.
- Rejected as the only mode. It gives nothing on real repositories that hold one deep fixture, and a benchmark run would have to drop or edit the corpus. That is worse: the corpus would no longer be what was pinned.

### O2. Always skip and carry on, exiting 0
- Rejected. It brings back exactly what ADR-0010 O6 refused: a hostile input hidden behind a successful exit.

### O3. Raise the limits
- Rejected. The limits are the hostile-input defence (ADR-0005). Raising them to fit one repository weakens every scan, and some repository will always exceed the new value.

### O4. Opt-in `--continue-on-limit`, still exiting 3 (chosen)
- **The default is unchanged (S5).** Without the flag, the first per-file parse-limit hit stops the scan with exit code 3, the message names the limit and the file, and no inventory is written.
- **With `--continue-on-limit`, the scan continues past each such file:**
  - The offending file is skipped. It is listed in the inventory's new `skipped` section with the fixed reason `safety limit exceeded: <limit_id>`. The limit id comes from policy, and the parser's message is never copied, so no file content can reach the output (S1).
  - Every other file is scanned as usual, and the inventory is still validated against its schema and written.
  - The command **still exits 3**. Stderr says how many files were skipped and that the inventory is incomplete. A script that checks the exit status cannot mistake a partial scan for a clean one. A scan that hit no limit exits 0 as before.
- **Scan-wide limits always stop the scan, with or without the flag.** These are total bytes, file count and directory depth. They bound the work done, not one file, so skipping a file does not apply. Files over `max_file_bytes` are still skipped by `walk`, as before (ADR-0005), with the reason `file larger than max_file_bytes`.

### O5. The `skipped` section of the inventory
- `schemas/inventory-v1.schema.json` gains a required array, `skipped`, of `{path, reason}` objects sorted by path and then reason. It lists every file the scan did not read: walk skips, `unparseable: <ErrorType>` and, with the flag, `safety limit exceeded: <limit_id>`. It is present and empty when nothing was skipped. This changes the v1 schema before any release; no released inventory exists.
- Reasons are fixed text. Paths are relative to the scan root, as in `locations`.

### O6. Benchmark runs
- **Every benchmark scan runs with `continue_on_limit`.** That covers `make bench-dev` now and the holdout runs from Phase 4. A corpus is scored as pinned, and a file the detectors could not read counts as missed (its labels become false negatives). This is not an exemption from the limit.
- **Every benchmark report carries `files_skipped_limit`.**
  - The findings document fed to `bench/scorer` must contain the count, and `bench/scorer/findings.schema.json` makes it required. The scorer refuses a document without it, so no detector, now or later, can produce a report that omits it.
  - Each per-corpus report repeats the count, in both full and totals-only form, and `dev_*.json` carries the total.
  - The one-line summary of `make bench-dev` ends with `limit_skipped=<n>`, and the holdout ledger line from Phase 4 will carry it as well.
  - The null detector reads no files and reports 0.
- A non-zero count is reported next to the score. It is never used to exclude a corpus or to adjust a score.

## Decision

Adopt O4, O5 and O6. The default stays stop-and-exit-3 (S5). Mutations M71–M74 cover the flag's exit code, the skipped listing, the flag being honoured, and the benchmark count.

## Consequences

- Operators get an inventory of a real repository that holds one pathological file. The exit code and stderr still say the inventory is incomplete.
- Benchmark scores stay comparable across runs and corpora, and any incompleteness shows in every report.
- Inventory consumers must accept the new `skipped` field. The sample golden inventory and its test now include it.
- Adding `files_skipped_limit` changed the findings documents, so `findings_sha256` changed in `bench/results/dev_null.json` and `bench/results/dev_v1.json`. Their scores are unchanged: the dev count is 0, and both files were regenerated.

## Sources

- BUILD_PROMPT §9 S5 (parse limits stop the tool with exit code 3) and §0.8 (hostile-input limits).
- ADR-0005 (safety limits), ADR-0007 (finding format and scorer), ADR-0010 O6 (per-file breaches).
- Operator decision, 2026-12-10: keep exit 3 as the default; add opt-in `--continue-on-limit` that lists the file, writes the inventory and still exits 3; require the limit-skip count in every benchmark report.

## Status

Accepted, 2026-12-10.
