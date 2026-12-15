# ADR-0032: Runtime labelling rules (K6, K7) and the runtime corpora

## Context

Phase 10 adds the runtime head: log parsers, an endpoint matcher, `reconcile`, and an optional well-known probe (BUILD_PROMPT §5.6, §5.7, §10 Phase 10). P10-A1 requires runtime dev and holdout corpora with labels, committed alone and before any parser runs on them (§0.11).

ADR-0002 left the detailed rules for two kinds to this ADR, and gave only an outline:
- **K6 `runtime_observed`:** "a runtime positive is a source (workload or host) that sends traffic to an LLM or MCP endpoint in a pattern consistent with tool-use (repeated calls within a session window)".
- **K7 `wellknown_card`:** "a well-known positive is a reachable, schema-valid agent card".

This ADR is written before any runtime corpus or label exists, and before any parser code.

Three facts shape the corpora:
- **No real logs are available.** Real proxy, DNS and network-monitor logs that contain LLM API traffic are not published under a usable licence: they reveal people's hosts and traffic.
- **The labeller must be independent of the fixer.** Since ADR-0026, a holdout's labels come from a labeller of a different AI family, and Claude never edits them. Synthetic logs are a special case. Whoever writes the log also decides the truth, so the holdout's **logs** must come from that labeller too, not only its labels.
- **Log formats were checked against primary documentation:**
  - Squid's built-in `squid` logformat is `%ts.%03tu %6tr %>a %Ss/%03>Hs %<st %rm %ru %[un %Sh/%<a %mt`.
  - Envoy's JSON access logs use arbitrary keys filled by command operators, for example `%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%` and `%REQ(:AUTHORITY)%`.
  - Zeek writes `dns.log`, `http.log` and `ssl.log`, with one JSON object per line when `LogAscii::use_json=T`, and flattens `id` to `id.orig_h` and the like.
  - CoreDNS's `log` plugin writes `{remote}:{port} - {>id} "{type} {class} {name} {proto} {size} {>do} {>bufsize}" {rcode} {>rflags} {rsize} {duration}`, printed with an `[INFO]` prefix.
  - Not confirmed from a primary source: how Squid writes a `CONNECT` request's URL, and the Zeek TSV header lines.

## Options considered

