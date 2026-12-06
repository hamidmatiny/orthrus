# ORTHRUS command line

ORTHRUS is aligned with H.R. 10362 (119th), as introduced. See `docs/bill-alignment.md`.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Clean: the command succeeded and found nothing at or above the threshold. |
| 1 | Findings at or above the threshold. |
| 2 | Usage or policy error, including an invalid, unsourced or schema-less policy file (fail closed) and input that cannot be parsed. |
| 3 | A safety limit from `policy/limits.yaml` was hit, or a path escaped its root. |

## Commands available now

| Command | What it does |
|---|---|
| `orthrus --version [--policy DIR]` | Prints the tool version, then one line per policy file: `policy <path> <policy_version>`. Loads and validates the policy, so an invalid policy exits 2. |

Later phases add `scan`, `diff`, `manifest`, `log`, `risk`, `playbook`, `cutoff`, `runtime`, `reconcile`, `probe` and `incident` (BUILD_PROMPT §3.4).
