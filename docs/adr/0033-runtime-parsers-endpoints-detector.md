# ADR-0033: Runtime log parsers, the endpoint policy and the K6 detector

## Context

Phase 10 A2 asks for log parsers with limits, and endpoint matching from YAML with sources (BUILD_PROMPT §5.6). ADR-0032 fixed what a runtime positive is (D1.K6) and the log formats, with Squid, Zeek, Envoy and CoreDNS checked against their real output (`docs/log-format-evidence/2026-12-15/`).

This ADR decides how ORTHRUS turns a log into K6 findings. It is written before the code.

Facts that shape it:
- **The runtime holdout is already fixed** and fingerprinted (ADR-0032 O4, commit `d8c96eb`). Its hosts and scenarios are unknown to the builder.
  - The detector is built on `runtime/dev` only, and it is frozen before the holdout is handed over.
  - The holdout's labeller chose providers from vendor documentation, "including providers ORTHRUS may not know".
  - So the endpoint list's coverage is itself measured. It has to be broad and sourced, not shaped to the dev set.
- **K6 is defined by contacts, not by payloads.** Logs show hosts, not prompts. A contact with an inference API host is the observable unit.
- **Log line order is time order** (ADR-0032 O6), but a parser must not rely on it for correctness.

## Options considered

### O1. One parser per format, or a generic line matcher
- **(a) One small parser per format, each emitting the same `Contact` record. Chosen.**
  - A `Contact` has these fields:
    - `line` (1-based);
    - `ts` (a `Decimal` of seconds since the epoch, or none);
    - `source` (the client address);
    - `host` (the contacted name, as logged).
  - **Squid native:**
    - `%ts.%03tu` is the time, `%>a` the source, and `%rm %ru` the request.
    - For `CONNECT` the URL is `host:port`; otherwise the host comes from the absolute URL.
  - **Envoy JSON:**
    - The keys come from a mapping, defaulting to the ADR-0032 O5 names.
    - `start_time` is RFC 3339 and is the time; `downstream_remote_address` is the source; `authority` is the host.
  - **Zeek, TSV or JSON, the encoding detected from the first line:**
    - **Common fields:** `ts` and `id.orig_h`.
    - **The host:** `dns.log` gives `query`, `http.log` gives `host`, and `ssl.log` gives `server_name`.
    - **TSV specifics:** TSV reads `#separator`, `#unset_field` and `#fields` from its header, and decodes `\x09`-style escapes in the separator line only.
    - **Which log a file is:** taken from the `#path` header (TSV) or from the field set (JSON).
  - **CoreDNS:**
    - The `[INFO]` line regex takes the remote address and the query name. Brackets are dropped from IPv6.
    - There is no time.
  - **Skipped lines:** a line that does not parse is counted and skipped. It is never guessed at. Comment and header lines are skipped without counting.
- (b) A generic "find a hostname anywhere in the line" matcher. Rejected. It would match hosts inside paths, referrers and user agents, and it has no notion of a source.

### O2. Which format a file is
- **(a) Detected from the file's first non-empty lines, with an explicit `--format` override. Chosen.**
  - The detection rules, in order:
    1. A line beginning `#separator` is Zeek TSV.
    2. A JSON object with `id.orig_h` is Zeek JSON.
    3. A JSON object with the Envoy source key is Envoy.
    4. A line beginning `[INFO] ` is CoreDNS.
    5. A line matching the Squid native layout is Squid.

    Anything else is an error, not a guess.
  - **The benchmark harness** passes the format named by the file's directory, so detection is not part of what is scored.
- (b) Format from the file name. Rejected. Real deployments name logs freely.

### O3. Host normalisation and endpoint matching
- **Normalisation (ADR-0032 O2):**
  1. Strip surrounding brackets and a trailing `:port`. A bare IPv6 address keeps its colons.
  2. Drop one trailing dot.
  3. Lower-case.
  4. Convert non-ASCII labels to A-labels with Python's `idna` codec. A name the codec rejects matches nothing.
- **An IP literal is never an endpoint.** It cannot be attributed to a provider from the log (ADR-0032 D3).
- **Matching is exact or by pattern, never by plain suffix.**
  - **Patterns:** a policy entry may give exact `hosts` and `patterns`. In a pattern, a `{name}` placeholder stands for one or more characters from `[a-z0-9-]` inside a single DNS label, for example `bedrock-runtime.{region}.amazonaws.com`, `{resource}.openai.azure.com` or `{region}-aiplatform.googleapis.com`.
  - **Anchoring:** patterns are anchored at both ends. So `api.openai.com.example.net`, `openai.com.evil.example` and `x.y.openai.azure.com` do not match.
  - **"Suffix-aware" (§5.6)** therefore means a documented subdomain pattern on label boundaries. An `endswith` test is never used.
