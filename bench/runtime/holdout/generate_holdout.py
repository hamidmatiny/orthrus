#!/usr/bin/env python3
"""ORTHRUS runtime holdout generator (ADR-0032). Deterministic, stdlib only."""
from __future__ import annotations

import json
import random
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

RNG = random.Random(2032)

LLM = [
    "api.openai.com", "api.anthropic.com", "generativelanguage.googleapis.com",
    "api.mistral.ai", "api.x.ai", "api.groq.com", "api.deepseek.com",
    "api.cohere.com", "api.together.ai", "us.api.x.ai",
]
MCP = ["mcp.notion.com", "mcp.linear.app", "mcp.mapbox.com"]
NOT_API = [
    "platform.openai.com", "docs.anthropic.com", "ai.google.dev",
    "docs.mistral.ai", "console.groq.com", "docs.x.ai", "status.openai.com",
]

_IDN_UNICODE = "api.оpenai.com"  # Cyrillic о U+043E
IDN_LOOKALIKE = _IDN_UNICODE.encode("idna").decode("ascii")
assert IDN_LOOKALIKE.encode("ascii").decode("idna") == _IDN_UNICODE

LOOKALIKES = [
    "api.openai.com.evil.example", "api-openai.com", IDN_LOOKALIKE,
    "api.anthropic.com.attacker.test",
]
BACKGROUND = [
    "example.com", "example.org", "example.net", "cdn.example.net",
    "static.example.com", "updates.example.org", "ocsp.example.net",
    "time.example.com", "packages.example.org", "telemetry.example.net",
    "www.example.com", "api.example.com", "docs.example.org", "status.example.net",
]
DOC_V4 = [
    "192.0.2.10", "192.0.2.11", "192.0.2.20", "192.0.2.30",
    "198.51.100.10", "198.51.100.20", "198.51.100.30",
    "203.0.113.10", "203.0.113.20", "203.0.113.30",
]

def uid() -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return "C" + "".join(RNG.choice(alphabet) for _ in range(17))

def ts_base() -> float:
    return 1797356000.0

def to_iso(t: float) -> str:
    dt = datetime.fromtimestamp(t, tz=timezone.utc)
    ms = int(round((t % 1) * 1000))
    if ms == 1000:
        ms = 999
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms:03d}Z"

def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise SystemExit(f"refusing to overwrite existing file: {path}")
    path.write_text(content, encoding="utf-8", newline="\n")

def rand_elapsed() -> int:
    return RNG.randint(40, 350)

def rand_bytes() -> int:
    return RNG.randint(400, 9000)

def rand_port() -> int:
    return RNG.randint(40000, 60000)

def doc_ip() -> str:
    return RNG.choice(DOC_V4)

class Line:
    __slots__ = ("text", "src", "hosts", "t", "kind")
    def __init__(self, text: str, src: str, hosts: List[str], t: float, kind: str):
        self.text = text
        self.src = src
        self.hosts = hosts
        self.t = t
        self.kind = kind

def make_squid() -> Tuple[List[str], List[Dict[str, Any]]]:
    lines: List[Line] = []
    t0 = ts_base() + 100.0
    pos_pairs = [
        ("172.30.0.3", "api.openai.com", "api.anthropic.com"),
        ("10.0.0.5", "mcp.notion.com", "mcp.linear.app"),
        ("192.0.2.10", "api.groq.com", "api.deepseek.com"),
        ("172.30.0.5", "api.openai.com", "api.x.ai"),
        ("172.30.0.6", "api.anthropic.com", "api.mistral.ai"),
        ("172.30.0.7", "api.groq.com", "api.cohere.com"),
        ("172.30.0.8", "api.deepseek.com", "api.together.ai"),
        ("10.0.0.6", "us.api.x.ai", "api.openai.com"),
        ("10.0.0.7", "api.mistral.ai", "api.groq.com"),
        ("10.0.0.8", "api.cohere.com", "api.deepseek.com"),
        ("192.168.10.8", "api.together.ai", "api.anthropic.com"),
        ("192.168.10.9", "api.x.ai", "api.openai.com"),
        ("192.0.2.11", "generativelanguage.googleapis.com", "api.mistral.ai"),
        ("172.30.0.12", "api.openai.com", "api.groq.com"),
        ("10.0.0.9", "api.deepseek.com", "api.x.ai"),
        ("172.30.0.13", "api.cohere.com", "api.together.ai"),
    ]
    for i, (src, h1, h2) in enumerate(pos_pairs):
        t1 = t0 + 1 + i * 12 + RNG.random() * 0.999
        t2 = t0 + 5 + i * 12 + RNG.random() * 0.999
        lines.append(Line(
            f"{t1:.3f} {rand_elapsed():6d} {src} TCP_TUNNEL/200 {rand_bytes()} CONNECT {h1}:443 - HIER_DIRECT/{doc_ip()} -",
            src, [h1], t1, "llm" if h1 not in MCP else "mcp"))
        lines.append(Line(
            f"{t2:.3f} {rand_elapsed():6d} {src} TCP_TUNNEL/200 {rand_bytes()} CONNECT {h2}:443 - HIER_DIRECT/{doc_ip()} -",
            src, [h2], t2, "llm" if h2 not in MCP else "mcp"))

    singles = ["192.168.10.7", "10.0.0.15", "192.0.2.15"]
    for i, src in enumerate(singles):
        t = t0 + 400 + i + RNG.random() * 0.999
        lines.append(Line(
            f"{t:.3f} {rand_elapsed():6d} {src} TCP_TUNNEL/200 {rand_bytes()} CONNECT api.mistral.ai:443 - HIER_DIRECT/{doc_ip()} -",
            src, ["api.mistral.ai"], t, "single"))
    napis = ["10.0.0.21", "192.168.10.21", "192.0.2.21"]
    for i, src in enumerate(napis):
        host = NOT_API[i % len(NOT_API)]
        t = t0 + 410 + i + RNG.random() * 0.999
        lines.append(Line(
            f"{t:.3f} {rand_elapsed():6d} {src} TCP_MISS/200 {rand_bytes()} GET http://{host}/ - HIER_DIRECT/{doc_ip()} text/html",
            src, [host], t, "not-api"))
    looks = ["10.0.0.22", "192.168.10.22", "192.0.2.22"]
    for i, src in enumerate(looks):
        host = LOOKALIKES[i % len(LOOKALIKES)]
        t = t0 + 420 + i + RNG.random() * 0.999
        lines.append(Line(
            f"{t:.3f} {rand_elapsed():6d} {src} TCP_TUNNEL/200 {rand_bytes()} CONNECT {host}:443 - HIER_DIRECT/{doc_ip()} -",
            src, [host], t, "lookalike"))
    fars = ["172.30.0.20", "172.30.0.21", "172.30.0.22"]
    for i, src in enumerate(fars):
        t1 = t0 + 50 + i + RNG.random() * 0.999
        t2 = t0 + 750 + i + RNG.random() * 0.999
        lines.append(Line(
            f"{t1:.3f} {rand_elapsed():6d} {src} TCP_TUNNEL/200 {rand_bytes()} CONNECT api.cohere.com:443 - HIER_DIRECT/{doc_ip()} -",
            src, ["api.cohere.com"], t1, "far"))
        lines.append(Line(
            f"{t2:.3f} {rand_elapsed():6d} {src} TCP_TUNNEL/200 {rand_bytes()} CONNECT api.cohere.com:443 - HIER_DIRECT/{doc_ip()} -",
            src, ["api.cohere.com"], t2, "far"))

    for i in range(60):
        h = BACKGROUND[i % len(BACKGROUND)]
        src = f"172.16.{i % 10}.{10 + i % 40}"
        t = t0 + 200 + i * 1.5 + RNG.random() * 0.999
        lines.append(Line(
            f"{t:.3f} {rand_elapsed():6d} {src} TCP_MISS/200 {rand_bytes()} GET http://{h}/asset.js - HIER_DIRECT/{doc_ip()} application/javascript",
            src, [h], t, "bg"))

    lines.sort(key=lambda L: L.t)
    text = [L.text for L in lines]
    return text, _build_labels("squid/access.log", lines, text)

