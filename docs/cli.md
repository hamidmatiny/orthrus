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
| `orthrus scan PATH [--out DIR] [--as-of YYYY-MM-DD] [--repo NAME] [--policy DIR] [--continue-on-limit] [--format LIST] [--sarif-threshold BAND] [--fail-on BAND]` | Static discovery (ADR-0010). Reads `PATH` only. Writes the outputs named in `--format` to `--out` and prints `agents: <n>; files skipped: <m>`. Every file it did not read is listed in the inventory's `skipped` section with a fixed reason. The first per-file parse-limit hit exits 3 and writes no output. With `--continue-on-limit`, the file is skipped and listed, the outputs are written, and the command still exits 3 (ADR-0011). Every agent is scored (ADR-0029): tools carry permission classes, approval gates are listed under `hitl`, owners come from CODEOWNERS. With `--fail-on BAND`, exits 1 when any agent's band is at or above `BAND`; without it, findings never change the exit code. |
| `orthrus diff OLD.json NEW.json [--format json\|md] [--out FILE] [--policy DIR]` | Compares two inventories (ADR-0024): added, removed and changed agents, the fields that changed, permission classes added or removed per tool, and policy-version changes. The agent ID is the join key, so an agent whose code moved is "changed" (field `locations`), not removed and added. Writes canonical JSON (`schemas/diff-v1.schema.json`) or Markdown to `--out` or standard output, and exits 0. Each input is an untrusted file: it is read under the file-size limit, parsed with the JSON depth guard and duplicate-key refusal, and validated against the inventory schema. An invalid input exits 2, and a limit exits 3. |
| `orthrus manifest keygen --private FILE --trust-out FILE --not-after YYYY-MM-DD [--not-before YYYY-MM-DD] [--name NAME] [--passphrase-env VAR]` | Creates a local Ed25519 key pair (ADR-0025 O5). The private key is PKCS#8 PEM, created exclusively with mode 0600, encrypted when `--passphrase-env` names a set variable, and never written inside a git work tree. The public half is written as a trust file (`schemas/trust-v1.schema.json`). Refuses to overwrite either file. |
| `orthrus manifest init PATH --out DIR [--agent ID] [--as-of YYYY-MM-DD] [--repo NAME] [--policy DIR]` | Scans `PATH` and writes one unsigned manifest per agent (`schemas/manifest-v1.schema.json`), named `<source>-<hex16>.manifest.json`, pre-filled with what the scan observed, including one configuration digest per location. Edit the declared fields (for example `owner`) before signing. |
| `orthrus manifest sign MANIFEST --key FILE --out FILE [--passphrase-env VAR] [--policy DIR]` | Validates the manifest and writes a DSSE envelope whose payload is an in-toto Statement v1 with the manifest as its predicate (ADR-0025 O2). |
| `orthrus manifest verify ENVELOPE --trust FILE --path DIR [--as-of YYYY-MM-DD] [--repo NAME] [--out FILE] [--policy DIR]` | Checks the signature against the trust file's keys only, within each key's validity window on `--as-of`, then re-scans `DIR` and compares each field. Writes a canonical JSON result (`schemas/verify-v1.schema.json`) and prints a one-line summary to standard error. Exits 0 when verified and 1 on any failure code: `envelope_invalid`, `signature_invalid`, `key_unknown`, `key_expired`, `key_not_yet_valid`, `agent_not_found`, `field_mismatch`. An invalid trust file exits 2; a safety limit exits 3. |

