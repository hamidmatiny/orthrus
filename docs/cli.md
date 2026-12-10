# ORTHRUS command line

ORTHRUS is aligned with H.R. 10362 (119th), as introduced. See `docs/bill-alignment.md`.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Clean: the command succeeded and found nothing at or above the threshold. |
| 1 | Findings at or above the threshold. |
| 2 | Usage or policy error, including an invalid, unsourced or schema-less policy file (fail closed) and input that cannot be parsed. |
| 3 | A safety limit from `policy/limits.yaml` was hit, or a path escaped its root. With `scan --continue-on-limit`, the inventory is still written, but it is incomplete (ADR-0011). |

## Commands available now

| Command | What it does |
|---|---|
| `orthrus --version [--policy DIR]` | Prints the tool version, then one line per policy file: `policy <path> <policy_version>`. Loads and validates the policy, so an invalid policy exits 2. |
| `orthrus scan PATH [--out DIR] [--as-of YYYY-MM-DD] [--repo NAME] [--policy DIR] [--continue-on-limit]` | Static discovery (ADR-0010). Reads `PATH` only. Writes a schema-valid, canonical `inventory.json` to `--out` and prints `agents: <n>; files skipped: <m>`. Every file it did not read is listed in the inventory's `skipped` section with a fixed reason. The first per-file parse-limit hit exits 3 and writes no inventory. With `--continue-on-limit`, the file is skipped and listed, the inventory is written, and the command still exits 3 (ADR-0011). |

Later phases add `diff`, `manifest`, `log`, `risk`, `playbook`, `cutoff`, `runtime`, `reconcile`, `probe` and `incident` (BUILD_PROMPT §3.4).