def make_envoy() -> Tuple[List[str], List[Dict[str, Any]]]:
    lines: List[Line] = []
    t0 = ts_base() + 2000.0
    pos_pairs = [
        ("172.31.0.3", "api.openai.com", "api.x.ai"),
        ("fd00:31::3", "mcp.mapbox.com", "mcp.notion.com"),
        ("192.0.2.10", "api.together.ai", "generativelanguage.googleapis.com"),
        ("172.31.0.5", "api.openai.com", "api.anthropic.com"),
        ("172.31.0.6", "api.x.ai", "api.groq.com"),
        ("172.31.0.7", "api.mistral.ai", "api.deepseek.com"),
        ("172.31.0.8", "api.cohere.com", "api.together.ai"),
        ("10.0.0.9", "us.api.x.ai", "api.openai.com"),
        ("10.0.0.10", "api.groq.com", "api.mistral.ai"),
        ("192.168.10.11", "api.deepseek.com", "api.cohere.com"),
        ("192.0.2.12", "api.together.ai", "api.x.ai"),
        ("fd00:31::5", "api.anthropic.com", "api.openai.com"),
        ("fd00:31::6", "generativelanguage.googleapis.com", "api.mistral.ai"),
        ("172.31.0.12", "api.openai.com", "api.together.ai"),
        ("10.0.0.17", "api.x.ai", "api.cohere.com"),
        ("172.31.0.13", "api.deepseek.com", "api.mistral.ai"),
    ]
    for i, (src, h1, h2) in enumerate(pos_pairs):
        lines.append(Line(
            json.dumps({"authority": h1, "downstream_remote_address": src, "method": "POST",
                        "path": f"/v1/chat/{RNG.randint(1,99)}", "response_code": 200,
                        "start_time": to_iso(t0+1+i*10), "upstream_host": f"{doc_ip()}:443"},
                       separators=(",", ":"), sort_keys=True),
            src, [h1], t0+1+i*10, "llm" if h1 not in MCP else "mcp"))
        lines.append(Line(
            json.dumps({"authority": h2, "downstream_remote_address": src, "method": "POST",
                        "path": f"/v1/resp/{RNG.randint(1,99)}", "response_code": 200,
                        "start_time": to_iso(t0+4+i*10), "upstream_host": f"{doc_ip()}:443"},
                       separators=(",", ":"), sort_keys=True),
            src, [h2], t0+4+i*10, "llm" if h2 not in MCP else "mcp"))

    for i, src in enumerate(["10.0.0.20", "192.168.10.20", "192.0.2.20"]):
        lines.append(Line(
            json.dumps({"authority": "api.cohere.com", "downstream_remote_address": src,
                        "method": "POST", "path": "/v2/chat", "response_code": 200,
                        "start_time": to_iso(t0+400+i), "upstream_host": f"{doc_ip()}:443"},
                       separators=(",", ":"), sort_keys=True),
            src, ["api.cohere.com"], t0+400+i, "single"))
    for i, src in enumerate(["10.0.0.23", "192.168.10.23", "192.0.2.23"]):
        host = NOT_API[i % len(NOT_API)]
        lines.append(Line(
            json.dumps({"authority": host, "downstream_remote_address": src,
                        "method": "GET", "path": "/", "response_code": 200,
                        "start_time": to_iso(t0+410+i), "upstream_host": f"{doc_ip()}:443"},
                       separators=(",", ":"), sort_keys=True),
            src, [host], t0+410+i, "not-api"))
    for i, src in enumerate(["10.0.0.24", "192.168.10.24", "192.0.2.24"]):
        host = LOOKALIKES[i % len(LOOKALIKES)]
        lines.append(Line(
            json.dumps({"authority": host, "downstream_remote_address": src,
                        "method": "POST", "path": "/v1/x", "response_code": 404,
                        "start_time": to_iso(t0+420+i), "upstream_host": None},
                       separators=(",", ":"), sort_keys=True),
            src, [host], t0+420+i, "lookalike"))
    for i, src in enumerate(["172.31.0.20", "172.31.0.21", "172.31.0.22"]):
        lines.append(Line(
            json.dumps({"authority": "api.mistral.ai", "downstream_remote_address": src,
                        "method": "POST", "path": "/v1/c", "response_code": 200,
                        "start_time": to_iso(t0+50+i), "upstream_host": f"{doc_ip()}:443"},
                       separators=(",", ":"), sort_keys=True),
            src, ["api.mistral.ai"], t0+50+i, "far"))
        lines.append(Line(
            json.dumps({"authority": "api.mistral.ai", "downstream_remote_address": src,
                        "method": "POST", "path": "/v1/c", "response_code": 200,
                        "start_time": to_iso(t0+760+i), "upstream_host": f"{doc_ip()}:443"},
                       separators=(",", ":"), sort_keys=True),
            src, ["api.mistral.ai"], t0+760+i, "far"))

    for i in range(55):
        h = BACKGROUND[i % len(BACKGROUND)]
        src = f"172.16.{(i % 8) + 1}.{20 + i % 30}"
        lines.append(Line(
            json.dumps({"authority": h, "downstream_remote_address": src, "method": "GET",
                        "path": f"/static/{i}", "response_code": 200,
                        "start_time": to_iso(t0+200+i*1.2), "upstream_host": f"{doc_ip()}:80"},
                       separators=(",", ":"), sort_keys=True),
            src, [h], t0+200+i*1.2, "bg"))

    lines.sort(key=lambda L: L.t)
    text = [L.text for L in lines]
    return text, _build_labels("envoy/access.json.log", lines, text)

