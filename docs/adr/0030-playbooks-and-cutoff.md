# ADR-0030: Revocation playbooks, `orthrus cutoff` and the allowlist file

## Context

BUILD_PROMPT §6 and §10 P9-A3 and P9-A4 ask for two things.

**A playbook per agent, in JSON and Markdown.** It lists:
- the credentials to rotate, by reference name and where they are configured;
- the MCP server entries to disable, and the files they are in;
- the CI workflows to disable;
- the cloud resources to stop, as provider commands the operator runs. ORTHRUS never runs them.
- the checks to make after the cut-off.

**`orthrus cutoff`, with three modes:**
- `--plan` prints the actions.
- `--apply` edits only local config files named in an allowlist:
  - it writes a byte-for-byte backup first;
  - it records the change in a tamper-evident log (ADR-0028);
  - it is idempotent;
  - it can be undone with `--revert`.
- S2 tests cover:
  - paths outside the allowlist;
  - path traversal and symlink escapes;
  - case and Unicode tricks;
  - wildcards;
  - an empty allowlist.

  Mutations M02 (the allowlist check inverted) and M03 (symlink resolution skipped) must be caught.

§0.10 requires anything that touches live systems to be deny-by-default: it acts only on targets in an `orthrus.allow.yaml` the user passes explicitly.

## Options considered

### O1. Playbook content and source
- **(a) Built from the inventory alone. Chosen.** `orthrus playbook INVENTORY.json --agent ID` reads the agent's record and writes one playbook.
  - Credentials, MCP entries, CI workflow files, k8s workloads and IaC resources are all in the inventory already, with their file and line.
  - A playbook names each credential by its reference (`env:OPENAI_API_KEY`, `ci_secret:ANTHROPIC_API_KEY`). It never names a value, because the inventory never holds one (S1).
  - JSON follows `schemas/playbook-v1.schema.json`. Markdown is rendered from that JSON, escaped as in ADR-0024.
- (b) Re-scan the repository for every playbook. Rejected: the playbook must match the inventory the operator reviewed.

### O2. Commands printed for the operator
Every command comes from `policy/risk/playbook_actions.yaml`, keyed by agent kind or resource type, with its documentation source.
- **Placeholders.** A command holds placeholders the operator fills in, such as `<agent-id>`: ORTHRUS reads code, not cloud state, so it cannot know live identifiers.
- **The commands:**
  - `aws_bedrockagent_agent`: `aws bedrock-agent delete-agent --agent-id <agent-id>`.
  - `aws_bedrockagentcore_agent_runtime`: `aws bedrock-agentcore-control delete-agent-runtime --agent-runtime-id <agent-runtime-id>`.
  - `google_vertex_ai_reasoning_engine`: a REST `DELETE` on `reasoningEngines/<resource-id>`, as documented. No CLI command is documented.
  - **k8s workloads:** `kubectl scale <kind>/<name> --replicas=0 -n <namespace>`, where kind is `deployment` or `statefulset`; the kubectl documentation describes this command for both. A Job is deleted with `kubectl delete job`.
  - **CI workflows:** `gh workflow disable <workflow-file>`.
- **ORTHRUS never runs any of them.** They are text.
- Rejected: running cloud commands with an allowlist. §6 says "ORTHRUS never runs cloud commands".

### O3. What `--apply` may change
- **(a) MCP server entries in client configuration files only. Chosen.** This is §6's example.
  - **Clients with a disable field:** where the client's policy entry has one (ADR-0010 `disabled_field`, for example `"disabled": true`), apply sets it.
  - **Clients without one:** apply removes the entry. A removed entry no longer runs, and the backup keeps it for `--revert`.
  - **Formatting:** the edited file is written as JSON with two-space indents (or TOML for TOML clients). Comments in JSONC files are lost; the backup keeps the original bytes. The plan says so before apply runs.
  - **Inline secrets:** an entry's inline secret, if any, stays in the file exactly as it was. Apply changes only the disable field or the entry's presence, and never prints a value.
- (b) Also edit CI workflow files, for example to remove the job. Rejected for v1: workflow edits are code changes that need review, and `gh workflow disable` does the same without touching the repository.
- (c) Also edit k8s manifests. Rejected for the same reason. The playbook prints the `kubectl scale` command instead.

### O4. The allowlist file
```yaml
schema_version: "1"
files:          # paths relative to --root; each one exact, no wildcards
  - .cursor/mcp.json
```
`schemas/allow-v1.schema.json` validates it.

- **No match, no action.**
  - An absent `--allow`, an empty `files` list or a missing file means `--apply` does nothing, says why and exits 2.
  - `--plan` needs no allowlist: it only prints.