| `orthrus log init DIR --log-id ID` | Creates an empty tamper-evident log (ADR-0028): `log.json`, `entries.jsonl` and `checkpoints.jsonl`. Refuses a non-empty directory. The log ID is part of every hash and signed checkpoint. |
| `orthrus log append DIR [--key FILE [--every N] [--every-seconds T]] [--passphrase-env VAR] [--policy DIR]` | The sidecar. Reads JSON Lines records (`agent_id`, `action`, `target`, optional `attrs`) on standard input and appends each as an entry, setting `seq`, `prev` and `ts` (the current UTC time). `action` is one of `tool_call`, `outbound`, `file_write`, `credential_read` or `approval`; name credentials by reference, never by value. With `--key`, writes a signed checkpoint every `N` entries or every `T` seconds. Holds an exclusive lock and syncs each write. An invalid record exits 2 and names the record's number and field, never its value. |
| `orthrus log checkpoint DIR --key FILE [--passphrase-env VAR] [--policy DIR]` | Signs the log's current head. Refuses an empty log. |
| `orthrus log verify DIR --trust FILE [--out FILE] [--policy DIR]` | Recomputes the hash chain and checks every checkpoint against the trust file's keys. Writes a canonical JSON result (`schemas/tlog-verify-v1.schema.json`) and prints a one-line summary to standard error. Exits 0 when intact and 1 on the first failure, reported as a class (`reorder`, `deletion`, `edit`, `truncation`, `bad_signature`) and an index. Entries after the last checkpoint are not protected (`docs/tlog-format.md`). |
| `orthrus log export DIR --out DIR --trust FILE [--policy DIR]` | Writes a portable copy: the log files byte for byte and `trust.json` with the public keys that signed its checkpoints. `docs/tlog-format.md` describes the format and gives a standalone verifier. |

| `orthrus risk INVENTORY.json [--as-of YYYY-MM-DD] [--fail-on BAND] [--out FILE] [--policy DIR]` | Rescores an inventory with the current policy (ADR-0029) and writes a canonical JSON report (`schemas/risk-v1.schema.json`): per agent the score, the band, the exact fraction, each factor (`x`, `A`, `H`, `O`) and the number of unclassified tools. `--as-of` only stamps the report; the score does not depend on the date. With `--fail-on`, exits 1 when any agent is at or above that band. The inventory is read as untrusted input. See `docs/risk-model.md`. |
| `orthrus playbook INVENTORY.json --agent ID [--format json\|md] [--out FILE] [--policy DIR]` | A revocation playbook for one agent (ADR-0030; `schemas/playbook-v1.schema.json`): credentials to rotate by reference and where they are configured, MCP entries to disable, CI workflows to disable, workloads and cloud resources to stop, and checks to make afterwards. Commands are printed for the operator, with `<placeholders>`; ORTHRUS never runs them. A name from the scanned code is put into a command only if it is a plain name. |
| `orthrus cutoff INVENTORY.json --agent ID --root DIR --plan` | Prints the local edits a cut-off would make to the agent's MCP entries, without changing anything. Needs no allowlist. |
| `orthrus cutoff INVENTORY.json --agent ID --root DIR --apply\|--revert --allow orthrus.allow.yaml --log DIR --out DIR [--key FILE] [--passphrase-env VAR]` | Deny by default (ADR-0030 O4). Changes only MCP client files listed in the allowlist (`schemas/allow-v1.schema.json`: exact paths, no wildcards); the target must be the same file on disk as a listed one, inside `--root`, and not a symlink. Apply disables the entry (or removes it, for clients without a disable field), after a byte-for-byte backup in `<out>/backups/`, and records the change in the log; with `--key`, it also signs a checkpoint. Applying twice changes nothing. Revert restores the backup of the last change, and refuses if the file changed since. No allowlist, an empty one or a file not on it exits 2 with nothing changed. |

### `scan --format`

A comma-separated subset of the names below (default `json`). Every output is rendered from the one canonical inventory and validated before any file is written. An unknown name exits 2 and writes nothing.

| Name | File | What it is |
|---|---|---|
| `json` | `inventory.json` | The canonical inventory (`schemas/inventory-v1.schema.json`), RFC 8785 JCS. The source of truth (ADR-0023). |
| `cdx` | `inventory.cdx.json` | CycloneDX 1.7, validated against the official schema vendored in `schemas/vendor/`. Agents are services, tools nested services, models `machine-learning-model` components (ADR-0023). |
| `sarif` | `orthrus.sarif` | SARIF 2.1.0, validated against the official schema. One result per agent at or above `--sarif-threshold` (`low`, `medium`, `high` or `critical`; default `low`). Agents without a risk score are always included, at level `warning` (ADR-0023 O4). |
| `html` | `report.html` | A self-contained report: autoescaped, a hash-pinned stylesheet under a strict Content-Security-Policy, no script, links or images. URL scheme separators from scanned files are shown as `[:]//` (ADR-0024). |
| `md` | `report.md` | The same report in Markdown, with every scanned string escaped and URLs, `www.` hosts and e-mail addresses defanged (ADR-0024). |

Later phases add `runtime`, `reconcile`, `probe` and `incident` (BUILD_PROMPT §3.4).