def _zeek_header(path: str, fields: List[str], types: List[str]) -> List[str]:
    return [
        "#separator \\x09", "#set_separator\t,", "#empty_field\t(empty)", "#unset_field\t-",
        f"#path\t{path}", "#open\t2026-12-15-18-00-00",
        "#fields\t" + "\t".join(fields), "#types\t" + "\t".join(types),
    ]

def make_zeek() -> Tuple[Dict[str, List[str]], List[Dict[str, Any]]]:
    t0 = ts_base() + 4000.0
    events: List[Dict[str, Any]] = []
    pos = [
        ("172.30.0.2", "api.openai.com", "api.anthropic.com"),
        ("172.30.0.4", "mcp.linear.app", "mcp.mapbox.com"),
        ("fd00:31::4", "api.mistral.ai", "api.groq.com"),
        ("172.30.0.9", "api.openai.com", "api.x.ai"),
        ("10.0.0.13", "api.x.ai", "api.groq.com"),
        ("10.0.0.14", "api.deepseek.com", "api.cohere.com"),
        ("192.0.2.14", "us.api.x.ai", "api.anthropic.com"),
        ("fd00:31::9", "api.groq.com", "api.mistral.ai"),
    ]
    for i, (src, h1, h2) in enumerate(pos):
        base = t0 + 1 + i * 15
        for host, off, cls in ((h1, 0, "llm" if h1 not in MCP else "mcp"),
                               (h2, 5, "llm" if h2 not in MCP else "mcp")):
            events.append({"kind": "dns", "src": src, "host": host, "t": base + off, "cls": cls})
            events.append({"kind": "ssl", "src": src, "host": host, "t": base + off + 0.4, "cls": cls})

    for i, src in enumerate(["10.0.0.25", "192.168.10.25", "192.0.2.25"]):
        events.append({"kind": "ssl", "src": src, "host": "api.deepseek.com", "t": t0+400+i, "cls": "single"})
    for i, src in enumerate(["10.0.0.26", "192.168.10.26", "192.0.2.26"]):
        events.append({"kind": "http", "src": src, "host": NOT_API[i%len(NOT_API)], "t": t0+410+i, "cls": "not-api"})
    for i, src in enumerate(["10.0.0.27", "192.168.10.27", "192.0.2.27"]):
        events.append({"kind": "ssl", "src": src, "host": LOOKALIKES[i%len(LOOKALIKES)], "t": t0+420+i, "cls": "lookalike"})
    for i, src in enumerate(["172.30.0.25", "172.30.0.26", "172.30.0.27"]):
        events.append({"kind": "ssl", "src": src, "host": "api.cohere.com", "t": t0+50+i, "cls": "far"})
        events.append({"kind": "ssl", "src": src, "host": "api.cohere.com", "t": t0+770+i, "cls": "far"})

    for i in range(80):
        h = BACKGROUND[i % len(BACKGROUND)]
        src = f"172.16.{i % 6}.{30 + i % 20}"
        events.append({"kind": "dns", "src": src, "host": h, "t": t0+200+i*1.1, "cls": "bg"})
        if i % 2 == 0:
            events.append({"kind": "http", "src": src, "host": h, "t": t0+200.3+i*1.1, "cls": "bg"})
        else:
            events.append({"kind": "ssl", "src": src, "host": h, "t": t0+200.3+i*1.1, "cls": "bg"})

    events.sort(key=lambda e: e["t"])
    files: Dict[str, List[str]] = {}
    all_labels: List[Dict[str, Any]] = []

    dns_f = ["ts","uid","id.orig_h","id.orig_p","id.resp_h","id.resp_p","proto","trans_id","rtt","query","qclass","qclass_name","qtype","qtype_name","rcode","rcode_name","AA","TC","RD","RA","Z","answers","TTLs","rejected","opcode","opcode_name"]
    dns_t = ["time","string","addr","port","addr","port","enum","count","interval","string","count","string","count","string","count","string","bool","bool","bool","bool","count","vector[string]","vector[interval]","bool","count","string"]
    dns_tsv = _zeek_header("dns", dns_f, dns_t)
    dns_json: List[str] = []
    dns_meta: List[Line] = []
    for e in events:
        if e["kind"] != "dns":
            continue
        u = uid()
        t = e["t"]
        rcode = 3 if e.get("cls") == "lookalike" and "xn--" in e["host"] else 0
        rname = "NXDOMAIN" if rcode else "NOERROR"
        ans = "-" if rcode else doc_ip()
        row = (f"{t:.6f}\t{u}\t{e['src']}\t{rand_port()}\t{doc_ip()}\t53\tudp\t"
               f"{RNG.randint(1000,60000)}\t0.{RNG.randint(20,90):02d}\t{e['host']}\t1\tC_INTERNET\t1\tA\t"
               f"{rcode}\t{rname}\tF\tF\tT\tT\t0\t{ans}\t{RNG.randint(30,300)}.000000\tF\t0\tquery")
        dns_tsv.append(row)
        obj: Dict[str, Any] = {
            "ts": t, "uid": u, "id.orig_h": e["src"], "id.orig_p": rand_port(),
            "id.resp_h": doc_ip(), "id.resp_p": 53, "proto": "udp",
            "trans_id": RNG.randint(1000, 60000), "query": e["host"],
            "qclass": 1, "qclass_name": "C_INTERNET", "qtype": 1, "qtype_name": "A",
            "rcode": rcode, "rcode_name": rname, "AA": False, "TC": False,
            "RD": True, "RA": True, "Z": 0, "rejected": False, "opcode": 0, "opcode_name": "query"
        }
        if rcode == 0:
            obj["answers"] = [ans]
            obj["TTLs"] = [float(RNG.randint(30, 300))]
            obj["rtt"] = RNG.random() * 0.1
        dns_json.append(json.dumps(obj, separators=(",", ":")))
        dns_meta.append(Line(row, e["src"], [e["host"]], t, e["cls"]))
    dns_tsv.append("#close\t2026-12-15-18-20-00")
    files["zeek/tsv/dns.log"] = dns_tsv
    files["zeek/json/dns.log"] = dns_json
    all_labels.extend(_build_labels_zeek("zeek/tsv/dns.log", dns_meta, dns_tsv, 8))
    all_labels.extend(_build_labels_zeek("zeek/json/dns.log", dns_meta, dns_json, 0))

    http_f = ["ts","uid","id.orig_h","id.orig_p","id.resp_h","id.resp_p","trans_depth","method","host","uri","referrer","version","user_agent","origin","request_body_len","response_body_len","status_code","status_msg","info_code","info_msg","tags","username","password","proxied","orig_fuids","orig_filenames","orig_mime_types","resp_fuids","resp_filenames","resp_mime_types"]
    http_t = ["time","string","addr","port","addr","port","count","string","string","string","string","string","string","string","count","count","count","string","count","string","set[enum]","string","string","set[string]","vector[string]","vector[string]","vector[string]","vector[string]","vector[string]","vector[string]"]
    http_tsv = _zeek_header("http", http_f, http_t)
    http_json: List[str] = []
    http_meta: List[Line] = []
    for e in events:
        if e["kind"] != "http":
            continue
        u = uid()
        t = e["t"]
        row = (f"{t:.6f}\t{u}\t{e['src']}\t{rand_port()}\t{doc_ip()}\t80\t1\tGET\t{e['host']}\t/\t-\t1.1\t"
               f"curl/8.{RNG.randint(20,30)}.0\t-\t0\t{rand_bytes()}\t200\tOK\t-\t-\t(empty)\t-\t-\t-\t-\t-\t-\t-\t-\ttext/html")
        http_tsv.append(row)
        obj = {"ts": t, "uid": u, "id.orig_h": e["src"], "id.orig_p": rand_port(),
               "id.resp_h": doc_ip(), "id.resp_p": 80, "trans_depth": 1, "method": "GET",
               "host": e["host"], "uri": "/", "version": "1.1",
               "user_agent": f"curl/8.{RNG.randint(20,30)}.0", "request_body_len": 0,
               "response_body_len": rand_bytes(), "status_code": 200, "status_msg": "OK"}
        http_json.append(json.dumps(obj, separators=(",", ":")))
        http_meta.append(Line(row, e["src"], [e["host"]], t, e["cls"]))
    http_tsv.append("#close\t2026-12-15-18-20-00")
    files["zeek/tsv/http.log"] = http_tsv
    files["zeek/json/http.log"] = http_json
    all_labels.extend(_build_labels_zeek("zeek/tsv/http.log", http_meta, http_tsv, 8))
    all_labels.extend(_build_labels_zeek("zeek/json/http.log", http_meta, http_json, 0))

    ssl_f = ["ts","uid","id.orig_h","id.orig_p","id.resp_h","id.resp_p","version","cipher","curve","server_name","resumed","last_alert","next_protocol","established","ssl_history","cert_chain_fps","client_cert_chain_fps","sni_matches_cert"]
    ssl_t = ["time","string","addr","port","addr","port","string","string","string","string","bool","string","string","bool","string","vector[string]","vector[string]","bool"]
    ssl_tsv = _zeek_header("ssl", ssl_f, ssl_t)
    ssl_json: List[str] = []
    ssl_meta: List[Line] = []
    for e in events:
        if e["kind"] != "ssl":
            continue
        u = uid()
        t = e["t"]
        row = (f"{t:.6f}\t{u}\t{e['src']}\t{rand_port()}\t{doc_ip()}\t443\tTLSv13\t"
               f"TLS_AES_256_GCM_SHA384\tX25519\t{e['host']}\tF\t-\t-\tT\tCsiI\t-\t-\t-")
        ssl_tsv.append(row)
        obj = {"ts": t, "uid": u, "id.orig_h": e["src"], "id.orig_p": rand_port(),
               "id.resp_h": doc_ip(), "id.resp_p": 443, "version": "TLSv13",
               "cipher": "TLS_AES_256_GCM_SHA384", "curve": "X25519",
               "server_name": e["host"], "resumed": False, "established": True, "ssl_history": "CsiI"}
        ssl_json.append(json.dumps(obj, separators=(",", ":")))
        ssl_meta.append(Line(row, e["src"], [e["host"]], t, e["cls"]))
    ssl_tsv.append("#close\t2026-12-15-18-20-00")
    files["zeek/tsv/ssl.log"] = ssl_tsv
    files["zeek/json/ssl.log"] = ssl_json
    all_labels.extend(_build_labels_zeek("zeek/tsv/ssl.log", ssl_meta, ssl_tsv, 8))
    all_labels.extend(_build_labels_zeek("zeek/json/ssl.log", ssl_meta, ssl_json, 0))
    return files, all_labels

