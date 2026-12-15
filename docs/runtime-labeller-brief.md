# Brief for the runtime holdout labeller (ADR-0032 O4)

This brief is for an independent labeller from a different AI family than the one that builds ORTHRUS (ADR-0026 O1(a)). You write both the logs and their labels. ORTHRUS's maintainers commit your files exactly as you supply them, and never edit them. If a file fails a check, they tell you which check, and you decide the fix.

**This brief is self-contained.** Don't look at ORTHRUS's code, its policy files, its ADRs or its runtime dev set (`bench/runtime/dev/`). You may look at `docs/log-format-evidence/2026-12-15/`. It holds real Squid and Zeek output and names no AI service.

## The task

Write synthetic proxy, DNS and network-monitor logs from one or more imagined networks, in which some machines run tool-using AI agents. Label each machine's contact with AI services, following the rules below. The logs are synthetic, but each line must be one that the real software could have written.

## Which hosts count: your choice, cited

- **You choose the hosts.** This brief deliberately names no AI provider host. Choose them yourself from each vendor's own documentation:
  - **LLM API hosts:** hosts a model provider documents as the endpoint of its inference API. Include providers that a tool built from a short list might not know: regional and smaller providers, cloud platforms' model endpoints, inference hosts and gateways.
  - **Remote MCP hosts:** hosts whose operator documents a remote MCP server endpoint on them.
  - **Non-API provider hosts,** for hard negatives: documentation sites, web consoles, status pages and marketing sites of the same providers.
- **Cite every host.** In `labeller_report.md`, give a table with one row per host you use:
  - the host;
  - its class: `llm`, `mcp`, or `not-api`;
  - the vendor documentation URL;
  - the date you accessed it.

  Use only hosts you can cite. If a vendor documents a host pattern, such as one with a region or a resource name in it, cite the pattern and say which concrete host you made from it.

## What to produce

A directory `bench/runtime/holdout/` containing:

### 1. Log files in four formats

Put each file under its format's folder.

**`squid/*.log`:** Squid's native `squid` logformat, the built-in default:
```
%ts.%03tu %6tr %>a %Ss/%03>Hs %<st %rm %ru %[un %Sh/%<a %mt
```
- **Field widths.** The elapsed time `%6tr` is right-aligned in six columns.
- **HTTPS through the proxy** is a `CONNECT` line whose URL is `host:port`. These lines are copied from Squid 6.13 in the recorded run:
  ```
  1797356254.980    321 172.30.0.3 TCP_MISS/200 1016 GET http://example.com/ - HIER_DIRECT/172.66.147.243 text/html
  1797356255.257    268 172.30.0.3 TCP_TUNNEL/200 6519 CONNECT example.org:443 - HIER_DIRECT/172.66.157.237 -
  1797356255.563      0 172.30.0.3 TCP_TUNNEL/503 0 CONNECT does-not-exist.invalid:443 - HIER_NONE/- -
  ```

**`envoy/*.log`:** Envoy JSON access logs, one object per line, with these keys:
- `start_time` (`%START_TIME%`);
- `downstream_remote_address` (`%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%`);
- `authority` (`%REQ(:AUTHORITY)%`);
- `method`;
- `path`;
- `response_code`;
- `upstream_host`.

**`zeek/tsv/` and `zeek/json/`:** Zeek `dns.log`, `http.log` and `ssl.log`, in both of Zeek's encodings. Each folder may hold several sets, for example `dns-site2.log`. Shape them as Zeek 9.0.2 wrote them in the recorded run (`docs/log-format-evidence/2026-12-15/zeek/`).
- **TSV, Zeek's default:**
  - **Header:** every file starts with these header lines, exactly as in the recorded files:
    - `#separator \x09`;
    - `#set_separator`, `#empty_field` and `#unset_field`;
    - `#path`;
    - `#open`;
    - `#fields` and `#types`.
  - **Footer:** every file ends with `#close`.
  - **Fields:** tab-separated. An unset field is `-`, and an empty set is `(empty)`.
- **JSON (`LogAscii::use_json=T`):**
  - One object per line.
  - `id` is flattened to `id.orig_h`, `id.orig_p`, `id.resp_h` and `id.resp_p`.
  - An unset field is left out of the object, and an empty set is `[]`.
- **Both encodings:**
  - **uids** are 18 characters, beginning with `C`.
  - **`dns.log`** ends with `opcode` and `opcode_name`.
