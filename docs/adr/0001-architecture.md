# ADR-0001: Architecture, technology choices, defensive scope and related work

## Context

ORTHRUS is a free, open-source tool that discovers AI agents in an organisation's code, configs, infrastructure and network logs; verifies each agent's identity against a signed manifest; keeps tamper-evident logs of agent actions; scores each agent's risk from its permissions; and gives operators a tested way to cut an agent off. The controls it implements are those described in H.R. 10362 (119th), as introduced (the "Stop Rogue AI Act"). That bill is not law and no NIST standard exists yet (see `docs/bill-alignment.md`).

Forces that shape the architecture:

- **Two discovery heads, one herd.** Static discovery (code, configs, IaC) and runtime discovery (logs, traffic) produce findings that must reconcile into one canonical inventory.
- **Hostile input.** Every repo, config, archive, log and manifest ORTHRUS reads may be attacker-controlled (`docs/threat-model.md`).
- **Determinism.** Same inputs and same policy must yield byte-identical output, so outputs can be diffed, hashed, signed and golden-tested.
- **Policy as data.** Detector signatures, endpoint lists, permission taxonomies, weights and bill mappings change faster than code and must each cite a source.
- **Benchmark honesty.** The previous project (JANUS) showed dev-set fixes that did not transfer. Detectors must be built around one general abstraction with per-framework data, not per-framework code paths.
- **Defensive only.** Anything touching live systems is deny-by-default and allowlist-gated. No LLM or paid-API calls anywhere.
- **The ecosystem moves monthly.** Phase 0 re-verification (Appendix A) found client renames, deprecated config formats, an archived framework and a standards SEP that went Final since the spec was drafted. Surfaces must be data, re-verifiable, and carry access dates.

## Options considered

### O1. Overall shape

- **(a) Single Python package, pipeline of pure stages** (walk → detect → reconcile → inventory → report), side-effecting commands (`cutoff --apply`, `probe`, log sidecar) isolated behind allowlist checks. **Chosen.**
- (b) Plugin architecture with dynamically loaded detector modules (entry points). Rejected for 1.0: dynamic loading widens the attack surface and makes determinism harder to guarantee; detector *signatures* are already data, which gives most of the extensibility.
- (c) Service with a database and API. Rejected: adds state, auth and network exposure for no gain at this scope; inventory history is handled by `orthrus diff` over JSON files.

### O2. Technology choices (§3.3 of the spec)

| Concern | Chosen | Alternatives weighed | Why |
|---|---|---|---|
| Language/runtime | Python 3.12+ via `uv` | Go | stdlib `ast` for Python detection, mature `cryptography`, `jsonschema`, Hypothesis; matches JANUS tooling the operator already runs. Go would give a static binary and faster walks but weaker property-testing and no in-process Python AST. |
| CLI | Typer | argparse, Click | Typer gives typed signatures and generated help on top of Click. argparse is dependency-free but verbose; Click alone is fine but duplicates type info. Exit codes stay explicit (0/1/2/3) regardless. |
| Python parsing | stdlib `ast` | LibCST | `ast` is stdlib, fast and sufficient for import/call/decorator analysis. LibCST preserves formatting, which only matters for rewriting (not needed: `cutoff` edits JSON/TOML config, not code). |
| TS/JS, Go, Java, C# parsing | `tree-sitter` with per-language grammars, pinned by version and hash | regex-only; language servers | Regex is brittle on aliasing and multi-line calls (rejected). Language servers need toolchains and network/runtime installs per language (rejected). Exact grammar package names and pins get verified when Phase 3 writes its detector ADR. |
| YAML | `ruamel.yaml` safe mode with an alias/anchor counter enforced from `policy/limits.yaml` | PyYAML `safe_load` | Both are safe loaders; ruamel gives event-level hooks to count aliases before expansion (billion-laughs guard) and YAML 1.2 semantics. |
| JSON / JSONC | stdlib `json` with a pre-parse depth guard; a small JSONC comment/trailing-comma stripper for client configs that permit them | `json5`, `commentjson` | Fewer dependencies; depth limit enforced before `json.loads`. |
| TOML | stdlib `tomllib` | `tomli` | Stdlib on 3.12. Needed for Codex `config.toml` and Grok Build TUI `config.toml`. |
| HCL | `python-hcl2` | regex over `.tf` | Real parse of resource blocks; wrapped with size limits. |
| Validation | `jsonschema` (Draft 2020-12) | pydantic-only | Schemas are a published artefact (inventory, manifest, tlog) that third parties must be able to use without ORTHRUS. Dataclasses in `model/` mirror them; round-trip tests keep them in sync. |
| Canonical JSON | Vendored RFC 8785 (JCS) module with the RFC test vectors | sorted `json.dumps` | `sort_keys` alone does not match JCS on string escaping, key ordering by UTF-16 code units, or number formatting. **Additional decision (accepted by the operator, 2026-12-06):** anything ORTHRUS canonicalises must contain no non-integer JSON numbers. Scores are serialised as fixed 1-dp decimal strings; the JCS module raises on floats. This removes the hardest part of JCS (ECMAScript number formatting) from the trusted path. |
| Crypto | `cryptography` (Ed25519, SHA-256) | PyNaCl | Widely packaged, maintained by PyCA, covers Ed25519 and PEM/raw key handling. |
| Keyless signing | `sigstore` (sigstore-python) as an optional extra; tests use local keys only, never the network | cosign CLI | In-process, no extra binary. Decided in full in the Phase 7 ADR. |
| HTML | Jinja2, `autoescape=True`, strict CSP with hash-pinned style | — | §0.8. |
| Property tests | Hypothesis | — | Needed for risk monotonicity and tlog tamper properties. |
| SBOM | `cyclonedx-py` | `syft` | Python-native and free. Re-evaluated in the Phase 12 ADR. |
| Provenance | `actions/attest-build-provenance`, SHA-pinned | slsa-github-generator | GitHub-native attestation; no reusable-workflow constraints. |
| Container | Pinned-digest slim Python base, non-root UID, read-only rootfs | distroless | Distroless Python images lag Python minor versions; decided in the Phase 12 ADR. |

### O3. Agent identifier scheme

- **(a) `urn:orthrus:agent:<scope>:<hex16>`**, where `hex16` is the first 16 hex characters of SHA-256 over JCS of the identity tuple `(kind, repo-or-host, path, declared_name)`. Stable across line shifts because line numbers are not in the tuple. **Chosen.**
- (b) UUIDv4 per finding. Rejected: not stable across scans, so `diff` and manifests break.
- (c) Content hash of the whole config fragment. Rejected as the *ID* (it changes on every edit); kept as the *config digest* used by manifests in Phase 7.

Collision handling: if two records in one inventory produce the same ID (same tuple), they are the same agent and are merged with all locations kept. A 64-bit prefix gives a negligible accidental-collision rate at inventory sizes ORTHRUS targets; a deliberate collision only merges records, it cannot hide one, because locations are kept.

## Decision

### D1. Pipeline and module boundaries

```
static head:   walker(limits) → detectors(policy YAML) ─┐
                                                        ├→ reconcile → inventory (canonical) → reports / diff
runtime head:  parsers(limits) → endpoint matcher ──────┘                │
                                     manifests → verify ─────────────────┤
                                     tlog → verify / incidents ──────────┤
                                     risk → playbooks → cutoff ──────────┘
```