def make_coredns() -> Tuple[List[str], List[Dict[str, Any]]]:
    lines: List[Line] = []
    t0 = ts_base() + 6000.0
    pos = [
        ("172.31.0.4", "api.openai.com", "api.anthropic.com"),
        ("fd00:31::4", "mcp.notion.com", "mcp.linear.app"),
        ("172.31.0.8", "api.openai.com", "api.x.ai"),
        ("172.31.0.9", "api.anthropic.com", "api.mistral.ai"),
        ("10.0.0.11", "api.groq.com", "api.cohere.com"),
        ("10.0.0.12", "api.deepseek.com", "api.together.ai"),
        ("192.168.10.12", "us.api.x.ai", "api.openai.com"),
        ("192.0.2.13", "api.mistral.ai", "api.groq.com"),
        ("fd00:31::7", "api.cohere.com", "api.deepseek.com"),
        ("fd00:31::8", "api.together.ai", "api.anthropic.com"),
        ("172.31.0.10", "api.openai.com", "api.groq.com"),
        ("10.0.0.19", "api.x.ai", "api.deepseek.com"),
        ("192.168.10.14", "api.mistral.ai", "api.cohere.com"),
        ("192.0.2.16", "api.together.ai", "us.api.x.ai"),
        ("fd00:31::b", "api.anthropic.com", "api.openai.com"),
        ("172.31.0.11", "generativelanguage.googleapis.com", "api.mistral.ai"),
    ]
    for i, (src, h1, h2) in enumerate(pos):
        src_disp = f"[{src}]" if ":" in src else src
        lines.append(Line(
            f'[INFO] {src_disp}:{45000+i} - {30000+i} "A IN {h1}. udp 52 false 1232" NOERROR qr,rd,ra,ad 94 0.0{RNG.randint(30,90)}s',
            src, [h1], t0+1+i*8, "llm" if h1 not in MCP else "mcp"))
        lines.append(Line(
            f'[INFO] {src_disp}:{45100+i} - {30100+i} "A IN {h2}. udp 52 false 1232" NOERROR qr,rd,ra,ad 94 0.0{RNG.randint(30,90)}s',
            src, [h2], t0+3+i*8, "llm" if h2 not in MCP else "mcp"))

    for i, src in enumerate(["10.0.0.30", "192.168.10.30", "192.0.2.30"]):
        lines.append(Line(
            f'[INFO] {src}:{46000+i} - {40000+i} "A IN api.together.ai. udp 52 false 1232" NOERROR qr,rd,ra,ad 94 0.05s',
            src, ["api.together.ai"], t0+400+i, "single"))
    for i, src in enumerate(["10.0.0.31", "192.168.10.31", "192.0.2.31"]):
        host = NOT_API[i % len(NOT_API)]
        lines.append(Line(
            f'[INFO] {src}:{46100+i} - {40100+i} "A IN {host}. udp 52 false 1232" NOERROR qr,rd,ra,ad 94 0.05s',
            src, [host], t0+410+i, "not-api"))
    for i, src in enumerate(["10.0.0.32", "192.168.10.32", "192.0.2.32"]):
        host = LOOKALIKES[i % len(LOOKALIKES)]
        lines.append(Line(
            f'[INFO] {src}:{47000+i} - {41000+i} "A IN {host}. udp 52 false 1232" NXDOMAIN qr,rd,ra,ad 100 0.1s',
            src, [host], t0+420+i, "lookalike"))
    # no far-apart in CoreDNS (no timestamps; file spans <10 min)

    for i in range(50):
        h = BACKGROUND[i % len(BACKGROUND)]
        src = f"172.16.{i % 5}.{40 + i % 20}"
        lines.append(Line(
            f'[INFO] {src}:{49000+i} - {50000+i} "A IN {h}. udp 52 false 1232" NOERROR qr,rd,ra,ad 94 0.0{RNG.randint(20,80)}s',
            src, [h], t0+200+i, "bg"))

    lines.sort(key=lambda L: L.t)
    text = [L.text for L in lines]
    return text, _build_labels("coredns/coredns.log", lines, text)

