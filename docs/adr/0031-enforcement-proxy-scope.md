# ADR-0031: Enforcement-proxy scope for 1.0

## Context

BUILD_PROMPT §10 P9-A5 asks for an ADR that decides the scope of an enforcement proxy; the default is roadmap only. ADR-0001 already records "No inline enforcement proxy in 1.0 (operator-approved; formal scope ADR in Phase 9)".

An enforcement proxy would sit between agents and the tools or APIs they call, and block, constrain or require approval for calls as they happen. The bill's organisational-control text asks for the ability to allow, deny and constrain agent interactions (§2(a)(1)(B), §2(c)(7); `docs/bill-alignment.md`).

## Options considered

- **(a) Roadmap only. Chosen (the default).** ORTHRUS 1.0 does three things:
  - it finds agents;
  - it scores them;
  - it prints, and for allowlisted local MCP entries applies, cut-off actions (ADR-0030).

  Enforcement at call time is left to the platform that runs the agent. Examples: MCP client approval settings, the agent SDK's approval hooks (ADR-0029 O5), and egress controls.
- **(b) An HTTP forward proxy with an allow/deny list of hosts.** Rejected for 1.0:
  - it would make ORTHRUS a long-running process on the traffic path, with TLS interception or SNI-only decisions;
  - it would need availability, latency and failure-mode guarantees that a static tool cannot test offline;
  - it moves ORTHRUS from detection to inline control, which the threat model (`docs/threat-model.md`) does not cover.
- **(c) An MCP gateway** that relays MCP traffic and applies per-tool policy. Rejected for 1.0. It has the same operational burden, and MCP transports are still changing (ADR-0001 Appendix A).

## Decision

(a). No enforcement proxy in 1.0. The README roadmap keeps "Inline enforcement proxy". The bill-alignment row for organisational control stays Partial: allow, deny and restrict are covered by playbooks and local cut-off, not by inline enforcement.

## Consequences

- **What ORTHRUS can't do:** stop a single call while it is in flight. It cuts off an MCP entry, and it gives the operator the commands to revoke credentials, disable workflows and stop cloud resources.
- **What stays small:** the attack surface (no listener, no traffic path) and the test surface.
- **Reopening this decision** requires a new ADR that updates the threat model first.

## Sources

- BUILD_PROMPT §10 Phase 9 A5; ADR-0001 (Decision, "No inline enforcement proxy in 1.0"); ADR-0029; ADR-0030; `docs/bill-alignment.md` (§2(a)(1)(B), §2(c)(7)); `docs/threat-model.md`.

## Status

Accepted, 2026-12-14 (Phase 9).
