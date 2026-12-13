# ADR-0023: Canonical inventory as the source of truth; CycloneDX 1.7 and SARIF 2.1.0 exports

## Context

Phase 6 (BUILD_PROMPT §10, P6-A1, P6-A2, P6-A5) adds machine-readable exports of the inventory that other tools already read:

- **CycloneDX** for supply-chain and AI-BOM tooling.
- **SARIF** for code-scanning dashboards.

The bill's inventory control (§2(a)(1)(A), (a)(4)(A)) asks for a continuous, machine-readable inventory with standard naming (`docs/bill-alignment.md`).

**The standards:**
- **CycloneDX 1.7** was released on 21 October 2025. ECMA-424 2nd edition (December 2025) "defines the CycloneDX v1.7 Bill of materials specification".
- The latest 1.7 patch release of the specification repository is **1.7.2** (17 September 2026). Its JSON schema is draft-07 and references three sibling schemas: `spdx.schema.json`, `jsf-0.82.schema.json` and `cryptography-defs.schema.json`.
- **SARIF 2.1.0 Plus Errata 01** is an OASIS Standard (28 August 2023). Its normative schema is draft-04.

**What the inventory needs:**
- **Agents:** an agent is software that calls a model and acts through tools. It runs as a service, not as a package someone installs.
- **The inventory carries:**
  - ORTHRUS-specific fields: kind, origin, autonomy, HITL gates, permission classes with evidence strength, credential reference names, and later risk and manifest status;
  - source locations with verbatim anchors.

**Constraints:**
- determinism, so the same inventory gives byte-identical exports (§0.7);
- no secret values (§0.10, S1);
- hostile-input safety (§0.8);
- no network at run time or test time.

## Options considered

### O1. Source of truth

1. **The canonical inventory (`schemas/inventory-v1.schema.json`, RFC 8785 JCS) is the source of truth; CycloneDX is an export (chosen).** The ORTHRUS model keeps its own fields and sort rules (ADR-0006), and every later phase builds on it: signing, diff, risk and reconcile. The export is a pure function of the canonical document.
2. **CycloneDX 1.7 as the native format.** Rejected. ORTHRUS fields would become free-form `properties` (name/value strings), and losing types such as `inline_secret_present: bool` and the evidence enums would weaken schema checks. Signing and diff would also depend on another standard's evolution.

### O2. How an agent maps into CycloneDX

1. **Agent → `services[]`; model → `components[]` of type `machine-learning-model`; framework → `components[]` of type `framework`; tools → nested `services`; ORTHRUS fields → namespaced `properties` (chosen).** CycloneDX defines a service as something that is run, not shipped. A tool an agent can invoke fits a nested service. The model is the ML-BOM part.
2. **Agent → `components[]` of type `application`.** Rejected. A component is a shipped artifact, and an MCP server entry or a CI step that runs an agent is not shipped by the scanned repository.
3. **Generate the BOM with `cyclonedx-python-lib`.** Rejected. It is a dependency for one function, it offers no stronger guarantee than validating against the official schema, and its serialisation order and fields (timestamps, random serials) would need to be overridden to stay deterministic.

### O3. CycloneDX fields that conflict with determinism

- **`serialNumber`** is optional. The specification says every BOM "SHOULD have a unique serial number, even if the contents of the BOM have not changed over time".
  - **(a) Derive it from content (chosen):** a UUIDv8 (RFC 9562) from the SHA-256 of the canonical inventory bytes. The same inventory gives the same serial, and a different inventory gives a different one.
  - **(b) A random UUIDv4.** Rejected: it breaks byte-identical output (§0.7).
  - **(c) Omit it.** Rejected: consumers use the serial to link BOM versions.
- **`metadata.timestamp`** is `<as_of>T00:00:00Z`. The inventory's date comes from `--as-of`, and the clock is never read (§0.7).

### O4. SARIF results

1. **One result per agent whose risk band is at or above a threshold (chosen, as the spec asks).**
   - `ruleId` is the agent kind, with one rule per kind.
   - Locations are the agent's static locations: a relative, percent-encoded `artifactLocation.uri` with `uriBaseId` `%SRCROOT%`, and a region from `startLine` to `endLine`.
   - `partialFingerprints` has `orthrusAgentId/v1` set to the agent ID, so a result keeps its identity when lines move.
2. **One result per location.** Rejected. One agent with three locations would count as three alerts, and dismissing one alert would not dismiss the agent.

