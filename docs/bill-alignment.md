# Bill alignment: H.R. 10362 (119th), as introduced

ORTHRUS is **aligned with** controls described in H.R. 10362 (119th), as introduced (the "Stop Rogue AI Act"). The bill is not law, it lapses when the 119th Congress ends on 2027-01-03 unless reintroduced, and no NIST standard under it exists. Nothing here is a legal opinion.

Status: complete for Phase 12 (ADR-0036 O7). Section references re-read from the IH text on 2026-12-05. Every row shows "Partial" or "Not addressed". The Evidence column of each "Partial" row names test files or directories; `tests/meta/test_bill_alignment.py` checks that each one exists and holds tests, and the whole suite shows they pass. A "Not addressed" row names no test.

## 1. Bill facts (re-verified 2026-12-05)

| Fact | Value | Source |
|---|---|---|
| Short title | "Stop Rogue AI Act" (§1) | govinfo IH XML |
| Long title | "To provide for certain artificial intelligence agent discovery and security standards, and for other purposes." | govinfo IH XML |
| Sponsor / cosponsor | Rep. Josh Gottheimer (D-NJ-5); Rep. Mike Lawler (R-NY-17). The IH text names both; party and district from the sponsor's press release and the spec, since congress.gov returned 403 | govinfo IH XML; Gottheimer press release |
| Introduced | 2026-09-14 (IH action date); press release dated 2026-09-09 | govinfo IH XML; press release |
| Referred to | Science, Space, and Technology (primary); Oversight and Government Reform | govinfo IH XML |
| Latest known action | Referred to committees, 2026-09-14. congress.gov returned HTTP 403 on 2026-12-05; the operator confirms current status by hand before release (`docs/release-checklist.md`) | govinfo IH XML |

Sources:
- https://www.govinfo.gov/bulkdata/BILLS/119/2/hr/BILLS-119hr10362ih.xml (accessed 2026-12-05)
- https://www.govinfo.gov/content/pkg/BILLS-119hr10362ih/pdf/BILLS-119hr10362ih.pdf (citation form)
- https://gottheimer.house.gov/posts/release-gottheimer-introduces-bipartisan-bill-to-stop-rogue-ai-agents-and-keep-people-in-control (accessed 2026-12-06)

## 2. Section map (IH text)

| Citation | Content (our words) |
|---|---|
| §2(a)(1) | Within 1 year of enactment and annually: NIST Director, with the NTIA Assistant Secretary, publishes standards, guidelines and best practices so organisations can: |
| §2(a)(1)(A) | continuously discover, inventory, verify and keep organisational control over all AI agents in their systems |
| §2(a)(1)(B) | keep organisational control over agents they deploy |
| §2(a)(1)(C) | integrate discovery into cybersecurity and risk management, consistent with defence-in-depth |
| §2(a)(1)(D) | apply the same discovery and verification controls to internal, vendor-acquired and externally operated agents |
| §2(a)(1)(E) | evaluate agent security, safety, correctness and reliability before deployment and continuously after |
| §2(a)(1)(F) | monitor at runtime and, where appropriate, detect and intercept inline: prompt injection, data exfiltration, anomalous tool invocation, behavioural drift |
| §2(a)(1)(G) | implement cryptographically verifiable provenance identifying the entity responsible for creating or operating an agent |
| §2(a)(1)(H) | generate and retain tamper-evident, standardised logs of material agent actions, portable and accessible to deploying organisations and authorised relying parties |
| §2(a)(2) | treat AI agent discovery as a necessary component of cybersecurity in NIST frameworks, profiles and references |
| §2(a)(3)(A) | promote existing internet infrastructure and identity-based discovery, including DNS-based approaches and cryptographically verifiable agent identity and registry frameworks |
| §2(a)(3)(B) | globally interoperable, distributed standards not dependent on proprietary or platform-specific registries |
| §2(a)(3)(C) | multistakeholder engagement |
| §2(a)(4)(A) | organisations keep a continuous, machine-readable inventory of all agents with standardised, vendor-agnostic naming |
| §2(a)(4)(B) | identity and trust verification that is independent and cryptographically verifiable at network and application layers |
| §2(a)(4)(C) | do not rely solely on self-attested or single-provider assertions of agent identity |
| §2(a)(5)(A)–(E) | fold into NIST frameworks; avoid duplication; NCCoE demonstration projects; NTIA outreach; CISA coordination for federal civilian guidance and BODs |
| §2(b)(1) | FAR Council proposes revisions within 18 months of publication of the §2(a) standards, then annually |
| §2(b)(2)(A)–(F) | contracts for AI agents: inventory; cryptographic identity at network and application layers; agency-accessible discovery without contractor reliance; agency organisational control incl. allow/deny/constrain agent-to-agent and agent-to-system interactions; verifiable provenance; tamper-evident portable logs |
| §2(b)(3)(A)–(F) | contracts for information systems that agents interact with: inventory of interacting agents; cryptographic identity; cryptographic provenance; agency-accessible discovery; agency control over agent interactions; tamper-evident logs |
| §2(b)(4) | saving provision: contracts entered into before enactment are exempt |
| §2(b)(5) | OMB, with CISA, issues agency guidance within 180 days of the FAR proposal, then annually |
| §2(c)(1)–(7) | definitions: AI agent discovery; AI; AI model; AI agent (three conjunctive conditions); defence-in-depth; information system; organisational control (allow/deny/restrict data, actions, tools; revoke or change at any time) |

