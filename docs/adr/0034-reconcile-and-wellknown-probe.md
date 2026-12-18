# ADR-0034: `reconcile` and the well-known probe

## Context

Phase 10 still needs two commands (BUILD_PROMPT §5.6, §5.7, §10 Phase 10):

- **P10-A3 `reconcile`.** It compares a static inventory with a runtime report. Its output has three sets: matched, static-only and shadow. A shadow agent is runtime LLM or MCP traffic from a workload or host that has no matching inventory record. Shadow agents are reported with their evidence.
- **P10-A4 `probe wellknown`.** An optional probe, gated by the allowlist. It sends GET requests only, with timeouts and size caps. It follows no redirect off the allowlist, sends no auth headers and is rate-limited. Its tests use a local HTTP fixture server on `127.0.0.1` only.

**What each side carries.**

- **A static inventory agent** (`schemas/inventory-v1.schema.json`) carries an ID, a kind, a name and code locations. It carries no network address.
- **A runtime finding** (`schemas/runtime-v1.schema.json`, ADR-0033) carries:
  - a log file and line;
  - a normalised client address (`source`);
  - an endpoint class, endpoints, providers and a contact count.

Nothing in either document links an IP address to a code location.

**Sources checked on 2026-12-18 for the probe.**

- **A2A.** The specification's latest released version is 1.0.0. Agent Cards are found at `https://{server_domain}/.well-known/agent-card.json` (§8.2).
- **The A2A Agent Card fields.** The normative `a2a.proto` marks `name`, `description`, `supported_interfaces`, `version`, `capabilities`, `default_input_modes`, `default_output_modes` and `skills` as REQUIRED.
  - In JSON these are `name`, `description`, `supportedInterfaces`, `version`, `capabilities`, `defaultInputModes`, `defaultOutputModes` and `skills`.
  - An `AgentInterface` requires `url`, `protocolBinding` and `protocolVersion`.
  - An `AgentSkill` requires `id`, `name`, `description` and `tags`.
- **MCP Server Cards (SEP-2127).**
  - The SEP is marked Final, on the Extensions Track.
  - The extension repository's README still says "Experimental. This work is for prototyping and feedback only, and is not an accepted or official MCP extension."
  - Its discovery document recommends `<streamable-http-url>/server-card`. It lists a `.well-known` card path (example `/.well-known/mcp/server-card`) among the placements "considered and not recommended".
  - It names an AI Catalog at `/.well-known/ai-catalog.json`, which hosts "MAY publish".
  - **Correction to ADR-0001 A.7.** The "Beta" classification recorded there came from a third-party report, and it is not confirmed. The extension's own repository says Experimental. Neither candidate path from BUILD_PROMPT §5.7 (`/.well-known/mcp-server-card`, `/.well-known/mcp/server-card.json`) appears in the extension's documents.
- **DNS-based discovery.** It exists only in individual IETF drafts (ADR-0001 A.7).

## Options considered

### O1. How `reconcile` links a runtime source to an inventory agent
- **(a) A source map written by the operator. Chosen.**
  - **The map file.** `--map sources.yaml` (`schemas/reconcile-map-v1.schema.json`) lists exact client addresses or hostnames. Each one names one or more inventory agent IDs, for example the pod IP or host of a deployed workload.
  - **Normalising sources.** Both sides go through the same `normalise_source` as `runtime ingest`, so `[fd00::1]:443` and `fd00:0::1` are one source. Two map entries that normalise to the same source make the map invalid.
  - **Unknown IDs.** A map entry naming an ID that is not in the inventory is an error (exit 2). A stale map must not silently turn traffic into shadow agents, or into matches.
  - **Without `--map`,** nothing is matched: every runtime finding is shadow, and every inventory agent is static-only. The output records that no map was given.
- (b) Match by provider: a runtime source that talks to a provider an inventory agent uses counts as that agent. Rejected. Many workloads call the same provider, so this would hide the shadow agents the command exists to find.
- (c) Match by name, for example a Kubernetes workload name against a log hostname. Rejected for now. The supported logs carry client addresses, not workload names, and a partial name match would be a guess.