| Module (`src/orthrus/`) | Responsibility | May import | Side effects |
|---|---|---|---|
| `clock.py` | The only wall-clock read | stdlib | reads time |
| `errors.py` | Typed errors mapped to exit codes | — | none |
| `model/` | Dataclasses for agent, finding, inventory; ID derivation | `report.canonical_json` | none |
| `policy/` | Load YAML under `policy/`, validate against `policy/schema/`, fail closed, expose `policy_versions` | `safety`, `model` | reads policy dir |
| `safety/` | Limits, path resolution and confinement, archive extraction guard, secret redaction | stdlib | none (pure checks) |
| `discover/static/` | Detectors: `mcp`, `frameworks/{python,ts,go,java,csharp}`, `ci`, `k8s`, `iac` | `safety`, `policy`, `model` | reads scan root only |
| `discover/runtime/` | Log parsers, endpoint matcher, well-known probe, reconcile | `safety`, `policy`, `model` | reads given logs; `probe` does allowlisted GETs only |
| `report/` | JCS, inventory JSON, CycloneDX, SARIF, HTML, Markdown, diff | `model` | writes to `--out` only |
| `identity/` | Manifest build, sign, verify | `model`, `report.canonical_json`, `cryptography` | reads keys given explicitly |
| `tlog/` | Hash chain, checkpoints, verify, export, sidecar | `report.canonical_json`, `cryptography` | appends to the log file given |
| `risk/` | Score, playbook, cutoff | `model`, `policy`, `safety`, `tlog` | `cutoff --apply` edits allowlisted local files only |
| `incident/` | Rules over tlog, 48-hour report packaging | `tlog`, `policy`, `model` | writes to `--out` only |
| `cli.py` | Typer entry point; the only caller of `clock` besides the sidecar entry point | everything | — |

Rules: detectors return findings, never write; only `cli.py` wires I/O; `safety/` has no ORTHRUS-internal imports so it can be tested in isolation.

**The general detector abstraction** (the JANUS lesson). Every code detector, in every language, evaluates the same predicate:

> agent = model client construction **+** tool binding **+** loop/runner (or a framework constructor that implies all three)

Per-framework knowledge is only *data* in `policy/surfaces/frameworks.yaml`: import paths, constructor/factory names, tool-binding argument names and decorators, runner call names. Language front-ends (Python `ast`, tree-sitter for the rest) normalise source into the same small IR (imports with aliases, calls with keyword args, decorators, assignments). A fix to the matcher therefore applies to every framework at once; a framework-specific code path needs its own ADR (spec Phase 5 A2).

### D2. CLI surface

As in spec §3.4, built up over phases:

```
orthrus scan PATH [--out DIR] [--format json,cdx,sarif,html,md] [--policy DIR] [--as-of DATE]
orthrus diff OLD.json NEW.json
orthrus manifest init|sign|verify ...
orthrus log append|checkpoint|verify|export ...
orthrus risk INVENTORY.json [--as-of DATE]
orthrus playbook INVENTORY.json --agent ID
orthrus cutoff --agent ID --plan | --apply --allow orthrus.allow.yaml | --revert
orthrus runtime ingest --allow orthrus.allow.yaml LOGS...
orthrus reconcile INVENTORY.json RUNTIME.json
orthrus probe wellknown --allow orthrus.allow.yaml
orthrus incident scan TLOG [--as-of DATE] ; orthrus incident report --window 48h
```

Exit codes: 0 clean, 1 findings at or above threshold, 2 usage or policy error, 3 safety limit hit. Documented in `docs/cli.md` from Phase 1.

### D3. Determinism approach

- Wall clock only in `clock.py`, called only by `cli.py` and the sidecar entry point; a grep test enforces it (§0.7).
- Date-dependent logic takes `--as-of`; the default is supplied by `cli.py` from `clock.py` and recorded in the output.
- All collections serialised sorted by a declared key; no set iteration, no `id()`, no unseeded randomness; seeds for benchmark sampling are committed files.
- Scores use `fractions.Fraction` internally and serialise as fixed 1-dp decimal strings.
- Anything hashed or signed goes through JCS; floats are rejected there (O2).
- Absolute paths never appear in output: locations are relative to the scan root, with `/` separators.
- Golden test per output format: two in-process runs and one fresh process, compared by SHA-256.

### D4. Safety approach (hostile input)

- All limits in `policy/limits.yaml` (file size, total bytes, file count, directory depth, archive nesting, decompression ratio, YAML aliases, JSON depth, log line length), each with a test; hitting one exits 3 with a message naming the limit.
- Paths: resolve, reject `..`, absolute archive members and symlinks escaping the root; never follow symlinks out of the scan root.
- Parsers: `ruamel` safe mode, `json` with depth guard, `tomllib`; no `eval`, no pickle, no `shell=True`. ORTHRUS never executes scanned code, never imports it, never runs package managers on it.
- Secrets: detectors record env var and secret *reference names* and a boolean `inline_secret_present`. Values never enter a `Finding` object at all: the redaction happens in the parser before construction, so no later output path can leak them. S1 canary tests cover every format and error path.
- HTML: autoescape, CSP `default-src 'none'; style-src 'sha256-…'; img-src data:`, no external URLs, no inline JS.

### D5. Defensive scope

- Deny-by-default for anything touching live systems. Network probes, DNS lookups and file edits outside `--out` run only for targets in an explicitly passed `orthrus.allow.yaml`. No allowlist → do nothing, say why, exit 2.
- `cutoff --apply` edits only allowlisted local config files (for example disabling an MCP server entry), writes a byte-for-byte backup first, records the change in the tlog, and is idempotent and reversible. Cloud revocation is printed as operator commands, never run.
- ORTHRUS never authenticates anywhere with discovered credentials, takes no exploit or lateral-movement action, and makes no LLM or paid-API calls (in product or tests).
- No inline enforcement proxy in 1.0 (operator-approved; formal scope ADR in Phase 9).

### D6. Decisions deferred to later ADRs

Inventory schema vs CycloneDX 1.7 (Phase 6), signing and envelope (Phase 7), tlog structure and checkpoint format (Phase 8), risk weights (Phase 9), proxy scope (Phase 9), runtime parser and endpoint list details (Phase 10), container base (Phase 12).

### D7. Related work and differentiation

Surveyed 2026-12-06. Items marked *search-level* were found by web search and their repos were not inspected; their descriptions come from their own pages or press coverage.

