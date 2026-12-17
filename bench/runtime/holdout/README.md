# Runtime holdout corpus

Synthetic proxy, DNS and network-monitor logs for ORTHRUS runtime holdout (ADR-0032).
Generated deterministically by `generate_holdout.py`.

## Files

| Path | Format |
|------|--------|
| `squid/access.log` | Squid native `squid` logformat |
| `envoy/access.json.log` | Envoy JSON access log |
| `zeek/tsv/dns.log` | Zeek dns.log (TSV) |
| `zeek/tsv/http.log` | Zeek http.log (TSV) |
| `zeek/tsv/ssl.log` | Zeek ssl.log (TSV) |
| `zeek/json/dns.log` | Zeek dns.log (JSON) |
| `zeek/json/http.log` | Zeek http.log (JSON) |
| `zeek/json/ssl.log` | Zeek ssl.log (JSON) |
| `coredns/coredns.log` | CoreDNS `log` plugin default |
| `labels.yaml` | Labels (schema: bench/scorer/labels.schema.json) |

CoreDNS capture spans less than ten minutes (no timestamps in the log format).