**Risk threshold before risk scoring exists.** Risk is filled in by Phase 9, and today every agent has `risk: null`.
- **(a) An unscored agent is always included, at level `warning` (chosen).** Unknown risk is not low risk.
  - The threshold is `--sarif-threshold low|medium|high|critical`, with default `low`.
  - Scored agents map to levels as follows: `critical` and `high` → `error`, `medium` → `warning`, `low` → `note`.
  - Results below the threshold are left out.
- **(b) Leave unscored agents out until Phase 9.** Rejected: the SARIF output would be empty, so the export would be untestable on real scans.

**Runtime-only agents** (Phase 10) have no file location. GitHub's code-scanning upload wants at least one location per result, so their SARIF treatment is decided in Phase 10. Today their result carries no `locations`.

### O5. Official schemas

1. **Vendor the official schema files under `schemas/vendor/`, each pinned by SHA-256 in `schemas/vendor/vendor.json` with its source URL and access date (chosen).**
   - The loader checks every pin before use and refuses a mismatched file (exit 2).
   - Validation resolves `$ref` only from the vendored files, so there are no network fetches. Each file is registered under its own `$id`.
   - Every export is validated when it is written (fail closed), as `inventory.json` already is.
   - The CycloneDX files come from the specification repository's `1.7.2` release tag (commit `349314a9d7671d7d2ca5b711a725f49a73979da6`). The copies served at `cyclonedx.org/schema/` differ byte-for-byte on 2026-12-13, because they follow a moving branch. A release tag does not move.
2. **Fetch the schemas at test time.** Rejected: tests would need the network (§0.8, determinism) and would not be reproducible.
3. **Validate only in tests.** Rejected. A mapping bug that only a real repository triggers would ship an invalid file to a consumer without anyone noticing.

## Decision

O1 (1), O2 (1), O3 (a) for the serial and the as-of timestamp, O4 (1) with unscored agents included, and O5 (1).

**CycloneDX mapping** (`src/orthrus/report/cyclonedx.py`):

- **Document header:**
  - `bomFormat` is `CycloneDX`, `specVersion` is `1.7`, and `version` is `1`.
  - `serialNumber` is the UUIDv8 from O3.
  - `metadata` holds:
    - `timestamp` as `<as_of>T00:00:00Z`;
    - `tools.components`: ORTHRUS as an `application` with its version;
    - `properties`: one `orthrus:policy:<path>` property per policy file, with its version as the value.
- **Each agent becomes one service:**
  - `bom-ref` is the agent ID, and `name` and `description` are the agent's.
  - **Properties** (names are namespaced `orthrus:`, sorted by name, then value):
    - kind, origin and autonomy;
    - one property per HITL gate;
    - owner value and owner source;
    - one property per location: `<file>#L<start>-L<end>`, or `runtime:<log source>` for a runtime location; anchors are not exported;
    - one property per credential: `<ref_kind>:<ref>`, names only;
    - `inline_secret_present` as `true` or `false`;
    - framework name and version constraint;
    - model provider and model ID;
    - risk score and band, and manifest reference and status, when present.
  - **Tools are nested services:**
    - `bom-ref` is `<agent id>#tool/<source>/<name>`;
    - properties: `orthrus:tool_source`, and one `orthrus:permission_class` per class, with value `<class>:<evidence>`.
- **Components:**
  - one `machine-learning-model` component per distinct (provider, model_id), with `bom-ref` `orthrus:model:<provider>:<model_id>`, `group` the provider, and `name` the model ID;
  - one `framework` component per distinct framework name, with `bom-ref` `orthrus:framework:<name>`.
- **Dependencies:** each agent depends on its model and framework components. Every service, nested tool and component appears in `dependencies`, with an empty `dependsOn` where it has none, as the specification asks for elements without dependencies.
- **Skipped files:** each is a BOM-level property `orthrus:skipped`, with value `<reason>:<path>`.
- **Order and encoding:** every array is sorted, and the document is serialised as JCS.

**SARIF mapping** (`src/orthrus/report/sarif.py`):

- **Header and driver:**
  - `version` is `2.1.0`, and `$schema` is the OASIS errata01 schema URL.
  - There is one run. Its tool driver is `ORTHRUS`, with `version` and `semanticVersion` both set to the tool version.
- **Rules:** one rule per agent kind in the inventory schema's enum, sorted, all of them always present so rule indices are stable. Each has `defaultConfiguration.level` `warning`.
- **Results:** sorted by agent ID. Each has the agent's kind as `ruleId`, with a matching `ruleIndex`, the level from O4 and a fixed message.
- **Locations:**
  - up to 100 static locations per result: GitHub keeps 100 of up to 1,000;
  - each has `artifactLocation` (`uri` percent-encoded with `/` kept, `uriBaseId` `%SRCROOT%`) and a `region` from `startLine` to `endLine`;
  - anchors are not exported (the inventory has them).