| Project | What it is | Overlap with ORTHRUS | Difference |
|---|---|---|---|
| **Praxen** (Exabeam; repo `open-agent-ai-security/praxen`, Apache-2.0, announced 2026-06-23) | "Agent Behavior Verification": compares a declared per-agent policy ("Worker Remit") against code, config, deployment state and logs. Ships as a Claude Code skill. | Per-agent permission vs intent; evidence from code and logs. | Praxen runs *inside an LLM coding agent* (its docs note the host agent may talk to its model provider) and verifies one agent you already know about. ORTHRUS is deterministic, makes no LLM calls, and starts from *discovery* (finding agents nobody declared), then adds signed manifests, a tamper-evident log and cut-off. |
| **agento11y** (Grafana Labs, `grafana/agento11y`, Apache-2.0) | Local CLI that wraps coding agents (e.g. `agento11y claude --local`) with guards and an activity record; SDKs that send telemetry to Grafana Cloud Agent Observability. | Runtime record of agent actions; guards on risky actions. | Instrumentation for agents you launch through it; no static discovery of agents across repos/IaC, no signed manifests, logs are not hash-chained. ORTHRUS's tlog could ingest such telemetry later (OpenTelemetry export is on the roadmap). |
| **agentshield** (Solo.io; repo `agentshield-dev/agentshield`, Apache-2.0, announced 2026-10-23, pre-1.0) | Learns workload communication in Kubernetes/AWS, flags attack paths and lateral movement, proposes fixes. | Containment of agents you don't control; Kubernetes focus. | A runtime network-protection layer around infrastructure; ORTHRUS is an inventory and identity tool. ORTHRUS deliberately does not enforce inline in 1.0. |
| **Snyk agent-scan** (`snyk/agent-scan`) *search-level* | Discovers locally installed agent harnesses, MCP servers and skills; checks for threats like prompt injection. | MCP client config discovery. | Search results state it sends component details to a Snyk API. ORTHRUS is offline, and also covers framework code, CI, Kubernetes and IaC. |
| **Cisco DefenseClaw** *search-level* | Scans skills, audits MCP servers, produces an AI BoM. | AI-BoM style inventory. | ORTHRUS adds identity verification, tamper-evident logs, risk scoring and a public benchmark with a sealed holdout. |
| **apisec-inc/mcp-audit**, **go-authgate/agent-scanner**, **Memanzur/boppi-scan**, **firacloudtech/enki**, **jvch0512/agent-inventory**, **perfecxion-ai/ai-agent-scanner**, **mcp-fingerprints** (PyPI) *search-level* | MCP config scanners and agent inventories of varying scope (secrets, exposure paths, SARIF, AI-BoM, EU AI Act classification). | MCP config discovery; some risk classification; some SARIF. | Mostly local-machine MCP configs. None found that combines repo-wide framework detection across five languages, CI/k8s/IaC, runtime reconciliation, signed manifests and a hash-chained log, or that publishes a pre-registered holdout benchmark. |
| **knostic/AgentSonar**, **WSO2 agent-manager** (shadow agent discovery) *search-level* | Shadow-AI detection from process-to-domain traffic; control-plane discovery of unregistered managed agents. | Runtime shadow-agent detection (ORTHRUS Phase 10). | ORTHRUS reconciles runtime evidence against a static inventory to separate matched, dormant and shadow agents. |

**Honest differentiation.** No single feature of ORTHRUS is new: MCP config scanning, AI-BoMs, agent observability and runtime containment all exist. What ORTHRUS offers is the *combination*, aimed at the controls in H.R. 10362 (119th) as introduced: two-headed discovery reconciled into one vendor-neutral inventory, independent identity verification (signature plus observed config digest), portable tamper-evident logs verifiable without ORTHRUS, a tested cut-off path, zero LLM calls and byte-identical output, and accuracy claims backed by a pre-registered gate (ADR-0003) and a sealed real-OSS holdout. If a reviewer finds an existing tool that already does this combination, this section must be updated and the project's pitch narrowed.

## Consequences

- Positive: one detector abstraction makes fixes general by construction; data-driven surfaces can be re-verified without code changes; pure stages make golden and property tests cheap; side effects are confined to three commands that all go through the allowlist.
- Negative: tree-sitter grammars add native wheels per platform (the Docker multi-arch build must cover them); the JCS float ban means any future feature that needs real numbers in signed output needs a new ADR; Typer adds a dependency on Click.
- Ongoing cost: Appendix A shows the surfaces drift monthly (renames, deprecations). Every policy entry carries a source URL and access date, and re-verification is a recurring task before each release.
- Some surface facts could not be verified in Phase 0 (marked PENDING VERIFICATION in Appendix A). Each must be verified, or dropped, before its policy entry is written.

## Sources

All accessed 2026-12-05 unless marked †, which were accessed 2026-12-06. Full per-surface list in Appendix A.

- H.R. 10362 (119th) IH text: https://www.govinfo.gov/bulkdata/BILLS/119/2/hr/BILLS-119hr10362ih.xml
- RFC 8785 (JCS): https://www.rfc-editor.org/rfc/rfc8785 (standard reference; to be re-fetched with test vectors in Phase 1)
- † Praxen: https://www.exabeam.com/press-releases/exabeam-launches-open-source-praxen-to-bring-agent-behavior-verification-to-ai-agents-and-digital-workers/ ; https://open-agent-ai-security.github.io/praxen/
- † agento11y: https://grafana.com/blog/agento11y-open-source-safety-and-observability-for-local-coding-agents-by-grafana-labs ; https://github.com/grafana/agento11y
- † agentshield: https://www.solo.io/blog/introducing-agentshield ; https://www.solo.io/press-releases/introducing-agentshield
- † Other related work (search-level): https://github.com/snyk/agent-scan ; https://github.com/apisec-inc/mcp-audit ; https://github.com/go-authgate/agent-scanner ; https://github.com/Memanzur/boppi-scan ; https://github.com/firacloudtech/enki ; https://github.com/jvch0512/agent-inventory ; https://github.com/perfecxion-ai/ai-agent-scanner ; https://pypi.org/project/mcp-fingerprints/ ; https://www.buildmvpfast.com/blog/cisco-defenseclaw-ai-agent-security-framework-ai-bom-2026 ; https://github.com/topics/shadow-ai ; https://github.com/wso2/agent-manager/issues/2705

## Status

Proposed (Phase 0). Becomes Accepted when the operator confirms Phase 0.

---

## Appendix A: Re-verification log of spec §5 surfaces (and §1 facts)

Where this appendix differs from BUILD_PROMPT.md §5, this appendix wins.

Legend: **OK** = matches the spec; **CHANGED** = the spec is outdated, use the corrected value; **ADDED** = not in the spec, found during verification; **PENDING VERIFICATION** = could not be confirmed from a primary source in Phase 0. **No policy entry may be written for a host, path, version or API marked PENDING VERIFICATION** until it is verified from a primary source and this appendix is updated with the URL and access date. Access date 2026-12-05 unless marked †.

### A.1 MCP client configuration files (§5.1)