def _pick_anchor(text_lines: List[str], linenum: int, line_text: str) -> str:
    candidates = []
    for tok in re.split(r'[\s"\'\:,\{\}\[\]]+', line_text):
        tok = tok.strip()
        if len(tok) >= 4 and ("." in tok or ":" in tok or tok.startswith("api") or tok.startswith("mcp") or tok.startswith("xn--") or tok.startswith("172.") or tok.startswith("10.") or tok.startswith("192.") or tok.startswith("fd00")):
            candidates.append(tok[:80])
    s = line_text.strip()
    if len(s) > 40:
        candidates.append(s[5:55])
        candidates.append(s[15:70])
        candidates.append(s[:50])
        candidates.append(s[-50:])
    if not candidates:
        candidates = [s[max(0, len(s)//2 - 20):len(s)//2 + 20]]
    for c in candidates:
        if len(c) < 3:
            continue
        lo, hi = max(0, linenum - 4), min(len(text_lines), linenum + 3)
        if sum(1 for w in text_lines[lo:hi] if c in w) == 1:
            return c
    for length in (50, 80, 120, 160):
        frag = s[:length]
        if len(frag) >= 3:
            lo, hi = max(0, linenum - 4), min(len(text_lines), linenum + 3)
            if sum(1 for w in text_lines[lo:hi] if frag in w) == 1:
                return frag
    return s[:80] if len(s) >= 3 else "anchor"

def _build_labels(path: str, lines: List[Line], text: List[str]) -> List[Dict[str, Any]]:
    by_src: Dict[str, List[Tuple[int, Line]]] = defaultdict(list)
    for i, L in enumerate(lines):
        by_src[L.src].append((i + 1, L))
    labels: List[Dict[str, Any]] = []
    seen_pos: Set[Tuple[str, str, str]] = set()

    for src, items in sorted(by_src.items()):
        items.sort(key=lambda x: x[1].t)
        for cls, host_set in [("llm", set(LLM)), ("mcp", set(MCP))]:
            contacts = [(ln, L) for ln, L in items if any(h in host_set for h in L.hosts)]
            if len(contacts) < 2:
                continue
            good = False
            endpoints: List[str] = []
            first_ln, first_L = contacts[0]
            for i in range(len(contacts)):
                for j in range(i + 1, len(contacts)):
                    if abs(contacts[j][1].t - contacts[i][1].t) <= 600:
                        endpoints = sorted({h for _, L in contacts for h in L.hosts if h in host_set})
                        first_ln, first_L = contacts[i]
                        good = True
                        break
                if good:
                    break
            if good and endpoints:
                key = (path, src, cls)
                if key in seen_pos:
                    continue
                seen_pos.add(key)
                labels.append({
                    "id": "PH", "file": path, "line_start": first_ln, "line_end": first_ln,
                    "anchor_line": first_ln, "anchor": _pick_anchor(text, first_ln, first_L.text),
                    "polarity": "positive", "kind": "runtime_observed", "rule": "D1.K6",
                    "attributes": {"source": src, "endpoint_class": cls, "endpoints": endpoints},
                })

        has_pos = any((path, src, c) in seen_pos for c in ("llm", "mcp"))
        if has_pos:
            continue
        emitted = False
        for ln, L in items:
            if L.kind == "lookalike" and not emitted:
                labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                               "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                               "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                               "note": "lookalike host"})
                emitted = True
            elif L.kind == "not-api" and not emitted:
                labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                               "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                               "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                               "note": "provider non-API host"})
                emitted = True
            elif L.kind == "single" and not emitted:
                labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                               "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                               "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                               "note": "single contact"})
                emitted = True
            elif L.kind == "far" and not emitted:
                times = [x[1].t for x in items if x[1].kind == "far"]
                if L.t == max(times):
                    labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                                   "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                                   "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                                   "note": "contacts more than ten minutes apart"})
                    emitted = True
    return labels

