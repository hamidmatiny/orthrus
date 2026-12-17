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
- **Log formats were checked against primary documentation, and all four against their real output:**
  - Squid's built-in `squid` logformat is `%ts.%03tu %6tr %>a %Ss/%03>Hs %<st %rm %ru %[un %Sh/%<a %mt`.
  - Envoy's JSON access logs use arbitrary keys filled by command operators, for example `%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%` and `%REQ(:AUTHORITY)%`.
  - Zeek writes `dns.log`, `http.log` and `ssl.log`, with one JSON object per line when `LogAscii::use_json=T`, and flattens `id` to `id.orig_h` and the like.
  - CoreDNS's `log` plugin writes `{remote}:{port} - {>id} "{type} {class} {name} {proto} {size} {>do} {>bufsize}" {rcode} {>rflags} {rsize} {duration}`, printed with an `[INFO]` prefix.
  - **Local runs on 2026-12-15 recorded what Squid 6.13, Zeek 9.0.2, Envoy 1.40.2 and CoreDNS 1.15.0 really write** (`docs/log-format-evidence/2026-12-15/`, with image digests, client scripts and capture hashes). What it settled:
    - **Squid `CONNECT`:** logs its URL as `host:port`, for example `TCP_TUNNEL/200 6519 CONNECT example.org:443 - HIER_DIRECT/172.66.157.237 -`. A `CONNECT` to a name that does not resolve logs `TCP_TUNNEL/503 0 ... HIER_NONE/- -`.
    - **Zeek's default output is TSV.** Each log has these header lines:
      - `#separator \x09`, `#set_separator`, `#empty_field (empty)`, `#unset_field -` and `#path`;
      - `#open`;
      - `#fields` and `#types`.

      It ends with `#close`.
    - **Zeek JSON leaves unset fields out of the object.**
    - **Zeek 9.0.2's `dns.log`** ends with `opcode` and `opcode_name`.
    - **Zeek uids** are 18 characters.
    - **A proxied `CONNECT`:**
      - In `http.log`, `host` and `uri` are both `host:port`, and `status_msg` is `Connection established`.
      - Its TLS session appears in `ssl.log` under the same uid, with the proxy as responder and the real `server_name`.
    - **A proxied `GET`** has an absolute `uri`.
    - **Envoy JSON:**
      - It writes keys in sorted order.
      - `response_code` is a JSON number, and `start_time` is RFC 3339 UTC with milliseconds.
      - `upstream_host` is `ip:port`, or `null` when no upstream was chosen.
      - An IPv6 client has no brackets.
      - `%REQ(:AUTHORITY)%` logs the authority as Envoy forwarded it: the client's host with no rewrite, the rewritten host with `host_rewrite_literal`.
    - **CoreDNS:**
      - It writes the documented fields, with no timestamp.
      - An IPv6 client is in brackets, the query name keeps its trailing dot, and `{do}` is `true` or `false`.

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
  - **Contacts are counted within one log file.** Each file is labelled and scored on its own (O1).
    - One call can leave a line in several files: a DNS query in `dns.log` and the TLS session in `ssl.log`. It is then one contact in each file, never two in one.
    - A proxied `CONNECT` and the TLS session inside it share a uid in Zeek, but sit in different files (`http.log` and `ssl.log`), so the same holds.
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
- **(a) `runtime/dev`: Claude writes the logs and labels, as for `bench/dev` (ADR-0007). `runtime/holdout`: the independent labeller writes both the logs and the labels (ADR-0026 O1(a)). Chosen; approved by the operator on 2026-12-15 with the conditions below.**
  - **The dev set** may guide fixes. It covers:
    - Squid native, Envoy JSON, Zeek TSV and JSON (`dns`, `http`, `ssl`), and CoreDNS logs;
    - several providers;
    - remote MCP hosts;
    - lookalikes, single contacts, an internationalised name, and IPv6 sources.
  - **The holdout:**
    - **Written by the labeller from a written brief** (`docs/runtime-labeller-brief.md`): the four formats, balanced across formats and providers, with the same kinds of hard negatives.
      - **CoreDNS is exempt from the "repeats more than ten minutes apart" negative only** (amended 2026-12-15, after the architect's review of the brief). A CoreDNS file has no timestamps and must cover less than ten minutes (O5), so that negative cannot occur in it. Every other hard negative still applies.
    - **Conditions set by the operator on approval (2026-12-15), and written into the brief:**
      - **(a) No host list from ORTHRUS's policy.** The brief names no provider host. The labeller chooses LLM and MCP provider API hosts from vendor documentation, including providers ORTHRUS may not know, and cites each one with a URL and an access date. This keeps the holdout from measuring only the hosts ORTHRUS already lists.
      - **(b) Realistic background traffic.** The logs include ordinary web, CDN, software-update and telemetry traffic, not only test cases.
      - **(c) A minimum size:** at least 40 positive and at least 40 negative labels across the four formats.
      - **(d) Client addresses** only from private ranges (RFC 1918, RFC 4193) and documentation ranges (RFC 5737, RFC 3849).
    - **The architect reviews the brief** before the labeller receives it.
    - **Two steps (operator, 2026-12-15):**
      1. The labeller sends only the host citation table. The architect checks it.
      2. After approval, the labeller sends the generator script and `labeller_report.md`.
    - **The deliverable is a generator script** (operator, 2026-12-15):
      - **One self-contained Python 3 script:** standard library only, no network, and deterministic. Any randomness comes from a fixed seed.
      - **What it writes:** the complete `bench/runtime/holdout/` (logs, `labels.yaml`, `README.md`) under the current directory.
      - **Line numbers** are computed by the script, not counted by hand.
      - **`labeller_report.md`** stays a separate written answer.
      - **Why a script:** a script makes the line numbers and anchors exact, and the corpus can be reproduced. Unlike rejected option (d), the script's author is the independent labeller, not Claude.
    - **Byte-for-byte.** The operator supplies the script, its output and the report. Claude commits the script and its output together, unchanged.
    - **Validated first.** Before committing, Claude:
      - reads the script;
      - checks that it imports only the standard library and opens no network connection;
      - runs it twice with `python3 -I` in empty temporary directories;
      - checks that both runs give the supplied files, SHA-256 for SHA-256;
      - runs every label check: the schema, the semantic checks and the anchor check.

      On any error Claude lists it and stops, without fixing anything.
    - **Fixed before the detector, and unseen during development** (operator, 2026-12-15):
      - The labeller (Grok, xAI) finished the holdout, and the operator's architect checked it, on 2026-12-15. This was before the runtime parsers, detector and policy were written.
      - The operator holds the files outside the repository until the detector and its policy are committed and frozen.
      - Only SHA-256 fingerprints of `generate_holdout.py`, `labeller_report.md` and `output_sha256.txt` are committed, in `bench/runtime/holdout-fingerprints.yaml` (commit `d8c96eb`).
      - Claude had no access to the holdout's hosts, scenarios, logs, labels or report during development, and builds on `runtime/dev` only.
    - **At handover,** Claude:
      1. checks each file against its fingerprint;
      2. reads the script;
      3. runs it twice with `python3 -I`;
      4. compares the output with `output_sha256.txt`;
      5. runs the label checks;
      6. commits everything unchanged;
      7. scores the holdout once, totals only.
    - **Never used for fixes.** It is scored once, at the Phase 10 boundary (`ORTHRUS_HOLDOUT_UNSEAL=phase-10`), with totals only.
    - **After the score** (operator, 2026-12-16, written before any score exists):
      - The result is recorded as it is, totals only: in `bench/results/runtime_holdout_ledger.jsonl`, in this ADR and in `CHANGELOG.md`.
      - The detector (ADR-0033, frozen at commit `044d077`) and the policy under `policy/endpoints/` and `policy/runtime/` are not changed in Phase 10 in response to the score.
      - If the misses suggest a fix, it is written up as a proposal for a later phase. The proposal states that this holdout cannot validate it, because the holdout has already been seen through its score. Validating a fix needs a new holdout fixed before the fix.
      - Tests never write to the committed `bench/results/`. An autouse guard in `tests/conftest.py` fails any test that changes a file there, and the runner tests use a temporary repository and ledger.
    - **Coverage limits of this holdout** (operator, 2026-12-17, written after the label checks and before the holdout is scored). The label checks found these properties of the handed-over set:
      - Every positive is exactly two contacts, to two different hosts, a few seconds apart (CoreDNS lines carry no time).
      - No source mixes endpoint classes.
      - Every Squid positive is a `CONNECT` line.
      - Zeek `dns.log` holds only positives, and Zeek `http.log` only negatives.
      - MCP is 7 of the 80 positives; the other 73 are LLM.

      The result therefore measures detection on these simple cases, not on realistic traffic. It says nothing about longer or interleaved sequences, mixed-class sources, plain-HTTP Squid positives, Zeek HTTP positives or a balanced MCP share. A harder runtime holdout is a later item in `docs/todo.md`. This note is recorded next to the result in `CHANGELOG.md`.
    - **Result** (scored once on 2026-12-17, phase id `phase-10`, at commit `fb54c9e`, after the coverage note above in `109255e`; totals only, copied from the ledger line):

      | Stratum | Positive labels | Negative labels | TP | FP | FN | Precision | Recall | F1 |
      |---|---|---|---|---|---|---|---|---|
      | All | 80 | 57 | 67 | 0 | 13 | 1.0000 | 0.8375 | 0.9116 |
      | Squid | 16 | 12 | 15 | 0 | 1 | 1.0000 | 0.9375 | 0.9677 |
      | Envoy | 16 | 12 | 14 | 0 | 2 | 1.0000 | 0.8750 | 0.9333 |
      | Zeek | 32 | 24 | 24 | 0 | 8 | 1.0000 | 0.7500 | 0.8571 |
      | CoreDNS | 16 | 9 | 14 | 0 | 2 | 1.0000 | 0.8750 | 0.9333 |

      Endpoints attribute: 67 assessed, 67 matched. No uncertain labels.

      It is recorded as it is. The detector and policy are unchanged in Phase 10. The ledger holds totals only, so it does not say which positives were missed, and the misses are not inspected label by label. Any fix for them is a proposal for a later phase, designed from the dev sets, and this holdout cannot validate it. Read with the coverage limits above: these numbers describe simple cases, not realistic traffic.
- (b) Claude writes both sets. Rejected. Whoever writes a synthetic log also decides its truth, so this would repeat the labeller-fixer overlap that ADR-0026 removed.
- (c) Real public logs. Rejected. None with LLM API traffic is available under a usable licence, and real logs would put third parties' addresses into the repository.
- (d) A seeded generator script written by Claude. Rejected. Its author decides every scenario, so it is (b) with extra steps, and it would encode the detector's assumptions.

### O5. Formats in the corpora
- **(a) Squid native; Envoy JSON with documented keys; Zeek default TSV and Zeek JSON; CoreDNS default. Chosen.**
  - **Envoy keys.** Envoy's JSON keys are chosen by whoever configures it.
    - The corpora name each key after its operator, in lower case: `start_time`, `downstream_remote_address`, `authority`, `method`, `path`, `response_code`, `upstream_host`. The parser takes a key mapping, with this as its default.
    - Lines are shaped as Envoy 1.40.2 wrote them in the recorded run.
    - The corpora assume an egress gateway with no host rewrite, so `authority` is the host the client asked for.
  - **Zeek in both encodings.** TSV is Zeek's default, and JSON is a common setting. Each set holds Zeek logs in `zeek/tsv/` and `zeek/json/`, shaped as the recorded run wrote them. Both count as one format for balance and stratification.
  - **CoreDNS lines carry no timestamp** in the default format, so the ten-minute window cannot be read from a line. Each CoreDNS corpus file states, in the set's README, that it covers a capture shorter than ten minutes, and its labels treat the whole file as one window. The parser does the same and reports that a file had no timestamps. For the same reason, a CoreDNS file cannot hold a "more than ten minutes apart" negative, and the brief exempts CoreDNS from that one requirement (2026-12-15).
  - **Squid `CONNECT` lines** carry `host:port` in the URL field, as Squid 6.13 wrote them in the recorded run. This is the authority-form request-target of RFC 9110.
- (b) Zeek JSON only. Rejected once the run showed the TSV header. TSV is Zeek's default, so a parser that reads only JSON would not read Zeek's default output.
- (c) Formats from documentation only. Rejected. The run found four differences from the first dev corpus, all in its Zeek logs, and all of which documentation alone had not caught:
  - the `CONNECT` host in `http.log`;
  - the tunnelled TLS in `ssl.log`;
  - the `dns.log` opcode fields;
  - the uid length.

  The Envoy and CoreDNS runs found no difference from the dev corpus. They recorded facts that the brief now states from observation:
  - Envoy's key order, `null` and authority after a rewrite;
  - CoreDNS's bracketed IPv6 clients.

### O6. Scoring
- **Matching:** a finding matches a label when the file, the normalised source, the kind and the endpoint class are the same. Line numbers locate the label for the anchor check, but do not decide the match. A log's line order carries no meaning beyond time.
- **The attribute scored** is `endpoints`, by set equality.
- **The same scorer rules as before:** precision, recall and F1, with uncertain labels excluded (ADR-0007). Holdout runs are totals only. Results are stratified by log format, read from the file's directory.

## Decision

- **O1(a):** one label per log file, source and endpoint class.
- **O2:** K6 positives are two or more contacts within ten minutes to one class's API hosts, counted within one log file. Lookalikes, non-API provider hosts and single contacts are negatives. A source the log cannot identify is uncertain.
- **O3:** K7 rules as above, with no corpus this phase.
- **O4(a):** dev by Claude. The holdout's logs and labels come from the independent labeller, committed unchanged, and are scored once with totals only. Approved by the operator with conditions (a) to (d). The labeller works in two steps: the host table, then a deterministic generator script. The holdout was fixed, and fingerprinted, before the runtime detector was finished. Claude did not see it during development. The operator runs the labeller after the architect reviews the brief.
- **O5(a):** the formats as listed. All four are as recorded in the 2026-12-15 runs.
- **O6:** matching by file, source, kind and class.

**Label format.** `bench/scorer/labels.schema.json` gains:
- `runtime_observed` and `wellknown_card` as kinds;
- rules `D1.K6` and `D1.K7`;
- the attributes `source`, `endpoint_class` and `endpoints`.

`bench/labels.py` maps the new kinds to their rules and lists `bench/runtime/*/labels.yaml` among the label files, so the existing integrity tests cover the runtime sets.

## Consequences

- **The labeller's script is never linted or type-checked.** It is committed unchanged, so ruff (`extend-exclude`) and mypy (`exclude`) skip `bench/runtime/holdout/`, as they skip the other corpora (ADR-0007). It is still read before it is run, and it runs only with `python3 -I` in an empty temporary directory.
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
- **Local run, 2026-12-15:** `docs/log-format-evidence/2026-12-15/README.md`.
  - `ubuntu/squid@sha256:6a097f68bae708cedbabd6188d68c7e2e7a38cedd05a176e1cc0ba29e3bbe029` (Squid 6.13);
  - `zeek/zeek@sha256:3e411089767bdcb3c5e6c07c1326d8bbad95a7a5515c7fc345ca48373ca66366` (Zeek 9.0.2);
  - `envoyproxy/envoy@sha256:8de97e654644827d62afdbf7e1d3dc9fee01a8690d410dd1c63a30dc6b6cecbb` (Envoy 1.40.2);
  - `coredns/coredns@sha256:0a9d8c8ddf34347eb59aad9a8784f0710de88d6d112726d11d271f9bc6daca26` (CoreDNS 1.15.0);
  - `alpine@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc` (client).
- Operator decision on O4 with conditions (a) to (d), 2026-12-15. Operator revision of the deliverable (two steps, a generator script, per-file counting), later the same day.
- Address ranges: RFC 1918, RFC 4193, RFC 5737, RFC 3849.

## Status

Accepted, 2026-12-15 (Phase 10). Proposed 2026-12-14. The operator approved O4(a) on 2026-12-15 with conditions (a) to (d). O5 was revised the same day from the recorded Squid and Zeek run, then from the Envoy and CoreDNS run. O2 and O4 were revised for per-file counting and the generator deliverable. O4 was amended on 2026-12-15, after the architect's review: CoreDNS is exempt from the far-apart hard negative, because its files have no timestamps and cover less than ten minutes. The holdout was finished on 2026-12-15, before the runtime detector, and its fingerprints were committed while the operator holds the files. On 2026-12-16, before scoring, the operator fixed how the result is recorded and ruled out detector or policy changes in response to it within Phase 10.