### O2. What `reconcile` reports
- **(a) A separate document, `reconcile-v1`. Chosen.**
  - **The three sets.** `matched` holds inventory agents with at least one mapped runtime finding, with those findings as evidence. `static_only` holds inventory agents with none. `shadow` holds runtime sources with no mapped agent, each with every finding for that source as evidence.
  - **Evidence** is the runtime finding exactly as `runtime ingest` wrote it: file, line, source, endpoint class, endpoints, providers and contacts.
  - **Only K6 positives count.** Groups below the K6 threshold do not.
  - **What the input files are.** Each input is identified by its SHA-256. The output records the policy versions used.
  - **Static-only is not dormant.** The output calls the set `static_only`, not dormant. An agent missing from the logs may run where the logs do not reach, so absence from the logs proves nothing about it.
  - **Exit code.** 1 when there is at least one shadow source, otherwise 0 (docs/cli.md).
- (b) Write shadow agents into the inventory as `runtime_observed` agents. Rejected for now. An inventory agent requires a model, an autonomy level, an owner and tools, and runtime logs supply none of these. Writing them would mean inventing values.

### O3. The probe's targets and the allowlist
- **(a) Exact origins in the allowlist's `hosts:` list. Chosen.**
  - **Entry format.** Each entry is `https://host[:port]` or `http://host[:port]`: a scheme and host, with no path, query, fragment or user information. ADR-0030 O4 reserved this list for Phase 10, and the schema now accepts it.
  - **Normalisation.** Host names are lower-cased, lose a trailing dot and become IDNA A-labels before comparison. IP literals take their canonical form, and a default port is made explicit.
  - **Membership** is exact equality of scheme, host and port. A homograph host becomes a different A-label, so it does not match.
  - **Wildcards.** Any `*` or `?` in a host entry makes the allowlist invalid. So does an entry that is not an origin, including a `[` that does not enclose a valid IPv6 address. Square brackets are allowed only around an IPv6 literal, as in `http://[fd00::1]:8080`.
  - **Deny by default.** An absent `--allow`, or a `hosts:` list that is empty or missing, means nothing is probed: the command says why and exits 2 (§0.10).
  - **`files:` is no longer required by the schema,** so a probe-only allowlist need not list files. `cutoff` and `runtime ingest` still refuse an allowlist with no files, as before.
- (b) Host names without a scheme, always `https`. Rejected. The fixture-server tests need `http` on `127.0.0.1`, and a hidden "plain HTTP for loopback" rule would be harder to review than an explicit scheme.

