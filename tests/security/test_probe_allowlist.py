"""S2 for `probe wellknown`: deny by default, exact origins, nothing sent off the allowlist
(BUILD_PROMPT §0.10, §9 S2, P10-A4, ADR-0034 O3, O4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orthrus import cli, clock
from orthrus.discover.runtime.wellknown import HostAllowlist, parse_origin
from orthrus.errors import EXIT_USAGE, UsageError
from tests.http_fixture import fixture_server
from tests.runtime.test_wellknown import CARD_PATH, card, outcome, run


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "sleep", lambda _s: None)


def _cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], allow_text: str | None
) -> tuple[int, str]:
    args = ["probe", "wellknown"]
    if allow_text is not None:
        allow = tmp_path / "allow.yaml"
        allow.write_text(allow_text)
        args += ["--allow", str(allow)]
    code = cli.main(args)
    cap = capsys.readouterr()
    assert cap.out == ""
    return code, cap.err


def test_no_allowlist_probes_nothing(tmp_path, capsys) -> None:
    with fixture_server() as fx:
        code, err = _cli(tmp_path, capsys, None)
        assert fx.requests == []
    assert code == EXIT_USAGE
    assert "deny by default, nothing was probed" in err


@pytest.mark.parametrize(
    "text",
    [
        'schema_version: "1"\n',
        'schema_version: "1"\nhosts: []\n',
        'schema_version: "1"\nfiles: [a.log]\n',
    ],
)
def test_an_allowlist_without_hosts_probes_nothing(tmp_path, capsys, text: str) -> None:
    code, err = _cli(tmp_path, capsys, text)
    assert code == EXIT_USAGE
    assert "names no hosts" in err


@pytest.mark.parametrize(
    "entry",
    [
        "https://*.example.com",
        "https://api.example.com:*",
        "https://api.exampl?.com",
        "https://api.example.com/?q=1",
    ],
)
def test_wildcard_hosts_invalidate_the_allowlist(tmp_path, capsys, entry: str) -> None:
    code, err = _cli(tmp_path, capsys, f'schema_version: "1"\nhosts:\n  - "{entry}"\n')
    assert code == EXIT_USAGE
    assert "no wildcards" in err


@pytest.mark.parametrize(
    "entry",
    [
        "api.example.com",
        "https://api.example.com/.well-known/agent-card.json",
        "https://[a-z].example",
        "https://api.example.com;q=1",
        "https://api.example.com/#x",
        "https://user:pw@api.example.com",
        "https://user@api.example.com",
        "ftp://api.example.com",
        "file:///etc/passwd",
        "https://api.example.com:99999",
        "https://",
        "https://bad_label.example",
    ],
)
def test_entries_that_are_not_origins_invalidate_the_allowlist(entry: str) -> None:
    with pytest.raises(UsageError, match="not an origin"):
        HostAllowlist.from_doc({"hosts": [entry]})


@pytest.mark.parametrize(
    "spelling",
    [
        "https://api.example.com",
        "https://API.Example.COM",
        "https://api.example.com.",
        "https://api.example.com:443",
        "https://api.example.com/",
    ],
)
def test_case_trailing_dot_and_default_port_name_one_origin(spelling: str) -> None:
    origin = parse_origin(spelling)
    assert origin == parse_origin("https://api.example.com")
    assert str(origin) == "https://api.example.com"


def test_unicode_names_become_a_labels_and_homographs_do_not_match() -> None:
    assert str(parse_origin("https://bücher.example")) == "https://xn--bcher-kva.example"
    allow = HostAllowlist.from_doc({"hosts": ["https://api.example.com"]})
    cyrillic_a = "https://\u0430pi.example.com"
    assert parse_origin(cyrillic_a) is not None
    assert not allow.allows(parse_origin(cyrillic_a))
    assert not allow.allows(parse_origin("https://api.example.com.evil.example"))
    assert not allow.allows(parse_origin("http://api.example.com"))
    assert not allow.allows(parse_origin("https://api.example.com:8443"))


def test_ip_literals_are_compared_in_canonical_form() -> None:
    allow = HostAllowlist.from_doc({"hosts": ["http://[fd00:0::1]:8080"]})
    assert allow.allows(parse_origin("http://[FD00::1]:8080"))
    assert not allow.allows(parse_origin("http://[fd00::2]:8080"))


@pytest.mark.parametrize(
    "location",
    [
        "{other}/.well-known/agent-card.json",
        "//127.0.0.1:{other_port}/x",
        "https://127.0.0.1:{port}/x",
        "http://user@127.0.0.1:{port}/x",
        "http://localhost:{port}/x",
    ],
)
def test_a_redirect_off_the_allowlist_is_not_followed(location: str) -> None:
    with fixture_server() as fx, fixture_server() as other:
        other.route(CARD_PATH, body=json.dumps(card()).encode())
        other.route("/x", body=json.dumps(card()).encode())
        target = location.format(other=other.origin, other_port=other.port, port=fx.port)
        fx.route(CARD_PATH, status=302, Location=target)
        res = outcome(run(fx))
        assert other.requests == []
        assert [p for _m, p, _h in fx.requests] == [CARD_PATH]
    assert (res["outcome"], res["status"], res["card"]) == ("redirect_off_allowlist", 302, None)


def test_requests_are_get_with_three_headers_and_no_credentials(monkeypatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("NETRC", "/nonexistent")
    with fixture_server() as fx:
        fx.route(CARD_PATH, status=302, Location="/c.json", Set_Cookie="session=abc")
        fx.route("/c.json", body=json.dumps(card()).encode())
        res = outcome(run(fx))
        sent = fx.requests
    assert res["outcome"] == "card"  # reached directly: no proxy from the environment
    assert [m for m, _p, _h in sent] == ["GET", "GET"]
    for _m, _p, headers in sent:
        assert {k.lower() for k in headers} == {"host", "user-agent", "accept"}
        assert headers["User-Agent"] == "orthrus/0.10.0"
        assert headers["Host"] == f"127.0.0.1:{fx.port}"