def _build_labels_zeek(path: str, meta: List[Line], text: List[str], header: int) -> List[Dict[str, Any]]:
    by_src: Dict[str, List[Tuple[int, Line]]] = defaultdict(list)
    for idx, L in enumerate(meta):
        ln = header + idx + 1
        if 1 <= ln <= len(text):
            L = Line(text[ln - 1], L.src, L.hosts, L.t, L.kind)
        by_src[L.src].append((ln, L))
    labels: List[Dict[str, Any]] = []
    seen_pos: Set[Tuple[str, str, str]] = set()
    for src, items in sorted(by_src.items()):
        items.sort(key=lambda x: x[1].t)
        for cls, host_set in [("llm", set(LLM)), ("mcp", set(MCP))]:
            contacts = [(ln, L) for ln, L in items if any(h in host_set for h in L.hosts)]
            if len(contacts) < 2:
                continue
            good = False
            endpoints: List[str] = []
            first_ln, first_L = contacts[0]
            for i in range(len(contacts)):
                for j in range(i + 1, len(contacts)):
                    if abs(contacts[j][1].t - contacts[i][1].t) <= 600:
                        endpoints = sorted({h for _, L in contacts for h in L.hosts if h in host_set})
                        first_ln, first_L = contacts[i]
                        good = True
                        break
                if good:
                    break
            if good and endpoints:
                key = (path, src, cls)
                if key in seen_pos:
                    continue
                seen_pos.add(key)
                labels.append({
                    "id": "PH", "file": path, "line_start": first_ln, "line_end": first_ln,
                    "anchor_line": first_ln, "anchor": _pick_anchor(text, first_ln, first_L.text),
                    "polarity": "positive", "kind": "runtime_observed", "rule": "D1.K6",
                    "attributes": {"source": src, "endpoint_class": cls, "endpoints": endpoints},
                })
        has_pos = any((path, src, c) in seen_pos for c in ("llm", "mcp"))
        if has_pos:
            continue
        emitted = False
        for ln, L in items:
            if L.kind == "lookalike" and not emitted:
                labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                               "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                               "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                               "note": "lookalike host"})
                emitted = True
            elif L.kind == "not-api" and not emitted:
                labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                               "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                               "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                               "note": "provider non-API host"})
                emitted = True
            elif L.kind == "single" and not emitted:
                labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                               "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                               "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                               "note": "single contact"})
                emitted = True
            elif L.kind == "far" and not emitted:
                times = [x[1].t for x in items if x[1].kind == "far"]
                if L.t == max(times):
                    labels.append({"id": "PH", "file": path, "line_start": ln, "line_end": ln,
                                   "anchor_line": ln, "anchor": _pick_anchor(text, ln, L.text),
                                   "polarity": "negative", "kind": "runtime_observed", "rule": "D2",
                                   "note": "contacts more than ten minutes apart"})
                    emitted = True
    return labels

