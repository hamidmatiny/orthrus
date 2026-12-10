# ADR-0010: Static discovery v1 (detectors, policy data, scan output)

## Context

Phase 3 (BUILD_PROMPT §10) builds the static head of the pipeline:
- MCP client configuration detectors (P3-A1);
- framework detectors for Python, TS/JS, Go, Java and C# (A2);
- CI, Kubernetes and IaC detectors (A3);
- `orthrus scan`, which writes a schema-valid, deterministic `inventory.json` (A4);
- untuned dev scores in `bench/results/dev_v1.json` (A5).

The constraints come from ADR-0001 D1, ADR-0002, ADR-0006 and ADR-0007:
- one general predicate for agents ("model client + tool binding + loop/runner"), with per-framework knowledge kept as data;
- every policy entry cites a source;
- no policy entry for anything ADR-0001 Appendix A marks PENDING VERIFICATION;
- detectors never write, and they read only the scan root.

**No tuning against dev in this phase** (P3-A5, §0.11). Detectors are written from:
- the labelling rules (ADR-0002);
- the vendor documentation recorded in ADR-0001 Appendix A;
- unit tests on fixtures written inside `tests/`.

The dev corpus is scored once, at the end of the phase, and the result is reported, not iterated on. The Phase 4 sealed baseline must measure these untuned detectors.

## Options considered

### O1. Parsers and dependencies
- **(a) Python `ast`, and `tree-sitter` with per-language grammar wheels for TS/JS, Go, Java and C#.** Also `python-hcl2` for Terraform, stdlib `tomllib` for TOML, the existing `load_json` with a JSONC pre-pass for JSON(C), and ruamel.yaml for YAML. **Chosen** (it confirms ADR-0001 O2). Pins, resolved by `uv add` on 2026-12-06 and locked with hashes in `uv.lock`:
  - `tree-sitter==0.27.0`
  - `tree-sitter-javascript==0.25.0`
  - `tree-sitter-typescript==0.23.2`
  - `tree-sitter-go==0.25.0`
  - `tree-sitter-java==0.23.5`
  - `tree-sitter-c-sharp==0.24.0`
  - `python-hcl2==8.2.0`, which pulls in `lark==1.3.1` and `regex==2026.12.6`

  `pyproject.toml` pins these with `==`.
- (b) Regex per language. Rejected in ADR-0001: it is brittle on aliases and multi-line calls, and it can't tell code from comments or strings. ADR-0002 D2 makes comments and strings negatives.