### O1. The unit of a runtime label
- **(a) One label per log file, source and endpoint class. Chosen.**
  - **The source** is the client address as the log records it:
    - Squid `%>a`;
    - Envoy `%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%`;
    - Zeek `id.orig_h`;
    - CoreDNS `{remote}`, without brackets or port.
  - **The endpoint class** is `llm` (a model provider's inference API) or `mcp` (a remote MCP server). A source that talks to both gets two labels.
  - **The location** is the line of the source's first request, query or TLS connection to an endpoint of that class. Negatives use the line of their first relevant contact. The anchor is a verbatim fragment of that line, unique within the anchor window (ADR-0002 D4): the start of a Squid or CoreDNS line up to the source, the Zeek `uid`, or the Envoy `start_time`. The anchor check applies unchanged.
- (b) One label per source across all logs. Rejected. Each log is scored on its own: Squid, Envoy, Zeek and CoreDNS logs from one network would otherwise make one label depend on several parsers.
- (c) One label per request line. Rejected. The bill and §5.6 ask about agents (sources), not requests, and per-line labels would weight chatty sources.

### O2. K6 `runtime_observed`: what is positive
Labels describe ground truth: what the source did, as the scenario that produced the log defines it. They do not describe what a parser can see (§0.11).

- **Positive (D1.K6).** In the log, the source made **two or more** requests, DNS queries or TLS connections within **any ten-minute window** to the API hosts of one endpoint class.
  - **An LLM API host** is a host a model provider documents for its inference API, for example `api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com`, `bedrock-runtime.<region>.amazonaws.com` or `<resource>.openai.azure.com`.
  - **A remote MCP host** is a host that serves an MCP endpoint its operator documents.
  - **Why repeated, and why ten minutes:**
    - A tool-using agent calls the model again after each tool result, so it makes repeated calls. A single completion is not that shape (ADR-0002 D1).
    - Agent turns are seconds to minutes apart, so ten minutes is a generous window.
    - The value is recorded here, so the labeller and any later detector use the same definition.
  - **Host comparison:**
    - case-insensitive;
    - after IDN conversion to A-labels;
    - without a trailing dot or port.
- **Negative (D2), with a note saying why:**
  - **Lookalike hosts:**
    - `api.openai.com.example.net`;
    - `openai.com.evil.example`;
    - typosquats;
    - an internationalised lookalike whose A-label differs.
  - **Provider hosts that are not inference APIs**, such as documentation sites, consoles, status pages and marketing pages.
  - **A single contact** with no repeat in any ten-minute window.
  - **Traffic only to other hosts.**
- **Uncertain (D3).** The log cannot settle the question, for example a connection to an IP address with no SNI and no DNS name. The ADR-0002 cap on uncertain labels (at most a tenth) applies per set.
- **Attributes of a positive:**
  - `source`;
  - `endpoint_class`, either `llm` or `mcp`;
  - `endpoints`: the sorted list of distinct normalised hosts of that class the source contacted in the log.

### O3. K7 `wellknown_card`
- **Positive (D1.K7):** an HTTP GET to an allowlisted origin, at a well-known path from policy (A2A `/.well-known/agent-card.json`; candidate MCP Server Card paths, marked experimental), returns `200` with a body that validates against the card schema in policy.
- **Negative:** a `404`, a redirect off the allowlist, or a body that is not a schema-valid card.
- **No benchmark corpus in this phase.** The probe is tested against a local fixture server on `127.0.0.1` (P10-A4). No public set of real card endpoints can be labelled before probing without probing them.

### O4. Who writes the runtime corpora
- **(a) `runtime/dev`: Claude writes the logs and labels, as for `bench/dev` (ADR-0007). `runtime/holdout`: the independent labeller writes both the logs and the labels (ADR-0026 O1(a)). Chosen, subject to the operator's confirmation.**
  - **The dev set** may guide fixes. It covers:
    - Squid native, Envoy JSON, and Zeek JSON (`dns`, `http`, `ssl`) and CoreDNS logs;
    - several providers;
    - remote MCP hosts;
    - lookalikes, single contacts, an internationalised name, and IPv6 sources.
  - **The holdout:**
    - **Written by the labeller from a written brief** (`docs/runtime-labeller-brief.md`): the four formats, balanced across formats and providers, with the same kinds of hard negatives.
    - **Byte-for-byte.** The operator supplies the logs, `labels.yaml` and the labeller's full report, and Claude commits them unchanged.
    - **Validated first.** Claude runs every label check, the schema, the semantic checks and the anchor check. On any error Claude lists it and stops, without fixing anything.
    - **Never used for fixes.** It is scored once, at the Phase 10 boundary (`ORTHRUS_HOLDOUT_UNSEAL=phase-10`), with totals only.
- (b) Claude writes both sets. Rejected. Whoever writes a synthetic log also decides its truth, so this would repeat the labeller-fixer overlap that ADR-0026 removed.
- (c) Real public logs. Rejected. None with LLM API traffic is available under a usable licence, and real logs would put third parties' addresses into the repository.
- (d) A seeded generator script. Rejected. Its author decides every scenario, so it is (b) with extra steps, and it would encode the detector's assumptions.

### O5. Formats in the corpora
- **(a) Squid native; Envoy JSON with documented keys; Zeek JSON; CoreDNS default. Chosen.**
  - **Envoy keys.** Envoy's JSON keys are chosen by whoever configures it. The corpora name each key after its operator, in lower case: `start_time`, `downstream_remote_address`, `authority`, `method`, `path`, `response_code`, `upstream_host`. The parser takes a key mapping, with this as its default.
  - **Zeek is JSON only** in this phase. The TSV header was not confirmed from a primary source, and Zeek documents JSON output.
  - **CoreDNS lines carry no timestamp** in the default format, so the ten-minute window cannot be read from a line. Each CoreDNS corpus file states, in the set's README, that it covers a capture shorter than ten minutes, and its labels treat the whole file as one window. The parser does the same and reports that a file had no timestamps.
  - **Squid `CONNECT` lines** carry `host:port` in the URL field. That is the request-target of `CONNECT` in RFC 9110 (authority-form). Squid's own documentation does not show this, so it is an assumption, to be checked against a real Squid log if one becomes available.
- (b) Zeek TSV as well. Deferred until its header is confirmed.

### O6. Scoring
- **Matching:** a finding matches a label when the file, the normalised source, the kind and the endpoint class are the same. Line numbers locate the label for the anchor check, but do not decide the match. A log's line order carries no meaning beyond time.
- **The attribute scored** is `endpoints`, by set equality.
- **The same scorer rules as before:** precision, recall and F1, with uncertain labels excluded (ADR-0007). Holdout runs are totals only. Results are stratified by log format, read from the file's directory.

## Decision

- **O1(a):** one label per log file, source and endpoint class.
- **O2:** K6 positives are two or more contacts within ten minutes to one class's API hosts. Lookalikes, non-API provider hosts and single contacts are negatives. A source the log cannot identify is uncertain.
- **O3:** K7 rules as above, with no corpus this phase.
- **O4(a):** dev by Claude. The holdout's logs and labels come from the independent labeller, committed unchanged, and are scored once with totals only. This needs the operator's confirmation, and the operator runs the labeller.
- **O5(a):** the formats as listed.
- **O6:** matching by file, source, kind and class.

**Label format.** `bench/scorer/labels.schema.json` gains:
- `runtime_observed` and `wellknown_card` as kinds;
- rules `D1.K6` and `D1.K7`;
- the attributes `source`, `endpoint_class` and `endpoints`.

`bench/labels.py` maps the new kinds to their rules and lists `bench/runtime/*/labels.yaml` among the label files, so the existing integrity tests cover the runtime sets.

## Consequences

- **The runtime holdout depends on the operator** running the labeller. Until it is supplied, P10-A5 cannot be scored, and the phase cannot close.
- **The holdout's logs are vendored** in the repository. They are synthetic and small, and contain no third-party data. The "fetched, not vendored" rule (§0.11) applies to the real-code OSS holdout.
- **What the corpora do and don't measure:** how well the parsers and matcher reproduce a written definition on logs written to exercise it. They do not measure performance on real traffic. The README says so.
- **The ten-minute window and the two-contact threshold are part of the K6 definition.** Changing either means relabelling, and needs a new ADR.

## Sources

- BUILD_PROMPT §0.11, §5.6, §5.7, §10 Phase 10; ADR-0001 Appendix A.6 and A.7; ADR-0002 (D1 to D4, K6, K7 outline); ADR-0007 (corpus sets, scorer); ADR-0026 O1(a) (independent labeller).
- Squid, log format (native fields): https://wiki.squid-cache.org/Features/LogFormat (accessed 2026-12-14); `logformat` directive (built-in `squid` definition): http://www.squid-cache.org/Doc/config/logformat/ (accessed 2026-12-14); Squid FAQ, logs (`TUNNEL` result, `CONNECT` method): https://wiki.squid-cache.org/SquidFaq/SquidLogs (accessed 2026-12-14).
- Envoy, access logging and command operators: https://www.envoyproxy.io/docs/envoy/latest/configuration/observability/access_log/usage and https://www.envoyproxy.io/docs/envoy/latest/configuration/advanced/substitution_formatter (accessed 2026-12-14).
- Zeek, `DNS::Info`, `HTTP::Info`, `SSL::Info` and JSON logs: https://docs.zeek.org/en/master/scripts/base/protocols/dns/main.zeek.html, https://docs.zeek.org/en/master/scripts/base/protocols/http/main.zeek.html, https://docs.zeek.org/en/master/scripts/base/protocols/ssl/main.zeek.html, https://docs.zeek.org/en/master/logs/dns.html (accessed 2026-12-14).
- CoreDNS, `log` plugin: https://coredns.io/plugins/log/ (accessed 2026-12-14).
- RFC 9110, HTTP Semantics, §9.3.6 CONNECT (authority-form request target): https://www.rfc-editor.org/rfc/rfc9110#section-9.3.6

## Status

Proposed, 2026-12-14 (Phase 10). O4(a) awaits the operator's confirmation; the rest is accepted with this ADR.