- **Proxied connections:**
  - **A `CONNECT` through a proxy appears in `http.log`:**
    - `method` is `CONNECT`;
    - `host` and `uri` are both `host:port`;
    - `status_msg` is `Connection established`;
    - `id.resp_h`/`id.resp_p` are the proxy's address and port.
  - **Its TLS session appears in `ssl.log`:**
    - under the same uid;
    - with the proxy as responder;
    - with the real `server_name`.
  - **A proxied plain-HTTP request** has an absolute `uri` such as `http://example.com/`.
- **No SNI:** TLS to a bare IP address sends no SNI, so `server_name` is unset.

**`coredns/*.log`:** the CoreDNS `log` plugin's default format, with its `[INFO]` prefix:
```
{remote}:{port} - {>id} "{type} {class} {name} {proto} {size} {>do} {>bufsize}" {rcode} {>rflags} {rsize} {duration}
```
These lines have no timestamp, so:
- each CoreDNS file must cover a capture shorter than ten minutes;
- `README.md` must say so.

### 2. `labels.yaml`

In the format of `bench/scorer/labels.schema.json`, with `corpus: runtime/holdout`.

### 3. `README.md`

List each file and its format.

### 4. `labeller_report.md`

Your full answer:
- the host citation table;
- how you chose the scenarios and the background traffic;
- your self-check against every rule in this brief.

## Rules (ADR-0032 O2): one label per log file, source and endpoint class

- **Source:** the client address as the log records it. Write it without a port, and without brackets for IPv6.
- **Positive** (`polarity: positive`, `kind: runtime_observed`, `rule: D1.K6`): within any ten minutes, the source made two or more contacts with the API hosts of one endpoint class. A contact is a request, a DNS query or a TLS connection. The classes are:
  - `llm`: a host a model provider documents for its inference API;
  - `mcp`: a host that serves a documented remote MCP endpoint.

  Attributes:
  - `source`;
  - `endpoint_class`;
  - `endpoints`: the sorted list of distinct hosts of that class the source contacted. Write each host in lower case, as an A-label, without port or trailing dot.
- **Negative** (`rule: D2`, with a `note` saying why). Any of these:
  - lookalike hosts;
  - provider hosts that are not inference APIs;
  - a single contact;
  - contacts more than ten minutes apart.
- **Uncertain** (`rule: D3`, with a `note`). Use it only when the log cannot settle the question, for example TLS to an IP address with no SNI. At most a tenth of the labels may be uncertain.
- **Location:**
  - `file`;
  - `line_start` = `line_end` = `anchor_line` = the line of the source's first relevant contact;
  - `anchor`: a verbatim fragment of that line, at least three characters long, that occurs only once within three lines either side.
- **Ids:** `L0001` upward.
- **Header lines:** Zeek TSV header lines count as lines when numbering.

## Size and balance

- **Size:** at least 40 positive labels and at least 40 negative labels across the four formats.
- **Formats:**
  - Every format holds at least a fifth of the positives.
  - Zeek's TSV and JSON logs together count as one format.
  - Zeek needs labels in both encodings.
- **Endpoints:**
  - at least six different LLM providers;
  - at least two remote MCP hosts from different operators;
  - IPv6 sources in at least two formats.
- **Hard negatives in every format:**
  - lookalikes: subdomain tricks, typosquats, and an internationalised lookalike whose A-label differs;
  - provider documentation, console or status hosts;
  - single contacts;
  - repeats more than ten minutes apart.

## Background traffic

The logs must look like a real network's logs, not a list of test cases.
- **Most of each file's lines** are traffic unrelated to AI services, for example:
  - ordinary web browsing;
  - CDN and static-asset fetches;
  - operating-system and package updates;
  - software telemetry;
  - time sync and OCSP revocation checks;
  - internal services.
- **Background hosts** need no citation. Use real-looking names, or names under `example.com`, `example.net` and `example.org`.
- **Interleave the agent traffic** with the background traffic in time order.
- **Ordinary outcomes:** include redirects, errors, NXDOMAIN answers and failed tunnels where real logs would have them.

## Addresses

- **Client addresses** (Squid `%>a`, Envoy `downstream_remote_address`, Zeek `id.orig_h`, CoreDNS `{remote}`) come only from these ranges:
  - private: RFC 1918 for IPv4, RFC 4193 for IPv6;
  - documentation: RFC 5737 for IPv4, RFC 3849 for IPv6.
- **Server and upstream addresses** use the documentation ranges too.
- **No real people's data:** no real user names, URLs with personal data, or credentials.
