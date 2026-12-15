# Squid, Zeek, Envoy and CoreDNS log lines from local runs (ADR-0032 O5)

These files are the exact log output of real Squid, Zeek, Envoy and CoreDNS, run locally with Docker on 2026-12-15.
They are kept so that the runtime corpora's formats rest on observed output, not on assumptions.
They are format evidence only. They are not a corpus, and nothing scores them.

## Images

| Image | Digest | Version reported |
|---|---|---|
| `ubuntu/squid:latest` | `sha256:6a097f68bae708cedbabd6188d68c7e2e7a38cedd05a176e1cc0ba29e3bbe029` | `Squid Cache: Version 6.13` |
| `zeek/zeek:latest` | `sha256:3e411089767bdcb3c5e6c07c1326d8bbad95a7a5515c7fc345ca48373ca66366` | `zeek version 9.0.2` |
| `envoyproxy/envoy:v1.40.2` | `sha256:8de97e654644827d62afdbf7e1d3dc9fee01a8690d410dd1c63a30dc6b6cecbb` | `envoy  version: b2d89e0ae53916f28770771fbdd49c5c99c5c5a2/1.40.2/Clean/RELEASE/BoringSSL` |
| `coredns/coredns:1.15.0` | `sha256:0a9d8c8ddf34347eb59aad9a8784f0710de88d6d112726d11d271f9bc6daca26` | `CoreDNS-1.15.0` (`coredns/startup.txt`) |
| `alpine:latest` (client, with `curl`, `tcpdump`, `dig`) | `sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc` | |

## What was run

- **Network:** a Docker bridge network `orthrus-cap`, `172.30.0.0/24`.
- **Squid:** the image's stock `squid.conf`, plus `scripts/orthrus-allow.conf` (`http_access allow localnet`) in `/etc/squid/conf.d/`. The stock file sets no `access_log`, so Squid used its built-in default, the `squid` logformat. `squid/access.log` holds every line Squid wrote across two client runs.
- **Squid client:** `scripts/squid-client.sh` sent plain HTTP, HTTPS (`CONNECT`) and an unresolvable host through the proxy.
  - Its first half also captured direct traffic. That capture was replaced by the Zeek runs below, because Docker's resolver sits on loopback, so the DNS queries never crossed `eth0`.
- **Zeek run A (direct):** `scripts/zeek-direct-client.sh` captured with `tcpdump` while it made the following requests:
  - DNS queries to a public resolver;
  - plain HTTP;
  - HTTPS with SNI.

  Zeek then read the capture twice:
  - `zeek -C -r capture.pcap` for the default TSV;
  - `zeek -C -r capture.pcap LogAscii::use_json=T` for JSON.

  The capture's SHA-256 was `33328ff5ffa9012a76c8ce8df9d0b5f23ccd10b81ff2e2e622b7b085e4da2879`.
- **Zeek run B (proxied):** `scripts/zeek-proxied-client.sh` captured these requests:
  - HTTPS and HTTP through the Squid container;
  - HTTPS to a bare IP address, which sends no SNI.

  Zeek read it the same two ways. The capture's SHA-256 was `a2fbb3a50466305d7c39b6d075e8a4159f8f50dc43cb486d10dcc478db067033`.
- **Not kept:** the captures themselves.
- **Envoy and CoreDNS:** both ran on a dual-stack Docker network, `orthrus-cap2`, with `172.31.0.0/24` and `fd00:31::/64`, so every client request was made over both IPv4 and IPv6.
- **Envoy:** a listener on port 10000, configured by `scripts/envoy-run-a.yaml` and `scripts/envoy-run-b.yaml`.
  - **Two file access loggers:**
    - a `json_format` logger with the corpus keys, writing `access.json.log`;
    - a logger with no format, which writes Envoy's default text format, in `access.default.log`.
  - **Routes:** one virtual host, `svc.example.com`, routed to a cluster at `example.com:80`. Any other host gets no route.
  - **Run A** has no host rewrite. **Run B** sets `host_rewrite_literal: example.com`.
  - **Client:** `scripts/envoy-client-run-b.sh`, used for both runs, sends a GET, a POST and a request for an unknown virtual host.
  - **Superseded:** an earlier attempt with a local backend got no upstream, so its Envoy lines are not kept. CoreDNS ran during that attempt, and its lines are kept.