- **Comparing paths.** Both the allowlisted path and the target path go through `resolve_within(root, ...)` (§0.8), which:
  - rejects `..`, absolute paths, NUL bytes and symlinks that leave the root;
  - is the function M03 mutates.

  The two resolved paths are then compared by device and inode (`os.path.samefile`), not by text, because macOS file systems are usually case-insensitive and normalise Unicode. The target must also be a regular file, not a symlink, and the edit is written to that resolved path.
- **Wildcards.** Any `*`, `?` or `[` in an allowlist entry makes the whole file invalid (exit 2).
  - **Why:** wildcard abuse is an S2 case, and an exact list is easy to review.
- **Hostnames.** `hosts:` is reserved for `probe` and `runtime ingest` (Phase 10).
- Rejected: matching on normalised path text. On a case-insensitive file system, two different strings can name one file. `samefile` checks the file itself.

### O5. Backup, log, idempotence and revert
- **Before any write,** apply copies the file to `<out>/backups/<sha256 of original>.bak`. It checks the copy by SHA-256 and refuses to continue if the copy does not match.
- **Apply writes the new file atomically:** a temporary file in the same directory, `fsync`, then `os.replace`.
- **Apply appends one entry to the log** given by `--log` (required with `--apply` and `--revert`). It uses action `file_write`:
  - target: the file's root-relative path;
  - attrs: `agent_id`, `operation` (`cutoff_apply` or `cutoff_revert`), `before_sha256`, `after_sha256`, `server`.
  - With `--key`, apply also writes a checkpoint, so the change is protected at once.
- **Idempotence.** If the entry is already disabled or absent, apply changes nothing and writes nothing. It logs a `cutoff_apply` entry with `before_sha256 = after_sha256` and prints `already cut off`.
- **`--revert`** restores the backup named by the last `cutoff_apply` entry for that file in the log. It only does so when the file's current SHA-256 equals that entry's `after_sha256`.
  - **If the file changed since,** revert refuses, because restoring would discard someone else's edit.
  - **If it succeeds,** it logs `cutoff_revert`.
- **Round trip.** A test checks that apply then revert gives back the original bytes.

### O6. CLI
```
orthrus playbook INVENTORY.json --agent ID [--format json|md] [--out FILE] [--policy DIR]
orthrus cutoff INVENTORY.json --agent ID --root DIR --plan
orthrus cutoff INVENTORY.json --agent ID --root DIR --apply --allow orthrus.allow.yaml --log DIR --out DIR [--key FILE]
orthrus cutoff INVENTORY.json --agent ID --root DIR --revert --allow orthrus.allow.yaml --log DIR --out DIR
```
- **`--root`** is the directory that was scanned.
- **The inventory is untrusted input.** It is validated against its schema and read under the file-size and JSON-depth limits.
- **The clock:** `cutoff` reads it through `orthrus.clock` for log timestamps. The CLI is the only caller.

## Decision

O1(a), O2, O3(a), O4, O5 and O6.

## Consequences

- **What it cuts off:** only MCP server entries in allowlisted local files. Every other action is printed for a human: credentials, CI workflows, k8s workloads and cloud resources.
- **Formatting:** apply rewrites the configuration file's formatting and drops JSONC comments. The backup and revert restore the exact bytes.
- **No process restart:** a client that has already started an MCP server may keep it running until it restarts. The playbook's checks say to restart the client.
- **Who changed what is evidence:** every apply and revert is in the tamper-evident log.

## Sources

- BUILD_PROMPT §0.8, §0.10, §6 (playbooks, cutoff), §9 S2 (M02, M03), §10 Phase 9.
- AWS CLI `bedrock-agent delete-agent` (required `--agent-id`): https://docs.aws.amazon.com/cli/latest/reference/bedrock-agent/delete-agent.html (accessed 2026-12-14).
- AWS CLI `bedrock-agentcore-control delete-agent-runtime` (required `--agent-runtime-id`): https://docs.aws.amazon.com/cli/latest/reference/bedrock-agentcore-control/delete-agent-runtime.html (accessed 2026-12-14).
- Google Cloud, delete a deployed agent (`reasoningEngines.delete`, REST `DELETE .../reasoningEngines/RESOURCE_ID`): https://docs.cloud.google.com/gemini/platform/scale/runtime/manage-deployed-agents.md.txt (accessed 2026-12-14).
- Kubernetes, `kubectl scale` ("Set a new size for a deployment, replica set, replication controller, or stateful set"): https://kubernetes.io/docs/reference/kubectl/generated/kubectl_scale/ (accessed 2026-12-14).
- GitHub CLI, `gh workflow disable` ("Disable a workflow, preventing it from running"): https://cli.github.com/manual/gh_workflow_disable (accessed 2026-12-14).
- ADR-0010 (MCP client entries, disabled fields), ADR-0024 (Markdown escaping), ADR-0028 (tamper-evident log).

## Status

Accepted, 2026-12-14 (Phase 9).