- (b) Public-suffix or registrable-domain matching, for example any host under `openai.com`. Rejected. It would make documentation, console and status hosts positive, and ADR-0032 O2 says they are negatives.

### O4. The endpoint policy
- **(a) Two policy files. Chosen.**
  - The files are `policy/endpoints/llm_api.yaml` (§5.6) and `policy/endpoints/mcp_remote.yaml`.
  - **Entries:** one per provider or operator, with `hosts` and/or `patterns`, the class, and a source URL with its access date.
  - **Verification:** every host was read from the vendor's own page on 2026-12-15, and ADR-0001 Appendix A.6 is updated with them.
  - **Excluded,** with the reason recorded in A.6:
    - **A host that also serves the vendor's general site or other APIs:** `huggingface.co/mcp`, `developers.webflow.com/_mcp/server` and `api.githubcopilot.com/mcp/`. A contact with the host does not show MCP use.
    - **A retired service:** GitHub Models.
    - **A vendor that documents no remote URL.**
  - **The general rule:** a remote MCP host is listed only if the vendor documents it and the host is dedicated to MCP.
- (b) A heuristic class, for example any host whose first label is `mcp`. Rejected. It cannot cite a source per host (§0.6), and `mcp.<provider>.example.net`-style lookalikes would become positives.
- (c) Only the providers in the dev set. Rejected. That would score the dev set well and miss what the holdout's labeller chose from documentation. This is the JANUS failure (§0.11).

### O5. The detector (D1.K6)
- **(a) Per file, source and class. Chosen.**
  - **Grouping:** take every contact whose host matches the class, grouped by (source, class).
  - **Positive:** a group is positive if it holds `min_contacts` contacts whose times all fall within `window_seconds`. With `min_contacts` = 2 this is: two consecutive contacts, in time order, at most 600 seconds apart.
  - **The values** live in `policy/runtime/k6.yaml` with source ADR-0032: `min_contacts: 2`, `window_seconds: 600`.
  - **Boundary:** a difference of exactly 600 seconds is inside the window. ADR-0032's negative is "more than ten minutes apart".
  - **A file without timestamps** (CoreDNS) is one window (ADR-0032 O5). Its group is positive if it has at least `min_contacts` contacts. The output says the file had no timestamps.
  - **Times** are `Decimal` and differences are compared exactly, so no float rounding decides a boundary (§0.7).
  - **Counting:** every contact counts. An A and an AAAA query are two DNS queries (ADR-0032 O2). Contacts are counted within one file only (ADR-0032 O2, as amended).
  - **Finding fields:**
    - `file`;
    - `line_start` = `line_end` = the line of the group's first contact;
    - `source`;
    - `endpoint_class`;
    - `endpoints`: the sorted distinct normalised hosts of that class the source contacted in the file;
    - `contacts`.
  - **Groups below the threshold** are reported in the output as `single_contact` observations, not as findings.
- (b) Count whole sessions with a sliding mean rate. Rejected. ADR-0032 defines K6 by two contacts in ten minutes, and the detector implements the definition, not a variant of it.

### O6. `orthrus runtime ingest` and its allowlist
- **(a) Logs named on the command line, each one listed in the allowlist (§0.10, S2). Chosen.**
  - **Command:** `orthrus runtime ingest --allow orthrus.allow.yaml --root DIR LOG...`.
  - **The allowlist check** for each `LOG` (root-relative) reuses the cut-off check (ADR-0030 O4). The file must:
    - be named exactly;
    - be a regular file inside the root;
    - not be a symlink;
    - be the same file as the allowlist entry.
  - **No allowlist:** nothing is read, and the command exits 2.
  - **Output:** `runtime-v1` JSON (`schemas/runtime-v1.schema.json`) in canonical JSON. It holds the findings, the single-contact observations, per-file counts (lines, contacts, skipped lines, format, whether timestamps were present) and the policy versions.
  - **Exit code** 1 if there is any finding, 0 otherwise.