| Client | Finding | Status | Source |
|---|---|---|---|
| Claude Desktop | macOS `~/Library/Application Support/Claude/claude_desktop_config.json`; Windows `%APPDATA%\Claude\claude_desktop_config.json`; key `mcpServers` | OK | https://modelcontextprotocol.io/docs/develop/connect-local-servers |
| Claude Desktop | Linux `~/.config/Claude/claude_desktop_config.json` is on the official page (spec said "third-party guides only") | CHANGED | same |
| Claude Desktop | MSIX/Store path and `.mcpb` extensions are not on that page | PENDING VERIFICATION | same |
| Claude Code | Project `.mcp.json` (`mcpServers`); user and local scopes in `~/.claude.json`; local scope under `projects.<abs path>.mcpServers`; does not read `claude_desktop_config.json` (import via `claude mcp add-from-claude-desktop`, macOS and WSL only) | OK | https://code.claude.com/docs/en/mcp |
| Claude Code | Exact JSON shape of user-scope entries in `~/.claude.json` not seen verbatim | PENDING VERIFICATION | same |
| Claude Code | Managed config: macOS `/Library/Application Support/ClaudeCode/managed-mcp.json`; Linux/WSL `/etc/claude-code/managed-mcp.json`; Windows `C:\Program Files\ClaudeCode\managed-mcp.json`; same format as `.mcp.json`; settings `managedMcpServers`, `allowedMcpServers`, `deniedMcpServers` | ADDED | https://code.claude.com/docs/en/managed-mcp |
| Claude Code | Transports `stdio`, `http` (alias `streamable-http`), `sse` (deprecated), `ws`; env expansion `${VAR}` and `${VAR:-default}`; whole entry from one scope wins, fields are not merged | ADDED | https://code.claude.com/docs/en/mcp |
| Cursor → Grok Build | `cursor.com/docs/mcp` now 308-redirects to `docs.grok.com/build/agents-window/mcp`. Press coverage: SpaceX completed the Anysphere (Cursor) acquisition on 2026-08-14 and folded Cursor into "Grok Build". Paths unchanged: project `.cursor/mcp.json`, global `~/.cursor/mcp.json`, key `mcpServers`; interpolation `${env:NAME}`, `${userHome}`, `${workspaceFolder}`, `${workspaceFolderBasename}`, `${pathSeparator}` in `command`, `args`, `env`, `url`, `headers`, `auth`; stdio `type` required; `envFile` stdio only | CHANGED (product name and docs host) | † https://docs.grok.com/build/agents-window/mcp ; † https://thenextweb.com/news/spacex-cursor-acquisition-official-60-billion |
| Cursor → Grok Build | "Project wins on a name clash" is not stated in the current docs | PENDING VERIFICATION | † same |
| Grok Build TUI | Configures servers in `[mcp_servers]` in a `config.toml` and reads `.cursor/mcp.json` for compatibility; the `config.toml` path is not stated | ADDED / path PENDING VERIFICATION | † same |
| VS Code / Copilot | `.vscode/mcp.json` and profile `mcp.json` (keys `servers`, `inputs`, `sandbox`; `type` required; `${input:…}`, `${env:NAME}`) are the **deprecated "Local harness" format, to be removed February 2027**. New native destinations: `$COPILOT_HOME/mcp-config.json` (fallback `~/.copilot/mcp-config.json`) and workspace-root `.mcp.json`, both key `mcpServers`, env syntax `${NAME}` / `${NAME:-default}` | CHANGED | https://code.visualstudio.com/docs/agents/reference/mcp-configuration |
| VS Code | Profile `mcp.json` file path, Dev Containers `customizations.vscode.mcp` | PENDING VERIFICATION | same |
| VS Code | Auto-discovers Cursor, Claude Desktop, Windsurf (`~/.codeium/windsurf/mcp_config.json`) and Copilot CLI configs (Cursor/Claude Desktop discovery off by default) | ADDED | same |
| OpenAI Codex | User `~/.codex/config.toml`; project `.codex/config.toml` (only for trusted projects); tables `[mcp_servers.<name>]`, `[mcp_servers.<name>.env]`; fields include `command`, `args`, `env`, `env_vars`, `url`, `bearer_token_env_var`, `http_headers`, `env_http_headers`, `enabled`, `enabled_tools`, `disabled_tools`, `default_tools_approval_mode`. Docs moved to `learn.chatgpt.com` | OK (verified; docs host CHANGED) | https://learn.chatgpt.com/docs/extend/mcp?surface=cli ; https://learn.chatgpt.com/docs/config-file/config-reference |
| Gemini CLI | `~/.gemini/settings.json`, project `.gemini/settings.json`, key `mcpServers`; fields `command`/`url`/`httpUrl`, `env`, `headers`, `trust`, `includeTools`, `excludeTools`; env `$VAR`, `${VAR}`, `%VAR%`. **Gemini CLI was replaced by Antigravity CLI on 2026-06-18** (site banner). Keep as a legacy surface | CHANGED | https://geminicli.com/docs/tools/mcp-server/ ; † https://geminicli.com/ |
| Antigravity CLI | Global `~/.gemini/config/mcp_config.json`; workspace `<workspace>/.agents/mcp_config.json`; key `mcpServers`; stdio `command`/`args`/`env`, remote `serverUrl`; legacy SSE, `httpUrl`, `sseUrl` not supported | ADDED | † https://antigravity.google/docs/mcp |
| Zed | Key `context_servers` (`command`, `args`, `env`; remote `url`, `headers`). File paths `~/.config/zed/settings.json` and `.zed/settings.json` not stated on the page | Key OK / paths PENDING VERIFICATION | https://zed.dev/docs/ai/mcp |
| Windsurf → Devin Desktop | `docs.windsurf.com/windsurf/cascade/mcp` 307-redirects to `docs.devin.ai/desktop/cascade/mcp`. New paths: project `.devin/mcp_config.json`, local override `.devin/mcp_config.local.json`, user `~/.config/devin/mcp_config.json`. Legacy `~/.codeium/windsurf/mcp_config.json` attested only via the VS Code discovery table. Key name and interpolation not stated | CHANGED / key PENDING VERIFICATION | https://docs.devin.ai/desktop/cascade/mcp |
| Kiro | Workspace `.kiro/settings/mcp.json`, user `~/.kiro/settings/mcp.json`, merged with workspace precedence; key `mcpServers`; `${VAR}` expanded only if approved; fields include `disabled`, `autoApprove`, `disabledTools` | ADDED | https://kiro.dev/docs/mcp/configuration/ |
| Cline | CLI `~/.cline/data/settings/cline_mcp_settings.json` (override `CLINE_MCP_SETTINGS_PATH`); key `mcpServers`; `autoApprove`, `disabled`; IDE path not given | ADDED | https://docs.cline.bot/mcp/configuring-mcp-servers |
| MCP spec | Current revision **2026-07-28** confirmed: stateless, `initialize` handshake removed, sessions and `Mcp-Session-Id` removed, `server/discover` added, Roots/Sampling/Logging deprecated (SEP-2577), deprecated features kept ≥ 12 months | OK | https://modelcontextprotocol.io/specification/versioning ; https://modelcontextprotocol.io/specification/2026-07-28/changelog |

### A.2 Agent frameworks (§5.2)

Versions below come from registries; PyPI JSON responses were truncated in Phase 0, so Python versions are PENDING VERIFICATION and must be re-read when Phase 3 writes `frameworks.yaml`. Import paths come from official docs.

