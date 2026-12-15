# Squid and Zeek log lines from a local run (ADR-0032 O5)

These files are the exact log output of real Squid and Zeek, run locally with Docker on 2026-12-15.
They are kept so that the runtime corpora's formats rest on observed output, not on assumptions.
They are format evidence only. They are not a corpus, and nothing scores them.

## Images

| Image | Digest | Version reported |
|---|---|---|
| `ubuntu/squid:latest` | `sha256:6a097f68bae708cedbabd6188d68c7e2e7a38cedd05a176e1cc0ba29e3bbe029` | `Squid Cache: Version 6.13` |
| `zeek/zeek:latest` | `sha256:3e411089767bdcb3c5e6c07c1326d8bbad95a7a5515c7fc345ca48373ca66366` | `zeek version 9.0.2` |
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

## Addresses in these files

- **Clients** are the Docker bridge addresses (`172.30.0.0/24`).
- **Servers** are the public addresses that `example.com`, `example.org` and `1.1.1.1` resolved to or used during the run.
- **No personal data.**