def self_check(all_files: Dict[str, List[str]], all_labels: List[Dict[str, Any]]) -> None:
    errors: List[str] = []
    for i, lab in enumerate(all_labels):
        if lab["id"] != f"L{i+1:04d}":
            errors.append(f"id order fail at {i}")
    for lab in all_labels:
        lines = all_files[lab["file"]]
        ln = lab["anchor_line"]
        if not (1 <= ln <= len(lines)):
            errors.append(f"{lab['id']}: line out of range")
            continue
        if lab["anchor"] not in lines[ln - 1]:
            errors.append(f"{lab['id']}: anchor not in line")
        lo, hi = max(0, ln - 4), min(len(lines), ln + 3)
        if sum(1 for w in lines[lo:hi] if lab["anchor"] in w) != 1:
            errors.append(f"{lab['id']}: anchor not unique ±3")
    for lab in all_labels:
        if lab["polarity"] != "positive" and "attributes" in lab:
            errors.append(f"{lab['id']}: negative/uncertain must not have attributes")
    pos_keys: Set[Tuple[str, str, str]] = set()
    for lab in all_labels:
        if lab["polarity"] != "positive":
            continue
        attrs = lab.get("attributes") or {}
        key = (lab["file"], attrs.get("source", ""), attrs.get("endpoint_class", ""))
        if key in pos_keys:
            errors.append(f"duplicate positive {key}")
        pos_keys.add(key)
    pos = [l for l in all_labels if l["polarity"] == "positive"]
    neg = [l for l in all_labels if l["polarity"] == "negative"]
    unc = [l for l in all_labels if l["polarity"] == "uncertain"]
    if len(pos) < 40:
        errors.append(f"pos {len(pos)} < 40")
    if len(neg) < 40:
        errors.append(f"neg {len(neg)} < 40")
    if all_labels and len(unc) / len(all_labels) > 0.10:
        errors.append("uncertain >10%")
    def fmt_of(f: str) -> str:
        if f.startswith("squid"): return "squid"
        if f.startswith("envoy"): return "envoy"
        if f.startswith("zeek"): return "zeek"
        if f.startswith("coredns"): return "coredns"
        return "?"
    pos_fmt: Dict[str, int] = defaultdict(int)
    for l in pos:
        pos_fmt[fmt_of(l["file"])] += 1
    total_pos = len(pos) or 1
    for f in ("squid", "envoy", "zeek", "coredns"):
        if pos_fmt[f] < 0.20 * total_pos:
            errors.append(f"{f} pos {pos_fmt[f]} <20%")
    if not any(l["file"].startswith("zeek/tsv/") for l in pos) or not any(l["file"].startswith("zeek/json/") for l in pos):
        errors.append("Zeek needs both encodings")
    llm_p, mcp_p = set(), set()
    for l in pos:
        for ep in (l.get("attributes") or {}).get("endpoints") or []:
            if "openai" in ep: llm_p.add("openai")
            if "anthropic" in ep: llm_p.add("anthropic")
            if "googleapis" in ep: llm_p.add("google")
            if "mistral" in ep: llm_p.add("mistral")
            if "x.ai" in ep: llm_p.add("xai")
            if "groq" in ep: llm_p.add("groq")
            if "deepseek" in ep: llm_p.add("deepseek")
            if "cohere" in ep: llm_p.add("cohere")
            if "together" in ep: llm_p.add("together")
            if "notion" in ep: mcp_p.add("notion")
            if "linear" in ep: mcp_p.add("linear")
            if "mapbox" in ep: mcp_p.add("mapbox")
    if len(llm_p) < 6:
        errors.append(f"llm providers {llm_p}")
    if len(mcp_p) < 2:
        errors.append(f"mcp ops {mcp_p}")
    ipv6f = set()
    for l in all_labels:
        if l["polarity"] == "positive":
            src = (l.get("attributes") or {}).get("source", "")
            if ":" in src:
                ipv6f.add(fmt_of(l["file"]))
    if len(ipv6f) < 2:
        errors.append(f"IPv6 formats {ipv6f}")
    for f in ("squid", "envoy", "zeek", "coredns"):
        notes = " ".join(l.get("note", "") for l in neg if fmt_of(l["file"]) == f)
        kinds = ("lookalike", "non-API", "single contact")
        if f != "coredns":
            kinds = kinds + ("ten minutes",)
        for kind in kinds:
            if kind not in notes:
                errors.append(f"{f} missing hard-neg {kind}")
    # Squid line format: timestamp, one space, 6-wide elapsed, space, client
    squid_re = re.compile(r"^\d{10}\.\d{3} [ \d]{6} \S+ ")
    if "squid/access.log" in all_files:
        for i, line in enumerate(all_files["squid/access.log"]):
            if not line.strip():
                continue
            if not squid_re.match(line):
                errors.append(f"squid line {i+1} format fail: {line[:60]!r}")
                break
            elapsed_field = line[15:21]
            if len(elapsed_field) != 6:
                errors.append(f"squid line {i+1} elapsed width {len(elapsed_field)}")
                break
    for path, lines in all_files.items():
        content = [l for l in lines if l.strip() and not l.startswith("#")]
        if not content:
            continue
        bg = sum(1 for l in content if not any(h in l for h in LLM + MCP + NOT_API + LOOKALIKES))
        if bg < 0.5 * len(content):
            errors.append(f"{path} bg {bg}/{len(content)}")
    if IDN_LOOKALIKE not in LOOKALIKES:
        errors.append("IDN lookalike missing")
    try:
        assert IDN_LOOKALIKE.encode("ascii").decode("idna") == _IDN_UNICODE
    except Exception as e:
        errors.append(f"IDN round-trip failed: {e}")
    if "envoy/access.json.log" in all_files:
        prev = None
        for line in all_files["envoy/access.json.log"]:
            try:
                obj = json.loads(line)
            except Exception:
                continue
            st = obj.get("start_time")
            if not st:
                continue
            try:
                dt = datetime.strptime(st, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
            except ValueError:
                errors.append(f"envoy bad start_time {st}")
                continue
            if prev is not None and dt < prev:
                errors.append(f"envoy time went backwards {prev} -> {dt}")
            prev = dt
    bad_re = re.compile(r"\b172\.66\.\d+\.\d+\b|\b104\.20\.\d+\.\d+\b")
    for path, lines in all_files.items():
        for line in lines:
            if bad_re.search(line):
                errors.append(f"non-doc server IP in {path}")
                break
    if errors:
        for e in errors:
            print("SELF-CHECK FAIL:", e, file=sys.stderr)
        raise SystemExit(1)

def main() -> None:
    out_root = Path("bench/runtime/holdout")
    all_files: Dict[str, List[str]] = {}
    all_labels: List[Dict[str, Any]] = []

    sq, sq_l = make_squid()
    all_files["squid/access.log"] = sq
    all_labels.extend(sq_l)

    en, en_l = make_envoy()
    all_files["envoy/access.json.log"] = en
    all_labels.extend(en_l)

    zf, zl = make_zeek()
    all_files.update(zf)
    all_labels.extend(zl)

    cd, cd_l = make_coredns()
    all_files["coredns/coredns.log"] = cd
    all_labels.extend(cd_l)

    all_labels.sort(key=lambda l: (l["file"], l["line_start"], l["polarity"]))
    for i, lab in enumerate(all_labels):
        lab["id"] = f"L{i+1:04d}"

    readme = [
        "# Runtime holdout corpus", "",
        "Synthetic proxy, DNS and network-monitor logs for ORTHRUS runtime holdout (ADR-0032).",
        "Generated deterministically by `generate_holdout.py`.", "",
        "## Files", "",
        "| Path | Format |", "|------|--------|",
        "| `squid/access.log` | Squid native `squid` logformat |",
        "| `envoy/access.json.log` | Envoy JSON access log |",
        "| `zeek/tsv/dns.log` | Zeek dns.log (TSV) |",
        "| `zeek/tsv/http.log` | Zeek http.log (TSV) |",
        "| `zeek/tsv/ssl.log` | Zeek ssl.log (TSV) |",
        "| `zeek/json/dns.log` | Zeek dns.log (JSON) |",
        "| `zeek/json/http.log` | Zeek http.log (JSON) |",
        "| `zeek/json/ssl.log` | Zeek ssl.log (JSON) |",
        "| `coredns/coredns.log` | CoreDNS `log` plugin default |",
        "| `labels.yaml` | Labels (schema: bench/scorer/labels.schema.json) |",
        "", "CoreDNS capture spans less than ten minutes (no timestamps in the log format).", "",
    ]
    all_files["README.md"] = readme

    def q(s: str) -> str:
        return json.dumps(s, ensure_ascii=False)

    yaml_lines = ['corpus: "runtime/holdout"', "labels:"]
    for lab in all_labels:
        yaml_lines.append(f"- id: {q(lab['id'])}")
        yaml_lines.append(f"  file: {q(lab['file'])}")
        yaml_lines.append(f"  line_start: {lab['line_start']}")
        yaml_lines.append(f"  line_end: {lab['line_end']}")
        yaml_lines.append(f"  anchor_line: {lab['anchor_line']}")
        yaml_lines.append(f"  anchor: {q(lab['anchor'])}")
        yaml_lines.append(f"  polarity: {q(lab['polarity'])}")
        yaml_lines.append(f"  kind: {q(lab['kind'])}")
        yaml_lines.append(f"  rule: {q(lab['rule'])}")
        if "note" in lab:
            yaml_lines.append(f"  note: {q(lab['note'])}")
        attrs = lab.get("attributes")
        if attrs:
            yaml_lines.append("  attributes:")
            yaml_lines.append(f"    source: {q(attrs['source'])}")
            yaml_lines.append(f"    endpoint_class: {q(attrs['endpoint_class'])}")
            yaml_lines.append("    endpoints:")
            for ep in attrs["endpoints"]:
                yaml_lines.append(f"    - {q(ep)}")
    all_files["labels.yaml"] = yaml_lines

    self_check(all_files, all_labels)

    for rel, content in sorted(all_files.items()):
        write_text(out_root / rel, "\n".join(content) + "\n")

    print(f"Wrote {len(all_files)} files under {out_root}")
    print(f"Labels: {len(all_labels)} (pos={sum(1 for l in all_labels if l['polarity']=='positive')}, "
          f"neg={sum(1 for l in all_labels if l['polarity']=='negative')}, "
          f"unc={sum(1 for l in all_labels if l['polarity']=='uncertain')})")

if __name__ == "__main__":
    main()
