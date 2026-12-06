# ADR-0006: Policy file format, policy schemas, and inventory schema v1

## Context

§0.6 requires every classification rule, signature, endpoint list, taxonomy, weight and mapping to live in versioned YAML under `policy/`, each file validated against a JSON Schema under `policy/schema/` at load time, fail-closed, with a required `source` on every entry. Every output records the policy versions it used. Spec §4 defines the canonical inventory record; Phase 1 must publish `schemas/inventory-v1.schema.json` and matching dataclasses.

## Options considered

### O1. Policy file shape
- **(a) Uniform envelope: `policy_version` + `entries` list; each entry has `id` and `source`, plus file-specific fields.** Chosen. One generic loader check (version present, ids unique, every entry has a source) runs in addition to the per-file schema, so a schema written carelessly cannot silently drop the source requirement.
- (b) Free-form YAML per file. Rejected: the source rule could not be enforced generically.

### O2. Schema lookup
- **(a) Path convention: `policy/<dir>/<name>.yaml` → `policy/schema/<dir>.<name>.schema.json` (top-level files: `policy/schema/<name>.schema.json`).** Chosen. A policy file without a schema is an error.
- (b) A `$schema` key inside each policy file. Rejected: the file under validation would choose its own validator.

### O3. Source format
- **(a) Either `{url, accessed}` (https URL, ISO date) or `{adr}` (`ADR-NNNN`, which must exist in `docs/adr/`).** Chosen.
- (b) Free-text citation. Rejected: not checkable.

### O4. Policy versions
- **(a) `policy_version` is a string `YYYY.MM.DD-N`, bumped by hand on any change to the file; outputs record a map of policy file path → version.** Chosen. A meta test in a later phase can compare file hashes against a committed version manifest to catch forgotten bumps.
- (b) Content hash as the version. Rejected as the *only* version: unreadable in reports. May be added alongside.

### O5. Inventory schema
- **(a) JSON Schema Draft 2020-12, `additionalProperties: false` everywhere, all numbers integers, scores as decimal strings, all arrays sorted by a declared key.** Chosen.
- (b) Pydantic models as the source of truth with an exported schema. Rejected: the schema is a published artefact for third parties; it should be written and reviewed directly (ADR-0001 O2).

## Decision

Adopt O1(a)–O5(a). The inventory document (v1):

- Document: `schema_version` (`"1"`), `tool_version`, `as_of` (date), `policy_versions` (map path → version), `agents` (sorted by `id`).
- Agent: `id` (`urn:orthrus:agent:<scope>:<16 hex>`, ADR-0001 O3), `kind`, `origin`, `name`, `description`, `locations` (static: `file`, `line_start`, `line_end`, `anchor`; runtime: `log_source`, `first_seen`, `last_seen`), `framework` (`name`, `version_constraint`) or null, `model` (`provider`, `model_id`, `unknown` if dynamic), `tools` (`name`, `source`, `permission_classes` with `evidence` `confirmed`|`possible`), `credentials` (`ref`, `ref_kind`, `inline_secret_present`; never a value, hash or prefix), `autonomy`, `hitl` (`gates`), `owner` (`value`, `source`; value `unresolved` when unknown), `manifest` and `risk` (null until Phases 7 and 9; `risk.score` is a 1-dp decimal string).
- Sort keys: agents by `id`; locations by `(file, line_start, line_end, anchor)` then runtime by `(log_source, first_seen)`; tools by `name`; permission classes by `class`; credentials by `ref`; gates lexically.

## Consequences

- Adding a field is a schema change (`additionalProperties: false`); v1 consumers can rely on the shape.
- Policy authors must bump `policy_version` by hand until the hash check lands.
- The loader refuses to run on any invalid or unsourced policy, so a broken policy file stops the tool rather than degrading silently.

## Sources

- Build spec `docs/BUILD_PROMPT.md` §0.6, §4.
- JSON Schema Draft 2020-12, accessed 2026-12-06: https://json-schema.org/draft/2020-12

## Status

Proposed (Phase 1).