| Framework | Finding | Status | Source |
|---|---|---|---|
| Microsoft Agent Framework (Python) | Package `agent-framework`; 1.0.0 uploaded 2026-04-02 (consistent with "1.0 GA April 2026"; docs do not state a GA date); `from agent_framework import Agent` (spec's "ChatAgent" not seen); docs call it the "direct successor" to Semantic Kernel and AutoGen | OK / version PENDING VERIFICATION | † https://pypi.org/pypi/agent-framework/json ; † https://learn.microsoft.com/en-us/agent-framework/overview/ |
| Microsoft Agent Framework (.NET) | `Microsoft.Agents.AI` 1.28.0, `Microsoft.Agents.AI.OpenAI` 1.28.0 | OK | † https://api.nuget.org/v3-flatcontainer/microsoft.agents.ai/index.json |
| AutoGen | **Repository archived 2026-11-20**, read-only, no bug or security fixes; "New users should start with Microsoft Agent Framework". Spec said "maintenance mode" | CHANGED | † https://github.com/microsoft/autogen |
| Semantic Kernel | README: "Semantic Kernel is now Microsoft Agent Framework!"; not archived; `Microsoft.SemanticKernel` 1.83.0 on NuGet | CHANGED (superseded) | † https://github.com/microsoft/semantic-kernel ; † https://api.nuget.org/v3-flatcontainer/microsoft.semantickernel/index.json |
| LangGraph / LangChain (Python) | Docs moved to docs.langchain.com; documented agent path is `from langchain.agents import create_agent` (`model=`, `tools=`, `system_prompt=`); `create_react_agent` not mentioned on that page | CHANGED (primary entry point) | † https://docs.langchain.com/oss/python/langchain/agents |
| CrewAI | `from crewai import Agent`; `role`, `goal`, `backstory` required; `tools=`, `llm=` | OK | † https://docs.crewai.com/en/concepts/agents |
| OpenAI Agents SDK (Python) | Package `openai-agents`, import `agents`: `Agent`, `Runner`; tools via `@function_tool` / `@tool` | OK | † https://openai.github.io/openai-agents-python/tools/ |
| Anthropic SDK | `anthropic` `messages.create(..., tools=...)` | OK | † https://pypi.org/project/anthropic/ |
| LlamaIndex | `from llama_index.core.agent.workflow import FunctionAgent` (also `AgentWorkflow`, `ReActAgent`) | OK | † https://developers.llamaindex.ai/python/framework/ |
| Google ADK (Python) | ADK 2.0; `from google.adk import Agent` / `google.adk.agents` | OK | † https://adk.dev/ |
| Claude Agent SDK (Python) | `claude-agent-sdk`: `query`, `ClaudeAgentOptions`, `ClaudeSDKClient`, `@tool`, `create_sdk_mcp_server` | OK | † https://code.claude.com/docs/en/agent-sdk/python |
| Also found (Python) | `pydantic-ai` (`Agent`, `@agent.tool`), `smolagents` (`CodeAgent`), `strands-agents` (`from strands import Agent, tool`) | ADDED (README-level) | † PyPI project pages |
| OpenAI Agents SDK (JS) | `@openai/agents` 0.23.1 | OK / API PENDING VERIFICATION | † https://registry.npmjs.org/@openai/agents/latest |
| LangGraph.js | `@langchain/langgraph` 1.7.7 (`./prebuilt` export); `langchain` 1.6.10 | OK / API PENDING VERIFICATION | † https://registry.npmjs.org/@langchain/langgraph/latest |
| MCP TS SDK (tool provider, not an agent detector: ADR-0002 D2) | `@modelcontextprotocol/sdk` 1.32.2 | OK / API PENDING VERIFICATION | † https://registry.npmjs.org/@modelcontextprotocol/sdk/latest |
| Anthropic SDK (JS) | `@anthropic-ai/sdk` 1.17.0 | OK | † registry.npmjs.org |
| Vercel AI SDK | `ai` 7.1.1 (Node ≥ 22) | OK / API PENDING VERIFICATION | † registry.npmjs.org |
| Mastra | `@mastra/core` 1.87.0 (exports `./agent`, `./tools`) | OK / API PENDING VERIFICATION | † registry.npmjs.org |
| Claude Agent SDK (TS) | `@anthropic-ai/claude-agent-sdk` 0.3.337 | ADDED | † registry.npmjs.org |
| Google ADK (TS) | `@google/adk` 2.5.0; `LlmAgent` | ADDED | † registry.npmjs.org ; † https://adk.dev/ |
| Google ADK (Go) | Module now `google.golang.org/adk/v2`; `agent/llmagent.New(llmagent.Config{…, Tools: …})`; `tool/functiontool` | OK (module path CHANGED to v2) | † https://pkg.go.dev/google.golang.org/adk ; † https://adk.dev/ |
| langchaingo | `github.com/tmc/langchaingo/agents`: `NewExecutor`, `NewOneShotAgent`, `NewConversationalAgent`, `NewOpenAIFunctionsAgent` | OK | † https://pkg.go.dev/github.com/tmc/langchaingo/agents |
| mcp-go (tool provider, not an agent detector: ADR-0002 D2) | `github.com/mark3labs/mcp-go` (v2 exists): `server.NewMCPServer`, `AddTool` | OK | † https://pkg.go.dev/github.com/mark3labs/mcp-go/server |
| Official Go MCP SDK (tool provider, not an agent detector: ADR-0002 D2) | `github.com/modelcontextprotocol/go-sdk/mcp`: `NewServer`, `AddTool` | OK | † https://pkg.go.dev/github.com/modelcontextprotocol/go-sdk/mcp |
| Go provider SDKs | `openai-go` latest major is v4 (current tool API PENDING VERIFICATION); `anthropic-sdk-go` page failed to load | PENDING VERIFICATION | † pkg.go.dev |
| LangChain4j | Maven search timed out | PENDING VERIFICATION | — |
| Spring AI | `org.springframework.ai`; `@Tool`, `@ToolParam`; `ChatClient…tools(...)`, `defaultTools(...)`; MCP `@McpTool`; docs show 2.1.0 current | OK | † https://docs.spring.io/spring-ai/reference/api/tools.html |
| Google ADK (Java) | `com.google.adk:google-adk`; `LlmAgent.builder()…tools(...).build()` | OK / version PENDING VERIFICATION | † https://adk.dev/ |
| MCP C# SDK (tool provider, not an agent detector: ADR-0002 D2) | `ModelContextProtocol` 2.4.1 | ADDED / attribute API PENDING VERIFICATION | † https://api.nuget.org/v3-flatcontainer/modelcontextprotocol/index.json |

### A.3 CI workflows (§5.3)

| Item | Finding | Status | Source |
|---|---|---|---|
| `anthropics/claude-code-action@v1` | Inputs `anthropic_api_key`, `claude_code_oauth_token`; `use_bedrock`, `use_vertex`, `use_foundry`; federation example needs `id-token: write` | ADDED | † https://github.com/anthropics/claude-code-action |
| `openai/codex-action@v1` | v1.14 tag (2026-11-16); input `openai-api-key`; README job `contents: read` | ADDED | † https://github.com/openai/codex-action |
| `google-github-actions/run-gemini-cli` | v0.1.22; inputs `gemini_api_key`, `google_api_key` (+`use_vertex_ai`), WIF inputs. Wraps the now-replaced Gemini CLI | ADDED | † https://github.com/google-github-actions/run-gemini-cli |
| `actions/ai-inference` | v3 is Copilot-only (GitHub Models support removed); single inference call, so not an agent on its own (ADR-0002) | ADDED | † https://github.com/actions/ai-inference |
| Copilot coding agent | Configured by `.github/workflows/copilot-setup-steps.yml` with a single job `copilot-setup-steps` | ADDED | † https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/customize-the-agent-environment |

### A.4 Kubernetes (§5.4)

No vendor facts to re-verify; the signals (image, env, args, ServiceAccount, RBAC, NetworkPolicy, secret refs) are standard Kubernetes API objects. Agent-runtime image names will be sourced per entry in Phase 3.

### A.5 IaC for managed agent services (§5.5)

| Resource | Finding | Status | Source |
|---|---|---|---|
| `aws_bedrockagent_agent` | Exists; `agent_name`, `agent_resource_role_arn`, `foundation_model`; tools live on action groups | OK | https://github.com/hashicorp/terraform-provider-aws/blob/main/website/docs/r/bedrockagent_agent.html.markdown |
| `aws_bedrockagent_agent_action_group`, `aws_bedrockagent_agent_alias` | Exist; action group holds `action_group_executor`, `api_schema`, `function_schema` | OK | same repo, `r/` docs |
| `aws_bedrockagentcore_agent_runtime`, `_gateway`, `_memory` | Exist; runtime `protocol_configuration.server_protocol` ∈ `HTTP`, `MCP`, `A2A`, `AGUI`; `role_arn` | OK | same repo |
| `aws_bedrockagentcore_gateway_target`, `_browser`, `_code_interpreter`, `_agent_runtime_endpoint`, `_workload_identity` | Exist | ADDED | same repo |
| `google_vertex_ai_reasoning_engine` | Exists; `spec.agent_framework`, `spec.class_methods`, `spec.service_account`, `deployment_spec.secret_env`; Google now names the product "Gemini Enterprise Agent Platform" / "Agent Runtime"; resource name unchanged | OK | https://github.com/hashicorp/terraform-provider-google/blob/main/website/docs/r/vertex_ai_reasoning_engine.html.markdown ; https://docs.cloud.google.com/vertex-ai/generative-ai/docs/agent-engine/overview |
| Azure (Microsoft Foundry agents) | No `azurerm` agent resource found (listing truncated, so negative is partial). `azurerm_cognitive_account` (`kind = "AIServices"`, `network_injection.scenario = "agent"`) and `azapi` `Microsoft.CognitiveServices/accounts/projects` (with `toolControls`) exist; no ARM/azapi type for individual agents found; agents are created via SDK/REST/`azd` (data plane). Decision: treat Foundry accounts/projects as *agent platform* evidence, not as agents | CHANGED (spec asked which; answer: neither has an agent resource) | https://learn.microsoft.com/en-us/azure/foundry/agents/overview ; https://learn.microsoft.com/en-us/azure/templates/microsoft.cognitiveservices/accounts/projects |

### A.6 Runtime endpoints (§5.6)

| Provider | Host | Status | Source |
|---|---|---|---|
| OpenAI | `api.openai.com` | OK (docs moved to developers.openai.com) | † https://developers.openai.com/api/reference/overview |
| Anthropic | `api.anthropic.com` | OK | † https://platform.claude.com/docs/en/api/overview |
| Google Gemini API | `generativelanguage.googleapis.com` | OK (docs at aistudio.google.com) | † https://aistudio.google.com/api-reference |
| AWS Bedrock | `bedrock-runtime.{region}.amazonaws.com`, `bedrock-agent-runtime.{region}…`, `bedrock-agent.{region}…`, `bedrock.{region}…` | OK | † https://docs.aws.amazon.com/general/latest/gr/bedrock.html |
| Azure OpenAI | `{resource}.openai.azure.com` | OK | † https://learn.microsoft.com/en-us/azure/ai-foundry/openai/reference |
| Groq | `api.groq.com` (`/openai/v1`) | OK | † https://console.groq.com/docs/api-reference |
| xAI | `api.x.ai` (docs now at docs.grok.com) | OK | † https://docs.grok.com/docs/api-reference |
| OpenRouter | `openrouter.ai` (`/api/v1`) | OK | † https://openrouter.ai/docs/api-reference/overview |
| Vertex AI, AgentCore (`bedrock-agentcore.{region}…`), Foundry (`*.services.ai.azure.com`), Mistral, DeepSeek, Cohere, Together, Fireworks, Perplexity | not confirmed from a primary doc in Phase 0 | PENDING VERIFICATION | — |

**Re-verified for Phase 10, 2026-12-15 (ADR-0033 O4).** Each host was read from the vendor's own page on that date. These rows supersede the PENDING row above for the providers they name; AgentCore remains PENDING.

| Provider or operator | Class | Host or pattern | Source (accessed 2026-12-15) |
|---|---|---|---|
| OpenAI | llm | `api.openai.com` | https://developers.openai.com/api/reference/overview |
| Anthropic | llm | `api.anthropic.com` | https://platform.claude.com/docs/en/api/overview |
| Google Gemini API | llm | `generativelanguage.googleapis.com` | https://aistudio.google.com/api-reference |
| Google Vertex AI | llm | `aiplatform.googleapis.com`, `{region}-aiplatform.googleapis.com` | https://docs.cloud.google.com/vertex-ai/docs/reference/rest |
| AWS Bedrock | llm | `bedrock-runtime.{region}.amazonaws.com`, `bedrock-runtime-fips.{region}.amazonaws.com` | https://docs.aws.amazon.com/general/latest/gr/bedrock.html |
| Azure OpenAI | llm | `{resource}.openai.azure.com` | https://learn.microsoft.com/en-us/azure/ai-foundry/openai/reference |
| Microsoft Foundry Models | llm | `{resource}.services.ai.azure.com` | https://learn.microsoft.com/en-us/azure/ai-foundry/model-inference/concepts/endpoints |
| Mistral | llm | `api.mistral.ai` | https://docs.mistral.ai/api/endpoint/chat |
| Groq | llm | `api.groq.com` | https://console.groq.com/docs/api-reference |
| xAI | llm | `api.x.ai` | https://docs.grok.com/docs/api-reference |
| OpenRouter | llm | `openrouter.ai` | https://openrouter.ai/docs/api-reference/overview |
| DeepSeek | llm | `api.deepseek.com` | https://api-docs.deepseek.com/ |
| Cohere | llm | `api.cohere.com` | https://docs.cohere.com/reference/chat |
| Together AI | llm | `api.together.ai`, `api-inference.together.ai` | https://docs.together.ai/reference/chat-completions-1 |
| Fireworks AI | llm | `api.fireworks.ai` | https://docs.fireworks.ai/api-reference/post-chatcompletions |
| Perplexity | llm | `api.perplexity.ai` | https://docs.perplexity.ai/api-reference/chat-completions-post |
| Cerebras | llm | `api.cerebras.ai` | https://inference-docs.cerebras.ai/api-reference/chat-completions |
| Hugging Face Inference Providers | llm | `router.huggingface.co` | https://huggingface.co/docs/inference-providers/index |
| Replicate | llm | `api.replicate.com` | https://replicate.com/docs/reference/http |
| DeepInfra | llm | `api.deepinfra.com` | https://docs.deepinfra.com/chat/overview |
| NVIDIA NIM | llm | `integrate.api.nvidia.com` | https://docs.api.nvidia.com/nim/reference/llm-apis |
| SambaNova | llm | `api.sambanova.ai` | https://docs.sambanova.ai/docs/en/get-started/api-keys-urls.md |
| Moonshot AI (Kimi) | llm | `api.moonshot.ai` | https://platform.kimi.ai/docs/api/chat |
| Z.ai | llm | `api.z.ai` | https://docs.z.ai/api-reference/introduction |
| Alibaba Cloud Model Studio | llm | `dashscope.aliyuncs.com`, `dashscope-intl.aliyuncs.com`, `cn-hongkong.dashscope.aliyuncs.com`, `{workspace}.{region}.maas.aliyuncs.com` | https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope |
| MiniMax | llm | `api.minimax.io` | https://platform.minimax.io/docs/api-reference/text-openai-api |
| AI21 Labs | llm | `api.ai21.com` | https://docs.ai21.com/reference/jamba-1-6-api-ref |
| Vercel AI Gateway | llm | `ai-gateway.vercel.sh` | https://vercel.com/docs/ai-gateway |
| Nebius Token Factory | llm | `api.tokenfactory.nebius.com` | https://docs.tokenfactory.nebius.com/ |
| Novita AI | llm | `api.novita.ai` | https://docs.novita.ai/guides/llm-api |
| Hyperbolic | llm | `api.hyperbolic.ai` | https://hyperbolic.ai/docs/inference/overview.md |
| Linear | mcp | `mcp.linear.app` | https://linear.app/docs/mcp |
| Notion | mcp | `mcp.notion.com` | https://developers.notion.com/guides/mcp/get-started-with-mcp |
| Atlassian | mcp | `mcp.atlassian.com` | https://support.atlassian.com/rovo/docs/getting-started-with-the-atlassian-remote-mcp-server/ |
| Asana | mcp | `mcp.asana.com` | https://developers.asana.com/docs/using-asanas-mcp-server |
| Sentry | mcp | `mcp.sentry.dev` | https://mcp.sentry.dev/ (redirected from https://docs.sentry.io/product/sentry-mcp/) |
| Stripe | mcp | `mcp.stripe.com` | https://docs.stripe.com/mcp |
| PayPal | mcp | `mcp.paypal.com`, `mcp.sandbox.paypal.com` | https://developer.paypal.com/tools/mcp-server/ |
| Square | mcp | `mcp.squareup.com` | https://developer.squareup.com/docs/mcp |
| Cloudflare | mcp | `mcp.cloudflare.com`, `{product}.mcp.cloudflare.com` | https://developers.cloudflare.com/agents/model-context-protocol/mcp-servers-for-cloudflare/ |
| Vercel | mcp | `mcp.vercel.com` | https://vercel.com/docs/mcp/vercel-mcp |
| Intercom | mcp | `mcp.intercom.com`, `mcp.eu.intercom.com` | https://developers.intercom.com/docs/guides/mcp |
| Box | mcp | `mcp.box.com` | https://developer.box.com/guides/box-mcp/remote/ |
| Figma | mcp | `mcp.figma.com` | https://help.figma.com/hc/en-us/articles/32132100833559-Guide-to-the-Dev-Mode-MCP-Server |
| HubSpot | mcp | `mcp.hubspot.com` | https://developers.hubspot.com/mcp |
| Supabase | mcp | `mcp.supabase.com` | https://supabase.com/docs/guides/getting-started/mcp |
| Neon | mcp | `mcp.neon.tech` | https://neon.com/docs/ai/neon-mcp-server |
| Context7 (Upstash) | mcp | `mcp.context7.com` | https://github.com/upstash/context7 |
| DeepWiki (Cognition) | mcp | `mcp.deepwiki.com` | https://docs.devin.ai/work-with-devin/deepwiki-mcp |
| Exa | mcp | `mcp.exa.ai` | https://docs.exa.ai/reference/exa-mcp |
| Prisma | mcp | `mcp.prisma.io` | https://www.prisma.io/docs/postgres/integrations/mcp-server |
| Make | mcp | `mcp.make.com` | https://developers.make.com/mcp-server |
| Postman | mcp | `mcp.postman.com`, `mcp.eu.postman.com` | https://learning.postman.com/docs/reference/postman-api/postman-mcp-server/postman-mcp-remote-server/ |
| Wix | mcp | `mcp.wix.com` | https://dev.wix.com/docs/sdk/articles/use-the-wix-mcp/about-the-wix-mcp |

**Not listed, with the reason (ADR-0033 O4):**
- **Shared hosts:** a documented remote MCP URL on a host that also serves the vendor's site or other APIs. These are `huggingface.co/mcp`, `developers.webflow.com/_mcp/server`, `api.githubcopilot.com/mcp/` and `agents.cloudflare.com/mcp`.
- **A retired service:** GitHub Models was retired on 2026-07-30, according to https://docs.github.com/en/rest/models/inference.
- **No remote URL documented:**
  - monday.com and Canva document only local servers.
  - Zapier's page names no endpoint.
- **Sources that could not be read:**
  - Semgrep's MCP page returned HTTP 405.
  - The `docs.mcp.cloudflare.com` root returned 404. The Cloudflare product hosts are covered by the developer page above.

### A.7 Well-known and DNS discovery (§5.7)

| Item | Finding | Status | Source |
|---|---|---|---|
| A2A Agent Card | `/.well-known/agent-card.json`; renamed from `agent.json` in A2A 0.3.0 (2025-07-30, #841). A2A latest released version is now **1.0.0** | OK (version ADDED) | https://a2a-protocol.org/latest/specification/ ; † https://github.com/a2aproject/A2A/blob/main/CHANGELOG.md |
| MCP Server Cards (SEP-2127) | **Corrected by ADR-0034 (2026-12-18): the extension's own repository says Experimental, and no `.well-known` card path is recommended.** **SEP-2127 Final; extension classified Beta**, not stable (SEP merged 2026-10-06, Extensions Track). **Beta classification source: third-party report, eseospace.com "MCP Server Cards (SEP-2127)", 2026-11-02. To be confirmed against the `experimental-ext-server-card` extension repo before Phase 10 writes the policy entry** (PENDING VERIFICATION for the classification). Spec said "experimental, path not settled". Policy entries carry `status: beta` once confirmed. Final text: cards may live at any unreserved URI, with `<streamable-http-url>/server-card` the recommended location; AI Catalog at `/.well-known/ai-catalog.json`. Normative discovery details live in the `experimental-ext-server-card` repo (not fetched) | CHANGED | https://modelcontextprotocol.io/seps/2127-mcp-server-cards.md ; https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2127 |
| `draft-serra-mcp-discovery-uri` | Expired individual draft, latest -04 (2026-03-26); proposed `mcp:` URI scheme, `/.well-known/mcp-server` and DNS TXT records | OK | https://datatracker.ietf.org/doc/draft-serra-mcp-discovery-uri/ |
| Newer DNS discovery drafts | Active: `draft-morrison-mcp-dns-discovery-11` (2026-12-02); `draft-seethiraju-dawn-dan-01` (DNS-based agent naming, 2026-10-30); others under the DAWN effort. All individual drafts: still experimental, flag-gated, roadmap | ADDED | https://datatracker.ietf.org/doc/search?name=mcp&activedrafts=on ; https://datatracker.ietf.org/doc/search?name=agent+discovery&activedrafts=on |

### A.8 Report formats

| Item | Finding | Status | Source |
|---|---|---|---|
| CycloneDX | 1.7 current, released 2025-10-21; ECMA-424 listed as published 2025-12-10 (edition number not shown) | OK | † https://cyclonedx.org/specification/overview/ |

### A.9 Bill and context facts (§1)

Recorded in detail in `docs/bill-alignment.md`. Summary of corrections:

- Bill status: cite the govinfo IH text; **latest known action: referred to committees, 2026-09-14**. congress.gov returned HTTP 403, so the operator confirms the current status by hand before release (`docs/release-checklist.md`).
- The spec's "§2(a)(2)–(3) open, vendor-agnostic" is really §2(a)(3)(A)–(C); §2(a)(2) is "AI agent discovery as a component of cybersecurity". CHANGED.
- §2(b) has more structure than the spec summarises: (b)(2) contract elements for AI agents, (b)(3) for information systems AI agents interact with, (b)(4) saving provision, (b)(5) OMB guidance within 180 days. ADDED.
- Incident: described everywhere as **a multi-day intrusion** ([Hugging Face technical timeline](https://huggingface.co/blog/agent-intrusion-technical-timeline), published 2026-07-27), with no duration figure, because the source's own duration statements disagree. It reports "~17,600 attacker actions". OpenAI's post names GPT-5.6 Sol and a pre-release internal model, and has updates dated 2026-07-28, 2026-07-29 and 2026-08-26. CHANGED.
- S. 5051: confirmed introduced 2026-07-21 (title: "Artificial Intelligence Access, Gatekeeper Exchange, and Nondiscriminatory Transfer Act of 2026"). OK.
- AI Kill Switch Act: confirmed introduced 2026-07-23 by Reps. Lieu and Moran; bill number not found. OK.
- Ranking-member letter: dated **late October 2026** (sources disagree on the exact day); asks for a full accounting by 2026-11-11 plus 48h / 24h notification. CHANGED.
- NDAA Amendment #219 (GOTTHE_219, Rules Committee Print 119-33, June 2026) exists; adoption not confirmed. OK ("offered").
- Gottheimer press release dated 2026-09-09 confirmed; supporters as listed. A Palo Alto Networks quote in it uses the name "AI Agent Standardization and Security Act". ADDED.

### A.10 Framework APIs re-read for Phase 2 fixture authoring (access date 2026-12-06)

Dev fixtures and synthetic-holdout templates use only APIs confirmed here or in A.2. This updates A.2 entries that were PENDING VERIFICATION for their API shape.

| Framework | Finding | Status | Source |
|---|---|---|---|
| OpenAI Agents SDK (JS) | `import { Agent, run, tool } from '@openai/agents'`; `tool({ name, description, parameters: z.object(...), execute })`; `new Agent({ name, instructions, model, tools })`; `await run(agent, input)` | API OK (was PENDING) | https://openai.github.io/openai-agents-js/ ; https://openai.github.io/openai-agents-js/guides/tools/ |
| LangChain JS | `import { createAgent, tool } from "langchain"`; `tool(fn, { name, description, schema })`; `createAgent({ model: "provider:model", tools, systemPrompt })`; `agent.invoke({ messages })` | ADDED | https://docs.langchain.com/oss/javascript/langchain/agents |
| LangGraph.js | Overview no longer mentions `createReactAgent` / `@langchain/langgraph/prebuilt`; points to LangChain `createAgent` | `createReactAgent` status PENDING VERIFICATION (not used in fixtures) | https://docs.langchain.com/oss/javascript/langgraph/overview |
| Vercel AI SDK | `import { ToolLoopAgent, tool, generateText, isStepCount } from 'ai'`; `tool({ description, inputSchema, execute })`; `new ToolLoopAgent({ model, tools })` + `.generate({ prompt })`; `generateText({ model, tools, stopWhen: isStepCount(n), prompt })` | API OK (was PENDING) | https://ai-sdk.dev/docs/agents/overview ; https://ai-sdk.dev/docs/foundations/tools |
| Mastra | `import { Agent } from '@mastra/core/agent'`; `import { createTool } from '@mastra/core/tools'`; `new Agent({ id, name, instructions, model: 'provider/model', tools: { ... } })`; `agent.generate(...)` | API OK (was PENDING) | https://mastra.ai/docs/agents/overview |
| Anthropic SDK (TS) | `client.messages.create({ model, max_tokens, tools, messages })`; loop on `tool_use` blocks, reply with `tool_result` | OK | https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview |
| LangChain4j | `@Tool` methods; `AiServices.builder(X.class).chatModel(model).tools(new T()).build()`; builder method is `chatModel` (not `chatLanguageModel`); `@Tool` package `dev.langchain4j.agent.tool` seen only in summary text | API OK (was PENDING); package PENDING VERIFICATION | https://docs.langchain4j.dev/tutorials/tools ; https://docs.langchain4j.dev/tutorials/ai-services |
| Microsoft Agent Framework (.NET) | `using Microsoft.Agents.AI;` `AIAgent agent = <client>.AsAIAgent(model:, instructions:, name:, tools: [AIFunctionFactory.Create(Fn)])`; `await agent.RunAsync(...)` | API OK | https://learn.microsoft.com/en-us/agent-framework/overview/ ; https://learn.microsoft.com/en-us/agent-framework/agents/tools/ |
| Semantic Kernel (C#) | `Kernel.CreateBuilder()`, `AddAzureOpenAIChatCompletion(...)`, `[KernelFunction("name")]`, `Plugins.AddFromType<T>()`, `FunctionChoiceBehavior.Auto()`; `ChatCompletionAgent { Name, Instructions, Kernel }` | OK | https://learn.microsoft.com/en-us/semantic-kernel/concepts/ai-services/chat-completion/function-calling/ ; https://learn.microsoft.com/en-us/semantic-kernel/frameworks/agent/agent-types/chat-completion-agent |
| Anthropic SDK (Go) | Module `github.com/anthropics/anthropic-sdk-go/v2`; `anthropic.NewClient(...)`; `client.Messages.New(ctx, anthropic.MessageNewParams{...})`; README has no tool-use example | module CHANGED (v2); tool fields PENDING VERIFICATION (not used in fixtures) | https://github.com/anthropics/anthropic-sdk-go |
| OpenAI SDK (Go) | Module `github.com/openai/openai-go/v4`; README tool example uses the Responses API: `Tools: []responses.ToolUnionParam{{OfFunction: &responses.FunctionToolParam{...}}}`, `item.Type == "function_call"`, `responses.ResponseInputItemFunctionCallOutputParam` | CHANGED (v4, Responses API) | https://github.com/openai/openai-go |
| Google ADK (Go) | `llmagent.New(llmagent.Config{Name, Description, Model, Instruction, Tools})`; `functiontool.New(functiontool.Config{Name, Description}, handler)` with `handler(ctx agent.Context, args T) (R, error)`; pkg.go.dev shows v2.9.0 | OK | https://pkg.go.dev/google.golang.org/adk/v2/agent/llmagent ; https://pkg.go.dev/google.golang.org/adk/v2/tool/functiontool |