## 3. Alignment matrix

Status values: **Aligned** / **Partial** / **Not addressed**. No row is "Aligned": no NIST standard exists to align with in full, and each row lists what is missing.

| Bill citation | Control in our own words | ORTHRUS feature | Evidence (test file + command) | Status |
|---|---|---|---|---|
| §2(a)(1)(A), §2(a)(4)(A) | Continuous machine-readable inventory with vendor-agnostic naming | `orthrus scan` → `inventory.json`; stable `urn:orthrus:agent:` IDs (ADR-0001 O3); CycloneDX 1.7 export (ADR-0023); `orthrus diff` (ADR-0024); runtime discovery from allowlisted logs and `orthrus reconcile` (ADR-0033, ADR-0034) | `tests/discover/test_scan.py`, `tests/report/test_cyclonedx.py`, `tests/report/test_diff.py`, `tests/runtime/test_reconcile.py`: `uv run pytest tests/discover/test_scan.py tests/report tests/runtime/test_reconcile.py` | Partial: continuous only when the operator schedules it (for example the GitHub Action on each push); static discovery cannot see agents assembled at runtime |
| §2(a)(1)(D) | Same controls for internal, acquired and external agents | Every agent found, wherever it came from, gets the same inventory entry, manifest check, risk score and cut-off plan; runtime discovery reports sources that call external LLM and MCP APIs, including shadow agents no scan found (ADR-0034) | `tests/discover/test_scan.py`, `tests/runtime/test_reconcile.py`: `uv run pytest tests/discover/test_scan.py tests/runtime/test_reconcile.py` | Partial: the `origin` field is always `internal` for static findings, so acquired agents are not told apart; external agents are seen only through the logs the operator supplies |
| §2(a)(1)(G), §2(a)(4)(B)–(C) | Verifiable provenance and identity, not self-attested only | Signed manifests (ADR-0025): local Ed25519 keys, DSSE envelope around an in-toto Statement; `orthrus manifest verify` checks the signature against operator-trusted keys **and** re-scans to compare the declared config digests, tools and other observable fields with what is deployed (two independent signals) | `tests/identity/test_verify.py` (S4), `tests/identity/test_cli.py`: `uv run pytest tests/identity` | Partial: application-layer identity from code and config only; owner and permissions are reported as unobserved; Sigstore keyless and network-layer identity are not addressed |
| §2(a)(1)(H), §2(b)(2)(F), §2(b)(3)(F) | Tamper-evident, portable logs of material agent actions | `orthrus.tlog` hash chain and Ed25519-signed checkpoints (ADR-0028); `orthrus log append` sidecar; `orthrus log verify` reports the first failing index and class; `orthrus log export` with JSON Schemas and a standalone verifier (`docs/tlog-format.md`) | `tests/property/test_tlog_props.py` (S3), `tests/tlog/`: `uv run pytest tests/property/test_tlog_props.py tests/tlog` | Partial: entries after the last checkpoint are not protected unless checkpoints are published elsewhere; the log records what callers send it and does not observe agents itself |
| §2(a)(1)(B), §2(c)(7) | Organisational control: allow, deny, restrict, revoke | Risk score (ADR-0029, `docs/risk-model.md`); revocation playbooks (ADR-0030); `orthrus cutoff --plan/--apply/--revert` on allowlisted local MCP configuration, backed up and recorded in the tamper-evident log | `tests/property/test_risk_props.py` (S9), `tests/security/test_cutoff_allowlist.py` (S2), `tests/risk/`: `uv run pytest tests/property/test_risk_props.py tests/security/test_cutoff_allowlist.py tests/risk` | Partial: local cut-off covers MCP entries only; credentials, CI workflows, workloads and cloud resources are revoked by the operator from printed commands; no inline enforcement (ADR-0031) |
| §2(a)(1)(F) | Runtime monitoring, anomalous tool use | Runtime log ingestion, shadow-agent reconciliation (ADR-0033, ADR-0034), incident rules over the tamper-evident log and the incident report aid (ADR-0035). Detection only; no inline interception | `tests/runtime/`, `tests/incident/`: `uv run pytest tests/runtime tests/incident` | Partial: detection after the fact, from logs the operator supplies; anomalous tool use only against signed manifests and an operator allowlist; no inline interception |
| §2(a)(3)(A)–(B) | Open, vendor-neutral, DNS and identity-based discovery | Allowlisted well-known probing for A2A Agent Cards (ADR-0034); open JSON Schemas for every output (`schemas/`) | `tests/runtime/test_wellknown.py`, `tests/security/test_probe_allowlist.py`: `uv run pytest tests/runtime/test_wellknown.py tests/security/test_probe_allowlist.py` | Partial: Agent Cards only; the MCP Server Card and AI Catalog conventions are experimental, and DNS-based discovery waits for a standard |
| §2(a)(1)(E) | Evaluation before and after deployment | Not addressed; on the roadmap | none | Not addressed |
| §2(a)(1)(C), §2(a)(2) | Discovery integrated into cybersecurity and risk management | SARIF export into code scanning (ADR-0023); the GitHub Action runs the scan and uploads SARIF and reports on each push (ADR-0036) | `tests/report/test_sarif.py`, `tests/meta/test_packaging.py`: `uv run pytest tests/report/test_sarif.py tests/meta/test_packaging.py` | Partial: GitHub code scanning only; no export to other security tools; the Action's code-scanning upload is not exercised in this repository's CI (ADR-0036 O4) |
