# Runtime dev set (ADR-0032)

Synthetic logs written by Claude for the runtime parsers and endpoint matcher. This set may guide
fixes. It is not real traffic: every address is private or from a documentation range (RFC 1918,
RFC 5737, RFC 3849), and every log was written to exercise the K6 rules in ADR-0032 O2.

| File | Format |
|---|---|
| `squid/access.log` | Squid built-in `squid` logformat (`%ts.%03tu %6tr %>a %Ss/%03>Hs %<st %rm %ru %[un %Sh/%<a %mt`); `CONNECT` lines carry `host:port` (ADR-0032 O5) |
| `envoy/access.log` | Envoy JSON access log, keys named after their command operators (ADR-0032 O5), sorted |
| `zeek/dns.log`, `zeek/http.log`, `zeek/ssl.log` | Zeek JSON logs (`LogAscii::use_json=T`) |
| `coredns/coredns.log` | CoreDNS `log` plugin default format, with the `[INFO]` prefix |

**Capture span.** `coredns/coredns.log` has no timestamps. It covers a capture shorter than ten
minutes, so its labels treat the whole file as one window (ADR-0032 O5).

**Labels.** `labels.yaml`, one label per file, source and endpoint class (ADR-0032 O1). The truth
for each source is the scenario's, declared by hand; notes on negative and uncertain labels say why.