### O4. What the probe requests and accepts
- **(a) Policy data in `policy/wellknown/paths.yaml`, with request limits in `policy/wellknown/probe.yaml`. Chosen.**
  - **Paths.** Each path entry has an `id`, a `path`, a `kind` (`agent_card` or `ai_catalog`), a `status` (`stable` or `experimental`), a `source`, and, for `agent_card`, the card's JSON Schema.
    - **The A2A Agent Card path is `stable`.** Its schema requires the eight REQUIRED fields above, with their types, and the required fields of each interface and skill. Other fields are allowed, as the proto allows extensions.
    - **The AI Catalog path is `experimental`.** It is probed only with `--experimental`. A `200` JSON object there is reported as `catalog_present`. It is not a K7 positive, and the probe does not follow its entries.
    - No `.well-known` MCP Server Card path is listed, because the extension does not recommend one.
  - **Request rules:**
    - `GET` only;
    - headers `Host`, `User-Agent: orthrus/<version>` and `Accept: application/json` only, with no `Authorization`, no `Cookie` and no proxy;
    - TLS server verification on for `https` (Python's default context);
    - a connect-and-read timeout;
    - a body cap (one byte over the cap is `too_large`);
    - JSON parsed under `limits.yaml` (depth, size);
    - a minimum interval between requests, enforced by an injected sleep, so tests read no clock.
  - **Redirects** (`301`, `302`, `303`, `307`, `308`) are followed only when the `Location`, resolved against the request URL, is on an allowlisted origin. They are followed up to `max_redirects`. A redirect off the allowlist is reported as `redirect_off_allowlist`, and its target is not requested.
  - **Outcomes,** a closed set:
    - `card` (the K7 positive of ADR-0032 O3) and `catalog_present`;
    - `not_found` (`404`) and `http_status` (another status);
    - `not_json`, `not_card`, `not_catalog` (a catalog body that is not a JSON object), `too_large` and `limit_exceeded` (JSON over the `limits.yaml` depth);
    - `redirect_off_allowlist` and `too_many_redirects`;
    - `timeout` and `error`.
  - **Output.** A card result records the card's `name` and `version` and the SHA-256 of the body. Only these card fields are echoed, and each one only if it is printable and at most 200 characters long; otherwise it is `null`. So a card cannot inject long or hostile text into reports.
  - **Exit code.** 1 when at least one card is found, otherwise 0.
- (b) `urllib.request` with its default opener. Rejected. It follows redirects itself, reads proxy settings from the environment and sends whatever headers its handlers add. `http.client` sends exactly the request written.
- (c) Probe the MCP candidate paths from BUILD_PROMPT §5.7. Rejected. The current extension documents use neither path, and a probe of guessed paths would report misses that mean nothing.

### O5. DNS-based discovery
- **(a) Not implemented in Phase 10. It stays a roadmap item (`docs/todo.md`). Chosen.** The drafts are individual and expired or experimental (ADR-0001 A.7). BUILD_PROMPT §5.7 allows it only behind a flag, as roadmap material, unless something newer exists.
- (b) A flag-gated TXT lookup now. Rejected. It would add a live DNS action, deny-by-default, for a draft that no client or server is known to implement.

## Decision

- **O1(a):** an operator-written source map, matched exactly after normalisation; unknown IDs are refused.
- **O2(a):** a `reconcile-v1` document with matched, static-only and shadow sets, and findings as evidence.
- **O3(a):** exact origins under `hosts:`, deny by default.
- **O4(a):** paths, card schema and request limits as policy data; `http.client`, GET only, no auth headers, redirects followed only within the allowlist.
- **O5(a):** no DNS discovery this phase.

## Consequences

- **`reconcile` is only as good as the map.** Without a map, every runtime source is shadow. A wrong map entry can hide a shadow agent. The map is operator data, and the output records its SHA-256.
- **No benchmark corpus for either command** (ADR-0032 O3). Tests use fixture documents and a local fixture server on `127.0.0.1`.
- **The probe resolves names through the system resolver.** An allowlisted name that resolves to an unexpected address, for example through DNS rebinding, is still requested. The allowlist limits names, not addresses.
- **Policy versions.** `policy_versions` in every output now includes the two `wellknown/` files.
- **Threat-model rows** for the probe and for host entries are updated (`docs/threat-model.md`). Each allowlist check has a named mutation.

## Sources

- BUILD_PROMPT §0.10, §5.6, §5.7, §10 Phase 10; ADR-0001 A.7; ADR-0030 O4; ADR-0032 O3; ADR-0033.
- A2A Protocol Specification, latest (1.0.0), §8.2 Discovery Mechanisms: https://a2a-protocol.org/latest/specification/ (accessed 2026-12-18).
- A2A normative proto, `AgentCard`, `AgentInterface`, `AgentSkill`, `AgentCapabilities`: https://raw.githubusercontent.com/a2aproject/A2A/main/specification/a2a.proto (accessed 2026-12-18).
- SEP-2127, MCP Server Cards (Final, Extensions Track): https://modelcontextprotocol.io/seps/2127-mcp-server-cards.md (accessed 2026-12-18).
- MCP Server Card extension, README and discovery document: https://github.com/modelcontextprotocol/experimental-ext-server-card and https://github.com/modelcontextprotocol/ext-server-card/blob/main/docs/discovery.md (accessed 2026-12-18).
- Python `http.client`: https://docs.python.org/3/library/http.client.html (accessed 2026-12-18).
- RFC 9110, HTTP Semantics, §15.4 Redirection 3xx: https://www.rfc-editor.org/rfc/rfc9110#section-15.4 (accessed 2026-12-18).

## Status

Accepted, 2026-12-18 (Phase 10).
