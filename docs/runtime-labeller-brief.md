# Brief for the runtime holdout labeller (ADR-0032 O4)

This brief is for an independent labeller from a different AI family than the one that builds ORTHRUS (ADR-0026 O1(a)). You write both the logs and their labels. ORTHRUS's maintainers commit your files exactly as you supply them, and never edit them.

## What to produce

A directory `bench/runtime/holdout/` containing:
1. **Log files**, in these four formats, each file under the format's folder:
   - `squid/*.log`: Squid native `squid` logformat, `%ts.%03tu %6tr %>a %Ss/%03>Hs %<st %rm %ru %[un %Sh/%<a %mt`. HTTPS through the proxy appears as `CONNECT host:port`.
   - `envoy/*.log`: Envoy JSON access logs, one object per line, with these keys: `start_time` (`%START_TIME%`), `downstream_remote_address` (`%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%`), `authority` (`%REQ(:AUTHORITY)%`), `method`, `path`, `response_code`, `upstream_host`.
   - `zeek/dns*.log`, `zeek/http*.log`, `zeek/ssl*.log`: Zeek JSON logs (`LogAscii::use_json=T`), with the documented `DNS::Info`, `HTTP::Info` and `SSL::Info` fields, and `id.orig_h` and the like flattened.
   - `coredns/*.log`: the CoreDNS `log` plugin default format with its `[INFO]` prefix, `{remote}:{port} - {>id} "{type} {class} {name} {proto} {size} {>do} {>bufsize}" {rcode} {>rflags} {rsize} {duration}`. These lines have no timestamp. Each CoreDNS file must cover a capture shorter than ten minutes, and `README.md` must say so.
2. **`labels.yaml`**, in the format of `bench/scorer/labels.schema.json`, with `corpus: runtime/holdout`.
3. **`README.md`**, listing each file and its format.
4. **`labeller_report.md`**: your full answer, including how you chose the scenarios and your self-check.

## Rules (ADR-0032 O2): one label per log file, source and endpoint class

- **Source:** the client address as the log records it. Write it without a port, and without brackets for IPv6.
- **Positive** (`polarity: positive`, `kind: runtime_observed`, `rule: D1.K6`): the source made two or more requests, DNS queries or TLS connections, within any ten minutes, to the API hosts of one endpoint class:
  - `llm`: a host a model provider documents for its inference API;
  - `mcp`: a host that serves a documented remote MCP endpoint.

  Attributes:
  - `source`;
  - `endpoint_class`;
  - `endpoints`: the sorted list of distinct hosts of that class the source contacted, lower case, as A-labels, without port or trailing dot.
- **Negative** (`rule: D2`, with a `note` saying why): lookalike hosts, provider hosts that are not inference APIs, a single contact, or contacts more than ten minutes apart.
- **Uncertain** (`rule: D3`, with a `note`): only when the log cannot settle it, for example TLS to an IP address with no SNI. At most a tenth of the labels.
- **Location:** `file`, plus `line_start` = `line_end` = `anchor_line` = the line of the source's first relevant contact. `anchor` is a verbatim fragment of that line, at least three characters, that occurs only once within three lines either side.
- **Ids:** `L0001` upward.

## Balance

- **Formats:** every format, with at least a fifth of the positives in each. The three Zeek logs together count as one format.
- **Endpoints:**
  - at least six different LLM providers;
  - at least two remote MCP hosts;
  - IPv6 sources in at least two formats.
- **Hard negatives in every format:**
  - lookalikes (subdomain tricks, typosquats, an internationalised lookalike);
  - provider documentation, console or status hosts;
  - single contacts;
  - repeats more than ten minutes apart.
- **Ordinary traffic** to unrelated hosts, so that most lines are not about AI services.
- **Addresses:** private and documentation addresses only (RFC 1918, RFC 5737, RFC 3849). Do not include real people's data.
- **Independence:** do not look at ORTHRUS's runtime dev set (`bench/runtime/dev/`) or its code. Write scenarios of your own.
