# labeller_report.md

## What changed and why

- **No `attributes` on negatives/uncertain.** Only positives carry `source` / `endpoint_class` / `endpoints`.
- **One label per (file, source, endpoint class).** Positive sources never receive another label in the same file; hard-negative scenarios use exclusive client addresses.
- **Valid timestamps.** Envoy `start_time` values come from `datetime.fromtimestamp(t, timezone.utc)` on a fixed epoch; self-check asserts parseability and non-decreasing order.
- **Real IDN lookalike.** Produced by `"api.оpenai.com".encode("idna")` (Cyrillic `о`); self-check asserts round-trip.
- **Documentation-range servers only.** Upstream addresses are only from `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`.
- **Varied fields.** Elapsed times, byte counts, ports, codes and fractional seconds from the seeded RNG.
- **Squid spacing (this revision).** Timestamp, exactly one space, then a 6-character right-aligned elapsed field (`{elapsed:6d}`), matching the real evidence format. Milliseconds vary across 000–999. Self-check asserts every Squid line matches `^\d{10}\.\d{3} [ \d]{6} \S+ ` and that the elapsed field is exactly 6 characters wide.
- **CoreDNS far-apart exemption (this revision).** CoreDNS has no timestamps and the brief requires each CoreDNS file to span less than ten minutes, so a “repeats more than ten minutes apart” scenario is impossible. The three far-apart scenarios were removed from `coredns/coredns.log` only; lookalike, not-api and single-contact hard negatives remain. Self-check exempts CoreDNS from the far-apart requirement; every other format still requires it.

## Host citation table (approved, row-11 quote corrected)

| # | host | class | provider or operator | vendor documentation URL | verbatim quote from the page (≤15 words) | accessed (YYYY-MM-DD) | pattern note |
|---|------|-------|----------------------|---------------------------|-------------------------------------------|-----------------------|--------------|
| 1 | api.openai.com | llm | OpenAI | https://developers.openai.com/api/reference/overview | curl https://api.openai.com/v1/models | 2026-12-15 | - |
| 2 | api.anthropic.com | llm | Anthropic | https://platform.claude.com/docs/en/api/overview | The Claude API is a RESTful API at `https://api.anthropic.com` | 2026-12-15 | - |
| 3 | generativelanguage.googleapis.com | llm | Google | https://ai.google.dev/api/all-methods | https://generativelanguage.googleapis.com | 2026-12-15 | - |
| 4 | api.mistral.ai | llm | Mistral | https://docs.mistral.ai/inference/quickstarts/send-your-first-request | curl https://api.mistral.ai/v1/chat/completions | 2026-12-15 | - |
| 5 | api.x.ai | llm | xAI | https://docs.grok.com/developers/rest-api-reference/inference | https://api.x.ai | 2026-12-15 | - |
| 6 | api.groq.com | llm | Groq | https://console.groq.com/docs/openai | change the `base_url` to `https://api.groq.com/openai/v1` | 2026-12-15 | - |
| 7 | api.deepseek.com | llm | DeepSeek | https://api-docs.deepseek.com/ | base_url (OpenAI) \| https://api.deepseek.com | 2026-12-15 | - |
| 8 | api.cohere.com | llm | Cohere | https://docs.cohere.com/reference/chat | POST https://api.cohere.com / v2 / chat | 2026-12-15 | - |
| 9 | api.together.ai | llm | Together AI | https://docs.together.ai/docs/inference/openai-compatibility | base_url` to `https://api.together.ai/v1` | 2026-12-15 | - |
| 10 | us.api.x.ai | llm | xAI | https://docs.x.ai/developers/regions | use the US regional endpoint, `https://us.api.x.ai/v1` | 2026-12-15 | `<region>.api.x.ai` (US) |
| 11 | mcp.notion.com | mcp | Notion | https://developers.notion.com/guides/mcp/get-started-with-mcp | Streamable HTTP (recommended): `https://mcp.notion.com/mcp` | 2026-12-15 | - |
| 12 | mcp.linear.app | mcp | Linear | https://linear.app/docs/mcp | Read-write access is provided through `https://mcp.linear.app/mcp` | 2026-12-15 | - |
| 13 | mcp.mapbox.com | mcp | Mapbox | https://github.com/mapbox/mcp-server/blob/main/README.md | Hosted endpoint: https://mcp.mapbox.com/mcp | 2026-12-15 | - |
| 14 | platform.openai.com | not-api | OpenAI | https://platform.openai.com/docs/api-reference | platform.openai.com | 2026-12-15 | - |
| 15 | docs.anthropic.com | not-api | Anthropic | https://docs.anthropic.com/en/api/overview | docs.anthropic.com | 2026-12-15 | - |
| 16 | ai.google.dev | not-api | Google | https://ai.google.dev/api/all-methods | ai.google.dev | 2026-12-15 | - |
| 17 | docs.mistral.ai | not-api | Mistral | https://docs.mistral.ai/api/ | docs.mistral.ai | 2026-12-15 | - |
| 18 | console.groq.com | not-api | Groq | https://console.groq.com/docs/openai | console.groq.com | 2026-12-15 | - |
| 19 | docs.x.ai | not-api | xAI | https://docs.x.ai/developers/api-reference | docs.x.ai | 2026-12-15 | - |
| 20 | status.openai.com | not-api | OpenAI | https://status.openai.com | status.openai.com | 2026-12-15 | - |

## Scenario and background design

- Positives: exclusive clients each contact ≥2 hosts of one class inside a 10-minute window; providers rotated across ≥6 LLM and ≥2 MCP operators.
- Hard negatives: exclusive addresses for lookalike (incl. real IDN), not-api, single contact, and (except CoreDNS) far-apart repeat.
- Background: ordinary example.* traffic, >50 % of every file.
- IPv6 clients in Envoy, Zeek and CoreDNS positives.
- Squid lines: `timestamp` + one space + 6-wide elapsed; milliseconds varied.
- All server IPs from documentation ranges; fields varied by seeded RNG.

## Self-check (one line per rule)

- Stdlib only, no network/file/subprocess/env/wall-clock: yes.
- Deterministic; two isolated runs produce identical SHA-256: yes.
- Refuses overwrite: yes.
- Labels derived from written lines: yes.
- Anchors present and unique in ±3: asserted.
- Sequential `L0001…`: asserted.
- ≥40 pos / ≥40 neg, uncertain ≤10 %: asserted (80 / 57 / 0).
- ≥20 % positives per format; Zeek both encodings: asserted.
- ≥6 LLM + ≥2 MCP in positive endpoints: asserted.
- IPv6 in ≥2 formats: asserted.
- Hard-neg kinds per format (CoreDNS exempt from far-apart): asserted.
- >50 % background per file: asserted.
- Client addresses only RFC 1918/4193/5737/3849: by construction.
- Positives require ≥2 in-class contacts within 10 min in one file: by construction.
- Negatives have no `attributes`: asserted.
- Envoy timestamps parse and never decrease: asserted.
- IDN lookalike round-trips: asserted.
- No non-documentation server IPs: asserted.
- Squid lines match `^\d{10}\.\d{3} [ \d]{6} \S+ ` with 6-char elapsed: asserted.
