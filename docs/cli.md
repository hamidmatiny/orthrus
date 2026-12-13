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
| `orthrus scan PATH [--out DIR] [--as-of YYYY-MM-DD] [--repo NAME] [--policy DIR] [--continue-on-limit] [--format LIST] [--sarif-threshold BAND]` | Static discovery (ADR-0010). Reads `PATH` only. Writes the outputs named in `--format` to `--out` and prints `agents: <n>; files skipped: <m>`. Every file it did not read is listed in the inventory's `skipped` section with a fixed reason. The first per-file parse-limit hit exits 3 and writes no output. With `--continue-on-limit`, the file is skipped and listed, the outputs are written, and the command still exits 3 (ADR-0011). |
| `orthrus diff OLD.json NEW.json [--format json\|md] [--out FILE] [--policy DIR]` | Compares two inventories (ADR-0024): added, removed and changed agents, the fields that changed, permission classes added or removed per tool, and policy-version changes. The agent ID is the join key, so an agent whose code moved is "changed" (field `locations`), not removed and added. Writes canonical JSON (`schemas/diff-v1.schema.json`) or Markdown to `--out` or standard output, and exits 0. Each input is an untrusted file: it is read under the file-size limit, parsed with the JSON depth guard and duplicate-key refusal, and validated against the inventory schema. An invalid input exits 2, and a limit exits 3. |

### `scan --format`

A comma-separated subset of the names below (default `json`). Every output is rendered from the one canonical inventory and validated before any file is written. An unknown name exits 2 and writes nothing.

| Name | File | What it is |
|---|---|---|
| `json` | `inventory.json` | The canonical inventory (`schemas/inventory-v1.schema.json`), RFC 8785 JCS. The source of truth (ADR-0023). |
| `cdx` | `inventory.cdx.json` | CycloneDX 1.7, validated against the official schema vendored in `schemas/vendor/`. Agents are services, tools nested services, models `machine-learning-model` components (ADR-0023). |
| `sarif` | `orthrus.sarif` | SARIF 2.1.0, validated against the official schema. One result per agent at or above `--sarif-threshold` (`low`, `medium`, `high` or `critical`; default `low`). Agents without a risk score are always included, at level `warning` (ADR-0023 O4). |
| `html` | `report.html` | A self-contained report: autoescaped, a hash-pinned stylesheet under a strict Content-Security-Policy, no script, links or images. URL scheme separators from scanned files are shown as `[:]//` (ADR-0024). |
| `md` | `report.md` | The same report in Markdown, with every scanned string escaped and URLs, `www.` hosts and e-mail addresses defanged (ADR-0024). |

Later phases add `manifest`, `log`, `risk`, `playbook`, `cutoff`, `runtime`, `reconcile`, `probe` and `incident` (BUILD_PROMPT §3.4).