- **CoreDNS:** `scripts/Corefile`, which is `log` plus `forward . 1.1.1.1`.
  - **Client:** `scripts/coredns-client.sh` sent:
    - A and AAAA queries;
    - a TCP query;
    - a query with the DO bit;
    - an `NXDOMAIN` query;
    - a query over IPv6.
  - **Output:** `coredns/coredns.log` holds the `[INFO]` lines; `coredns/startup.txt` holds the rest of the container's output.

## What the run settled

- **Squid `CONNECT`:**
  - The URL field is `host:port`: `CONNECT example.org:443`.
  - The result code is `TCP_TUNNEL/200`, the hierarchy field is `HIER_DIRECT/<server IP>`, and the type field is `-`.
  - A `CONNECT` to a name that does not resolve logs `TCP_TUNNEL/503 0 ... HIER_NONE/- -`.
- **Squid elapsed time:** `%6tr`, so it is right-aligned in six columns, for example `   321` and `     0`.
- **Zeek TSV:** every log starts with these header lines:
  - `#separator \x09`;
  - `#set_separator`, `#empty_field`, `#unset_field` and `#path`;
  - `#open`;
  - `#fields` and `#types`.

  It ends with `#close`. An unset field is `-`, and an empty set is `(empty)`.
- **Zeek JSON:**
  - An unset field is left out of the object. Examples are `server_name` with no SNI, and `rtt` and `answers` for an `NXDOMAIN`.
  - An empty set is `[]`.
- **Zeek 9.0.2 `dns.log`** ends with `opcode` and `opcode_name`.
- **Zeek uids** are 18 characters.
- **A proxied `CONNECT` in `http.log`:**
  - `host` and `uri` are both `host:port`, for example `example.org:443`.
  - `status_msg` is `Connection established`.
  - `proxied` lists the proxy headers the client sent.
- **The TLS session inside that tunnel** appears in `ssl.log`:
  - under the same uid as the `CONNECT`;
  - with the proxy as `id.resp_h`/`id.resp_p`;
  - with the real `server_name`.
- **A proxied plain-HTTP `GET`** has an absolute `uri` (`http://example.com/`) and a `host` without a port.
- **Envoy JSON (`access.json.log`):**
  - Keys are written in sorted order, whatever order the configuration lists them in.
  - `response_code` is a JSON number.
  - `start_time` is RFC 3339 UTC with milliseconds, for example `2026-12-15T19:40:03.862Z`.
  - `upstream_host` is `ip:port`. It is JSON `null` when no upstream was chosen, for example `404` with no route.
- **Envoy addresses:** `%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%` writes an IPv6 client without brackets, for example `fd00:31::3`.
- **Envoy authority:** `%REQ(:AUTHORITY)%` logs the authority as Envoy forwarded it.
  - With no rewrite (run A), it is the host the client sent: `svc.example.com`.
  - With `host_rewrite_literal` (run B), it is the rewritten host: `example.com`.
- **Envoy's default text format** (`access.default.log`) is `[start_time] "METHOD path PROTOCOL" code flags bytes_received bytes_sent duration upstream_service_time "x-forwarded-for" "user-agent" "request-id" "authority" "upstream_host"`, with `-` for unset values. For example, `404 NR` is a request with no route.
- **CoreDNS:**
  - Each query is one line: `[INFO] {remote}:{port} - {id} "{type} IN {name}. {proto} {size} {do} {bufsize}" {rcode} {rflags} {rsize} {duration}`.
  - **No timestamp** is written.
  - **An IPv6 client** is in brackets: `[fd00:31::4]:49875`.
  - **The query name** keeps its trailing dot.
  - **`{do}`** is `true` or `false`.
  - **`{bufsize}`** is the client's EDNS buffer size, and is `65535` for a TCP query.
  - **`{rflags}`** lists the response flags, for example `qr,rd,ra,ad`. `ad` appears here because the upstream resolver set the AD bit for these signed zones.
  - **`{duration}`** is in seconds, with an `s` suffix.

## Addresses in these files

- **Clients** are the Docker bridge addresses (`172.30.0.0/24`, `172.31.0.0/24` and `fd00:31::/64`).
- **Servers** are the public addresses that `example.com`, `example.org` and `1.1.1.1` resolved to or used during the run.
- **No personal data.**