- **`partialFingerprints`:** `{"orthrusAgentId/v1": <agent id>}`.
- **Properties:**
  - per result: `properties.orthrus` holds the agent ID, kind, origin, model provider and ID, tool names, credential reference names and risk;
  - per run: `run.properties.orthrus` holds `as_of`, the policy versions and the skipped files.
- **Order and encoding:** the document is serialised as JCS.

**Vendored schemas** (`schemas/vendor/`):

| File | Source |
|---|---|
| `bom-1.7.schema.json` | CycloneDX specification, tag `1.7.2` |
| `spdx.schema.json` | CycloneDX specification, tag `1.7.2` |
| `jsf-0.82.schema.json` | CycloneDX specification, tag `1.7.2` |
| `cryptography-defs.schema.json` | CycloneDX specification, tag `1.7.2` |
| `sarif-schema-2.1.0.json` | OASIS SARIF 2.1.0 errata01 |

- The CycloneDX schemas are under Apache License 2.0 (Copyright OWASP Foundation). The licence text is vendored next to them as `LICENSE-cyclonedx.txt`.
- The SARIF schema is an OASIS work product. It is redistributed unmodified, with the OASIS copyright notice and Notices section copied from the standard into `NOTICE-sarif.txt`, as that section requires for copies.
- `vendor.json` lists each file with its URL, SHA-256, access date and licence. A test fails on any file in the directory that is not listed, and on any pin mismatch.

**CLI:** `orthrus scan --format json,cdx,sarif,html,md` (default `json`) writes:

| Format | File |
|---|---|
| `json` | `inventory.json` |
| `cdx` | `inventory.cdx.json` |
| `sarif` | `orthrus.sarif` |
| `html` | `report.html` (ADR-0024) |
| `md` | `report.md` (ADR-0024) |

`--sarif-threshold` sets the SARIF band. Exit codes are unchanged in this phase. Exit 1 (findings at or above the threshold) needs risk scores, and arrives with them in Phase 9.

## Consequences

- One canonical document feeds every format, so a determinism or secret-safety property proven for the inventory carries to the exports. The golden and fresh-process tests still check each format (S7).
- **CycloneDX consumers see ORTHRUS fields only as strings.** The canonical inventory remains the place for typed data.
- The UUIDv8 serial departs from the "unique even if contents unchanged" SHOULD. The departure is deliberate and documented here.
- **Schema upgrades are explicit.** Moving to a later CycloneDX or SARIF schema means a new `vendor.json` pin and a new ADR line.
- Validation at write time adds a little to a scan. A validation failure is a bug: the run exits 2 and writes no file.
- Until Phase 9, every agent appears in SARIF at level `warning`.

## Sources

- CycloneDX 1.7 release announcement ("21 October 2025"), https://cyclonedx.org/news/cyclonedx-v1.7-released/, accessed 2026-12-13.
- ECMA-424 2nd edition, December 2025, "defines the CycloneDX v1.7 Bill of materials specification", https://ecma-international.org/publications-and-standards/standards/ecma-424/, accessed 2026-12-13.
- CycloneDX specification release 1.7.2 and its schemas, https://github.com/CycloneDX/specification/releases/tag/1.7.2 and https://raw.githubusercontent.com/CycloneDX/specification/1.7.2/schema/, accessed 2026-12-13. Licence: Apache License 2.0, https://github.com/CycloneDX/specification/blob/master/LICENSE, accessed 2026-12-13.
- CycloneDX 1.7 JSON reference (`serialNumber` wording, `machine-learning-model`, `metadata.timestamp`), https://cyclonedx.org/docs/1.7/json/, accessed 2026-12-13.
- SARIF 2.1.0 Plus Errata 01, OASIS Standard, 28 August 2023 (§3.27.17 `partialFingerprints`), https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-complete.html, and its schema https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json, accessed 2026-12-13.
- GitHub, SARIF support for code scanning (relative URIs are relative to the repository root; level values `note`, `warning`, `error`; up to 1,000 locations per result, of which 100 are kept; 25,000 results per run), https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/sarif-support-for-code-scanning, accessed 2026-12-13.
- RFC 9562, UUID version 8, https://www.rfc-editor.org/rfc/rfc9562, accessed 2026-12-13.
- BUILD_PROMPT §0.7, §0.8, §0.10, §4, §9 (S1, S7), §10 Phase 6; ADR-0001; ADR-0006.

## Status

Accepted, 2026-12-13.