### O2. One IR for every language
- **(a) Each language front-end lowers its source to the same small IR:**
  - **imports** (module, imported name, local alias);
  - **calls**, each with:
    - the callee as dotted text, with its root name resolved through the imports;
    - **keys**: keyword arguments (Python, C# named arguments), object-literal property names in the first argument (TS/JS), composite-literal field names (Go), or builder-chain method names (Java/C#/TS fluent calls);
    - the identifiers passed as tool values;
    - the string value of a `name` key, if any;
    - the assigned variable, if any;
    - the line span;
    - whether the call sits inside a `for`/`while` loop;
  - **decorators/annotations** on functions;
  - **environment reads** (`os.environ[...]`, `os.getenv`, `process.env.X`, `os.Getenv`, `System.getenv`, `Environment.GetEnvironmentVariable`), each with a string-literal name.

  Comments, strings and docstrings never produce IR, so they can't produce findings. **Chosen.**
- (b) A matcher per framework working on raw syntax trees. Rejected: a fix would apply to one framework only, which is the JANUS failure mode.

### O3. The agent predicate (K1), as data in `policy/surfaces/frameworks.yaml`
Each entry has:
- `language`;
- `framework` (the ADR-0007 label vocabulary);
- `imports` (module prefixes; at least one must be imported in the file);
- `constructors` (callee names, matched on the last one or two dotted segments);
- `tool_keys` (keys that bind tools, or built-in actions such as `handoffs`);
- `model_keys`;
- `implies_loop`, true when the vendor documents the constructor as an agent with a runner;
- optional `tool_decorators`;
- optional `provider` (the framework's own default model provider, if it has one).

A call **is reported as `framework_agent`** when all of these hold:
1. its file imports one of the entry's modules;
2. its callee matches a constructor;
3. it binds tools, through a `tool_keys` key with a non-empty value, or (for decorator-registered tools) through a function in the same file decorated with one of the entry's `tool_decorators` that names the constructed object;
4. either `implies_loop` is true, or a runner call appears in the same file.

It is **not reported** if:
- the file is under a test path;
- the file is under a vendored or dependency directory.

Both path lists live in `policy/surfaces/scope.yaml` (citing ADR-0002 D2), together with the credential-name suffixes and the model-provider inference tables.

A **raw SDK loop** entry (`kind: raw_loop`) matches a call to `messages.create` / `chat.completions.create` / `responses.create` (or the documented equivalent) that has a `tools` key and sits inside a loop. This is ADR-0002 D1's "hand-written loop".

MCP server implementations are tool providers (ADR-0002 D2), so no entry targets them.

### O4. MCP client configs (K2), as data in `policy/surfaces/mcp_clients.yaml`
Each verified client location from ADR-0001 A.1 is an entry. It gives:
- a path pattern, relative to any directory in the scan, e.g. `.cursor/mcp.json`, `**/claude_desktop_config.json`, `.codex/config.toml`;
- the format (`json`, `jsonc` or `toml`);
- the key path to the server map (`mcpServers`, `servers`, `mcp_servers`, `context_servers`);
- the disabled field and its polarity (`disabled: true` or `enabled: false`).

**PENDING VERIFICATION locations are left out:** Zed file paths, Windsurf/Devin key name, Claude Desktop MSIX, Grok Build TUI `config.toml`, and VS Code profile and Dev Containers paths.

For each server entry the detector records:
- its transport (`stdio` with the command, or `http`/`sse` with the URL host);
- the **names** of env vars, from `env`/`env_vars` keys and from `${VAR}`, `${env:VAR}` and `$VAR` references in any string;
- whether any `env` or header value is a literal (not a reference). That sets `inline_secret_present: true`, and the value itself is never stored, hashed or printed.

The anchor is the server's key line. JSON and JSONC positions come from a small tokenizer that tracks the key path. TOML positions come from the `[<table>.<name>]` header line, which is located only after `tomllib` has parsed the file.

### O5. CI (K3), Kubernetes (K4) and IaC (K5)

**CI, from `.github/workflows/*.y{a,}ml`, loaded with line information.** ruamel's round-trip loader constructs no arbitrary objects and runs behind the same alias and expansion guards as `load_yaml`. A step is an agent step when either:
- its `uses:` names a known agent action (`policy/surfaces/ci.yaml`: claude-code-action, codex-action, run-gemini-cli); or
- its `run:` invokes a documented non-interactive agent CLI form:
  - `claude -p` / `--print`;
  - `codex exec` / `codex e`;
  - `copilot -p` / `--prompt`;
  - `agy -p` / `--print` / `--prompt`.

  Sources: the vendor pages, accessed 2026-12-06. `gemini -p` is left out because its headless page does not name the executable and the CLI has been replaced.

The job named `copilot-setup-steps` in `copilot-setup-steps.yml` is a positive per job. Each step records:
- the job's `permissions`;
- the workflow triggers (autonomy `triggered`);
- `secrets.NAME` references, by name only.

**Kubernetes, from YAML documents with `kind` in Deployment, StatefulSet, DaemonSet, Job or CronJob.** A workload is an agent when either:
- a container `image` matches an entry in `policy/surfaces/k8s.yaml`; or
- its `command`/`args` name a file in the scan that has a K1 finding (resolved by path suffix).

An LLM key on its own is never enough (ADR-0002 K4). Each workload records:
- its service account;
- `secretKeyRef` / `envFrom` secret names;
- RBAC and NetworkPolicy presence.

The anchor is the `metadata.name` line.

**IaC, from Terraform `.tf` files parsed with python-hcl2.** The resource types in `policy/surfaces/iac.yaml` are those ADR-0002 K5 defines as agents:
- `aws_bedrockagent_agent`;
- `aws_bedrockagentcore_agent_runtime`;
- `google_vertex_ai_reasoning_engine`.

The anchor is the `resource "<type>" "<name>"` line, located after a successful parse and outside comments. Action groups and similar resources become tools of the agent they reference. CloudFormation, CDK and Bicep are out of scope for v1.

### O6. From findings to the inventory
- **(a) A finding becomes an `Agent`.** Its ID is `agent_id(scope="static", kind, repo, path, declared_name)` (ADR-0001 O3). `repo` is `--repo` (default `local`), so IDs don't depend on where the checkout sits. `declared_name` is, in order of preference:
  - the `name` key's string;
  - the assigned variable;
  - the server key (MCP);
  - the job/step id (CI);
  - `metadata.name` (k8s);
  - the resource address (IaC);
  - otherwise `<callee>#<n>` by order in the file.

  Each location's **anchor is a verbatim prefix of the anchor line that ends at the matched token**: the callee (or a chain's first link), the quoted server key or TOML header, `uses: <ref>` or `run:`, `metadata.name`, or the `resource "<type>" "<name>"` header. If the prefix holds a quote character, only the token is kept. This means a value written later on the same line (an inline API key, an `env` value, a header) can never reach the output (S1). An earlier draft used the whole line, and a scratch run leaked a literal token through it. Whole-line anchors are rejected for that reason.

  **Per-file breaches (the choice ADR-0005 left to this phase).**
  - A file that fails to parse is skipped and listed with a fixed reason, `unparseable: <ErrorType>`. Parser messages are never copied, because they can quote file content (S1).
  - A per-file parse-limit breach (JSON nesting, YAML aliases or expanded nodes) **stops the scan with exit code 3**. The message names the limit and the file, and no inventory is written, as §9 S5 requires. This was chosen over skipping the file and carrying on. Skipping would hide a hostile input behind a successful exit.
  - ADR-0011 adds an opt-in `--continue-on-limit`: it skips the file, lists it in the inventory's `skipped` section, writes the inventory and still exits 3. The default described here is unchanged.
  - Files over `max_file_bytes` are still skipped by `walk`, as ADR-0005 decided.

  Records with the same ID merge, keeping all their locations. `as_of` comes from `--as-of`, or from `clock.today_utc()` in `cli.py` only. `policy_versions` lists every policy file used. Output is canonical JSON, validated against `schemas/inventory-v1.schema.json` before it is written. **Chosen.**
- (b) Emit raw findings and build agents later. Rejected: A4 requires a schema-valid inventory now.

### O7. Dev scoring (P3-A5)
- **`make bench-dev` scans each `bench/dev/<stratum>` as its own root.** It converts every static finding (the records the inventory's agents are built from, before ID merging) into an ADR-0007 finding, carrying the attributes the labels assess (`framework`, `model_provider`, `tools`, `credential_refs`, `enabled`). It scores the findings with `bench/scorer` and writes `bench/results/dev_v1.json`, with per-stratum reports and micro totals. **Chosen.** It never reads a holdout. The result is reported once in the STOP block. Changes in this phase are limited to making detectors work at all: fixing crashes and wiring, never adjusting signatures to move a dev score.

## Decision

Adopt O1(a), O2(a), O3, O4, O5, O6(a) and O7.

## Consequences

- Adding a framework means adding a policy entry, not code. A matcher fix applies to every framework in a language family.
- Five language front-ends must keep producing the same IR. A shared IR test suite checks equivalent snippets in every language.
- Some vendor surfaces are deliberately absent until they are verified. They are listed in this ADR, so a missed detection there is a known gap, not a silent one.
- Dev scores from this phase are expected to be modest. Phase 4 seals them as the baseline, and Phase 5 fixes must be general (§0.11).
- New runtime dependencies: tree-sitter and five grammar wheels, and python-hcl2 with lark and regex. All are pinned in `uv.lock` with hashes.

## Sources

- ADR-0001 Appendix A (A.1–A.5, A.10), with the access dates recorded there.
- Claude Code headless mode, https://code.claude.com/docs/en/headless (accessed 2026-12-06).
- Codex non-interactive mode, https://learn.chatgpt.com/docs/non-interactive-mode (accessed 2026-12-06).
- GitHub Copilot CLI programmatic reference, https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference (accessed 2026-12-06).
- Antigravity CLI headless mode, https://antigravity.google/docs/cli/headless/ (accessed 2026-12-06).
- PyPI: tree-sitter, tree-sitter-javascript, tree-sitter-typescript, tree-sitter-go, tree-sitter-java, tree-sitter-c-sharp, python-hcl2, https://pypi.org/ (resolved by `uv add`, 2026-12-06).
- ADR-0002 (labelling rules), ADR-0006 (policy and inventory format), ADR-0007 (finding format, scorer).

## Status

Accepted, 2026-12-06.