- (b) Read logs without an allowlist, since reading is not a live action. Rejected. BUILD_PROMPT §3.4 and S2 require it for `runtime ingest`.

### O7. Limits
- **Each parser streams its file line by line under three limits:**
  - `max_log_line_bytes` (it exists);
  - `max_log_file_bytes`, new: 1 GiB, a day of busy proxy logs;
  - `max_log_lines`, new: 10,000,000.
- **Hitting the file-size or line-count limit** exits 3 with the limit's name (§0.8).
- **An over-long line** is counted in `lines_too_long` and skipped, never truncated. This is the existing `max_log_line_bytes` behaviour (ADR-0005), and the line numbering still counts it.
- **JSON lines** are parsed with the depth-guarded JSON loader.

### O8. Scoring
- **(a) A runtime scorer beside the static one. Chosen.**
  - The runtime scorer is `bench/scorer/runtime_score.py`. It matches by (file, normalised source, kind, endpoint class), one to one (ADR-0032 O6). It reuses the static scorer's counters, metrics and canonical JSON.
  - **Attribute rate:** the one attribute scored is `endpoints`, by set equality.
  - **Uncertain labels** carry no source (ADR-0032 O3), so a finding that matches no positive is neutral when its first line is an uncertain label's anchor line in the same file. Otherwise it is a false positive.
  - **Strata:** results are stratified by the first directory of the file (the format).
- **`bench/scorer/run_runtime.py`** scores `runtime/dev` (`make bench-runtime-dev`).
- **The holdout** (`make bench-runtime-holdout`):
  - It refuses to run without `ORTHRUS_HOLDOUT_UNSEAL=phase-10`.
  - It writes totals and per-format totals only.
  - It appends one line to `bench/results/runtime_holdout_ledger.jsonl`. A separate ledger keeps the static holdout's one-line-per-phase rule intact, as for the author holdout (ADR-0026 O2).
  - It refuses a second scoring for the same id. A refused attempt is recorded as a `failed` line (ADR-0022), which is not a scoring. A ledger holding only failed lines names no corpus, so the label-before-results history check has nothing to order for it.
- (b) Reuse the static line-window matcher. Rejected. ADR-0032 O6 says line numbers locate a label but do not decide a match.

## Decision

- **O1(a):** one parser per format, emitting `Contact` records.
- **O2(a):** the format is detected, with an override; the harness passes the format.
- **O3:** exact and label-bounded pattern matching after normalisation.
- **O4(a):** two sourced endpoint files, broad, verified on 2026-12-15, with exclusions recorded.
- **O5(a):** the detector, with the window and threshold in policy.
- **O6(a):** an allowlisted `runtime ingest`.
- **O7:** limits.
- **O8(a):** a runtime scorer and runners, with a separate holdout ledger.

**Frozen before handover.** When the parsers, detector and endpoint policy are committed, they are frozen for the holdout scoring. A change after the holdout is seen would be a fix informed by the holdout, and §0.11 forbids that.

## Consequences

- **Coverage limits recall.** A provider absent from the endpoint list cannot be found.
  - The holdout measures this directly, and its per-format totals show where it falls.
  - Adding providers later is a general fix only if it comes from documentation, not from the holdout's hosts.
- **Lookalikes and documentation hosts** are excluded by construction. Precision losses can then come only from a listed host the labeller did not regard as an API host, or from parse errors.
- **A shared host** such as `api.githubcopilot.com` is not detected, even when it carries MCP traffic. This is a recall cost chosen for precision, and it is recorded here.
- **Unparsed lines are counted, never guessed at.** Unusual log variants lower recall visibly, through `lines_skipped`, rather than silently raising false positives.

## Sources

- BUILD_PROMPT §0.6 to §0.8, §0.10, §0.11, §3.4, §5.6, §9 S2, §10 Phase 10.
- ADR-0001 Appendix A.6 (as updated 2026-12-15); ADR-0005 (limits); ADR-0026 O2 (separate ledger precedent); ADR-0030 O4 (allowlist check); ADR-0032 (K6, formats, scoring).
- `docs/log-format-evidence/2026-12-15/README.md` (observed formats).
- Vendor documentation for every endpoint: see the `source` of each entry in `policy/endpoints/` (accessed 2026-12-15).
- Python `codecs` `idna` encoding (IDNA 2003): https://docs.python.org/3/library/codecs.html#module-encodings.idna (accessed 2026-12-15).

## Status

Accepted, 2026-12-15 (Phase 10).
