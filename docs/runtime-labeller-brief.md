# Brief for the runtime holdout labeller (ADR-0032 O4)

This brief is for an independent labeller from a different AI family than the one that builds ORTHRUS (ADR-0026 O1(a)).
- **You write the logs and their labels,** by way of a generator script.
- **ORTHRUS's maintainers never edit your files.** They commit your script and its output exactly as you supply them.
- **If a file fails a check,** they tell you which check, and you decide the fix.

**This brief is self-contained.** Don't look at ORTHRUS's code, its policy files, its ADRs or its runtime dev set (`bench/runtime/dev/`). You may look at two things:
- `docs/log-format-evidence/2026-12-15/`, which holds real Squid, Zeek, Envoy and CoreDNS output and names no AI service;
- `bench/scorer/labels.schema.json`, the label format.

## Two steps

1. **Step 1: the host table only.** Send the host citation table described below, and nothing else. The maintainers' architect checks every row against its source. Don't start step 2 until you hear that the table is approved.
2. **Step 2: the generator script and the report.** Send:
   - `generate_holdout.py`, described under "What to produce";
   - the output it writes;
   - `labeller_report.md`.

   Use only the hosts in the approved table.

## The task

Write synthetic proxy, DNS and network-monitor logs from one or more imagined networks, in which some machines run tool-using AI agents. Label each machine's contact with AI services, following the rules below. The logs are synthetic, but each line must be one that the real software could have written.

## Which hosts count: your choice, cited

- **You choose the hosts.** This brief deliberately names no AI provider host. Choose them yourself from each vendor's own documentation:
  - **LLM API hosts:** hosts a model provider documents as the endpoint of its inference API. Include providers that a tool built from a short list might not know: regional and smaller providers, cloud platforms' model endpoints, inference hosts and gateways.
  - **Remote MCP hosts:** hosts whose operator documents a remote MCP server endpoint on them.
  - **Non-API provider hosts,** for hard negatives: documentation sites, web consoles, status pages and marketing sites of the same providers.
- **Cite every host.** In step 1, send a table with one row per host you will use, and repeat it in `labeller_report.md`:
  - the host;
  - its class: `llm`, `mcp`, or `not-api`;
  - the vendor documentation URL;
  - the date you accessed it.

  Use only hosts you can cite. If a vendor documents a host pattern, such as one with a region or a resource name in it, cite the pattern and say which concrete host you made from it.

## What to produce

### The generator script

Write a single Python 3 script, `generate_holdout.py`.
- **What it writes.** Run as `python3 generate_holdout.py` in an empty directory, it writes the complete `bench/runtime/holdout/` under that directory:
  - the log files;
  - `labels.yaml`;
  - `README.md`.

  It refuses to overwrite a file that already exists. The maintainers commit the script as `bench/runtime/holdout/generate_holdout.py`, next to its output.
- **Self-contained:**
  - Python standard library only.
  - No network access.
  - No reading of other files.
  - No subprocesses.
  - No environment variables.
- **Deterministic:** every run writes the same bytes.
  - No wall-clock time.
  - No `hash()` of strings.
  - No set-iteration order.
  - If you use randomness, use one `random.Random(<fixed seed>)` instance with the seed written in the script.
  - Write files with `\n` line endings and UTF-8.
- **Labels are computed.** The script decides each scenario, writes the log lines in time order, and computes every label's `line_start`, `line_end`, `anchor_line` and `anchor` from the lines it wrote. Don't type line numbers by hand.
- **`labels.yaml` is plain text,** since there is no YAML library in the standard library. Quote every string.
- **Readable:** a reader should be able to find each scenario and see why each label has its polarity. Scenario tables and comments help.

**How the maintainers check it, before committing.** They:
1. read the script;
2. run it twice with `python3 -I` in empty temporary directories;
3. compare every output file by SHA-256, with each other and with the output you sent;
4. run the label checks: the schema, the rules below, and the anchor check.

Any difference or error is reported to you, and nothing is fixed on your behalf.

### What the script writes

