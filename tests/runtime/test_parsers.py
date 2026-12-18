"""Runtime log parsers on real output (ADR-0033 O1, O2, O7; docs/log-format-evidence/2026-12-15)."""

from __future__ import annotations

import functools
from decimal import Decimal
from pathlib import Path

import pytest

from orthrus.discover.runtime.parsers import detect_format, parse_log
from orthrus.errors import UsageError
from orthrus.policy.loader import load_policy
from orthrus.safety.limits import Limits
from tests.conftest import REPO, small

EV = REPO / "docs" / "log-format-evidence" / "2026-12-15"


@functools.cache
def limits() -> Limits:
    """Loaded on first use, so a broken loader fails tests, not collection."""
    return load_policy(REPO / "policy").limits()


def hosts(path: Path, fmt: str) -> list[tuple[int, str, str]]:
    return [(c.line, c.source, c.host) for c in parse_log(path, fmt, limits()).contacts]


def test_squid_native_lines_including_connect() -> None:
    parsed = parse_log(EV / "squid" / "access.log", "squid", limits())
    assert parsed.lines == 7 and parsed.lines_unparsed == 0
    assert parsed.contacts[0].ts == Decimal("1797356254.980")
    assert [(c.source, c.host) for c in parsed.contacts[:3]] == [
        ("172.30.0.3", "example.com"),
        ("172.30.0.3", "example.org:443"),
        ("172.30.0.3", "example.com:443"),
    ]


@pytest.mark.parametrize("enc", ["tsv", "json"])
def test_zeek_dns_http_ssl_in_both_encodings(enc: str) -> None:
    run_a = EV / "zeek" / "run-a-direct" / enc
    assert [h for _, _, h in hosts(run_a / "dns.log", "zeek")] == [
        "example.com",
        "example.org",
        "does-not-exist.invalid",
    ]
    assert [h for _, _, h in hosts(run_a / "http.log", "zeek")] == ["example.com"]
    assert [h for _, _, h in hosts(run_a / "ssl.log", "zeek")] == ["example.org"]
    run_b = EV / "zeek" / "run-b-proxied" / enc
    # the proxied CONNECT keeps its port in http.log; the TLS inside it has the real SNI
    assert [h for _, _, h in hosts(run_b / "http.log", "zeek")] == [
        "example.org:443",
        "example.com",
    ]
    ssl = parse_log(run_b / "ssl.log", "zeek", limits())
    assert [c.host for c in ssl.contacts] == ["example.org"]  # the no-SNI session has no host
    assert ssl.lines_unparsed == 0


def test_zeek_tsv_header_lines_count_as_lines() -> None:
    first = parse_log(EV / "zeek" / "run-a-direct" / "tsv" / "dns.log", "zeek", limits())
    assert first.contacts[0].line == 9
    assert first.contacts[0].ts == Decimal("1797356287.318043")


def test_envoy_json_with_ipv6_clients_and_null_upstream() -> None:
    parsed = parse_log(EV / "envoy" / "run-a-no-rewrite" / "access.json.log", "envoy", limits())
    assert parsed.lines_unparsed == 0
    assert [(c.source, c.host) for c in parsed.contacts][2:4] == [
        ("172.31.0.3", "other.example.net"),
        ("fd00:31::3", "svc.example.com"),
    ]
    assert parsed.contacts[0].ts == Decimal("1797363603.862")  # date -u: 19:40:03Z


def test_coredns_lines_have_no_time_and_bracketed_ipv6() -> None:
    parsed = parse_log(EV / "coredns" / "coredns.log", "coredns", limits())
    assert not parsed.timestamps and parsed.lines_unparsed == 0
    assert parsed.contacts[0].ts is None
    assert parsed.contacts[-1].source == "[fd00:31::4]:49875"
    assert parsed.contacts[-1].host == "example.com."


def test_coredns_startup_lines_are_counted_as_unparsed() -> None:
    parsed = parse_log(EV / "coredns" / "startup.txt", "coredns", limits())
    assert parsed.contacts == [] and parsed.lines_unparsed == 4


@pytest.mark.parametrize(
    ("rel", "fmt"),
    [
        ("squid/access.log", "squid"),
        ("envoy/run-a-no-rewrite/access.json.log", "envoy"),
        ("zeek/run-a-direct/tsv/dns.log", "zeek"),
        ("zeek/run-a-direct/json/ssl.log", "zeek"),
        ("coredns/coredns.log", "coredns"),
    ],
)
def test_formats_are_detected(rel: str, fmt: str) -> None:
    assert detect_format(EV / rel, limits()) == fmt


def test_an_unknown_format_is_refused_not_guessed(tmp_path: Path) -> None:
    (tmp_path / "x.log").write_text("hello world\n")
    with pytest.raises(UsageError, match="not recognised"):
        detect_format(tmp_path / "x.log", limits())
    with pytest.raises(UsageError, match="unknown log format"):
        parse_log(tmp_path / "x.log", "syslog", limits())


def test_garbage_lines_are_counted_never_guessed(tmp_path: Path) -> None:
    log = tmp_path / "a.log"
    log.write_text(
        "1797356254.980    321 10.0.0.1 TCP_TUNNEL/200 1 CONNECT api.openai.com:443 - "
        "HIER_DIRECT/x -\n"
        "not a squid line\n"
        '{"start_time": "nope"}\n'
    )
    parsed = parse_log(log, "squid", limits())
    assert len(parsed.contacts) == 1 and parsed.lines_unparsed == 2
    envoy = tmp_path / "e.log"
    envoy.write_text(
        '{"start_time":"bad","downstream_remote_address":"10.0.0.1","authority":"a"}\n[1]\n'
    )
    parsed = parse_log(envoy, "envoy", limits())
    assert parsed.contacts == [] and parsed.lines_unparsed == 2


def test_over_long_lines_are_skipped_and_still_numbered(tmp_path: Path) -> None:
    log = tmp_path / "c.log"
    ok = '[INFO] 10.0.0.1:1 - 1 "A IN a.b. udp 1 false 512" NOERROR qr 1 0.1s'
    log.write_text("x" * 200 + "\n" + ok + "\n")
    limits = small(max_log_line_bytes=80, max_log_file_bytes=10_000, max_log_lines=10)
    parsed = parse_log(log, "coredns", limits)
    assert parsed.lines_too_long == 1 and [c.line for c in parsed.contacts] == [2]