The directory `bench/runtime/holdout/` contains:

### 1. Log files in four formats

Put each file under its format's folder. All four formats were checked against real output (`docs/log-format-evidence/2026-12-15/`). Shape your lines the same way.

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

**`envoy/*.log`:** Envoy JSON access logs from an egress gateway, one object per line, with these keys:
- `start_time` (`%START_TIME%`);
- `downstream_remote_address` (`%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%`);
- `authority` (`%REQ(:AUTHORITY)%`);
- `method` (`%REQ(:METHOD)%`);
- `path` (`%REQ(X-ENVOY-ORIGINAL-PATH?:PATH)%`);
- `response_code` (`%RESPONSE_CODE%`);
- `upstream_host` (`%UPSTREAM_HOST%`).

As Envoy 1.40.2 wrote them in the recorded run:
- **Keys** are in sorted order.
- **`response_code`** is a JSON number.
- **`start_time`** is RFC 3339 UTC with milliseconds.
- **`upstream_host`** is `ip:port`, or `null` when no upstream was chosen, for example `404` with no route.
- **An IPv6 client** is written without brackets.

The gateway in your scenarios does not rewrite the host, so `authority` is the host the client asked for. These lines are copied from the run:
```
{"authority":"svc.example.com","downstream_remote_address":"172.31.0.3","method":"POST","path":"/v1/items","response_code":405,"start_time":"2026-12-15T19:40:04.193Z","upstream_host":"172.66.147.243:80"}
{"authority":"other.example.net","downstream_remote_address":"fd00:31::3","method":"GET","path":"/","response_code":404,"start_time":"2026-12-15T19:40:04.524Z","upstream_host":null}
```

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
As CoreDNS 1.15.0 wrote them in the recorded run:
- **An IPv6 client** is in brackets.
- **The query name** keeps its trailing dot.
- **`{>do}`** is `true` or `false`.
- **`{>rflags}`** is a comma-separated flag list.
- **`{duration}`** ends in `s`.

These lines are copied from the run:
```
[INFO] 172.31.0.4:44932 - 33215 "A IN example.com. udp 52 false 1232" NOERROR qr,rd,ra,ad 94 0.044278125s
[INFO] 172.31.0.4:42134 - 30287 "A IN does-not-exist.invalid. udp 63 false 1232" NXDOMAIN qr,rd,ra,ad 126 0.109411916s
[INFO] [fd00:31::4]:49875 - 40586 "A IN example.com. udp 52 false 1232" NOERROR qr,rd,ra,ad 94 0.08415425s
```

These lines have no timestamp, so:
- each CoreDNS file must cover a capture shorter than ten minutes;
- `README.md` must say so.

### 2. `labels.yaml`

In the format of `bench/scorer/labels.schema.json`, with `corpus: runtime/holdout`.

### 3. `README.md`

List each file and its format.

### 4. `labeller_report.md` (separate from the script)

A written answer, not generated by the script:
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
- **Contacts are counted within a single log file only.** Each file is labelled on its own.
  - One call can appear in several files, for example a DNS query in `dns.log` and the TLS session in `ssl.log`. It is then one contact in each file, never two.
  - So two calls make a positive in `dns.log` only if `dns.log` itself has both queries. The same goes for `ssl.log`.
  - A proxied `CONNECT` in `http.log` and the TLS session inside it in `ssl.log` share a uid, but they are in different files, so they are one contact in each.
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
  - repeats more than ten minutes apart, except in CoreDNS (see below).

**CoreDNS exception (amended 2026-12-15, after the architect's review).**
- **Exempt:** CoreDNS files are exempt from the "repeats more than ten minutes apart" requirement, and from that one only.
- **Why:** CoreDNS lines carry no timestamp, and each CoreDNS file must cover a capture shorter than ten minutes. So no two contacts in one CoreDNS file can be more than ten minutes apart, and that negative cannot exist there.
- **Still required:** every other hard negative still applies to CoreDNS:
  - lookalikes;
  - provider documentation, console or status hosts;
  - single contacts.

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
