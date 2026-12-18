"""`orthrus probe wellknown` against a local fixture server on 127.0.0.1 (P10-A4, ADR-0034 O4)."""

from __future__ import annotations

import functools
import json
from dataclasses import replace
from pathlib import Path

import pytest

from orthrus import cli, clock
from orthrus.discover.runtime.wellknown import (
    HostAllowlist,
    ProbeConfig,
    load_config,
    probe,
)
from orthrus.errors import EXIT_CLEAN, EXIT_FINDINGS, PolicyError
from orthrus.identity.manifest import validate
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.resources import default_policy_dir, schemas_dir
from tests.conftest import small
from tests.http_fixture import Fixture, fixture_server

CARD_PATH = "/.well-known/agent-card.json"
CATALOG_PATH = "/.well-known/ai-catalog.json"


@functools.cache
def policy() -> PolicySet:
    """Loaded on first use, so a broken loader fails tests, not collection."""
    return load_policy(default_policy_dir())


LIMITS = small(max_file_bytes=1 << 20, max_json_depth=16)


def card(**override: object) -> dict:
    doc: dict = {
        "name": "Recipe Agent",
        "description": "Helps with recipes.",
        "supportedInterfaces": [
            {
                "url": "https://agent.example/a2a",
                "protocolBinding": "JSONRPC",
                "protocolVersion": "1.0",
            }
        ],
        "version": "1.0.0",
        "capabilities": {},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {"id": "find", "name": "Find", "description": "Finds recipes.", "tags": ["food"]}
        ],
    }
    doc.update(override)
    return {k: v for k, v in doc.items() if v is not None}


def config(**override: int) -> ProbeConfig:
    return replace(load_config(policy()), **override)


def run(
    fx: Fixture,
    *,
    experimental: bool = False,
    cfg: ProbeConfig | None = None,
    sleeps: list[float] | None = None,
    origins: list[str] | None = None,
) -> dict:
    allow = HostAllowlist.from_doc({"hosts": origins or [fx.origin]})
    doc = probe(
        allow,
        cfg or config(),
        LIMITS,
        sleep=(sleeps.append if sleeps is not None else lambda _s: None),
        experimental=experimental,
        tool_version="0.10.0",
        policy_versions=policy().versions(),
    )
    validate(doc, schemas_dir(), "probe-v1.schema.json")
    return doc


def outcome(doc: dict, path: str = CARD_PATH) -> dict:
    (found,) = [r for r in doc["results"] if r["path"] == path]
    return found


def test_a_schema_valid_card_is_a_positive() -> None:
    with fixture_server() as fx:
        body = json.dumps(card()).encode()
        fx.route(CARD_PATH, body=body)
        res = outcome(run(fx))
    import hashlib

    assert (res["outcome"], res["status"], res["kind"]) == ("card", 200, "agent_card")
    assert res["card"] == {
        "name": "Recipe Agent",
        "version": "1.0.0",
        "sha256": hashlib.sha256(body).hexdigest(),
    }


@pytest.mark.parametrize(
    "broken",
    [
        {"skills": None},
        {"skills": []},
        {"supportedInterfaces": [{"url": "https://a.example", "protocolBinding": "JSONRPC"}]},
        {"name": ""},
        {"defaultOutputModes": None},
        {"skills": [{"id": "x", "name": "X", "description": "d"}]},
    ],
)
def test_a_card_missing_a_required_field_is_not_a_card(broken: dict) -> None:
    with fixture_server() as fx:
        fx.route(CARD_PATH, body=json.dumps(card(**broken)).encode())
        res = outcome(run(fx))
    assert (res["outcome"], res["card"]) == ("not_card", None)


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (404, b"", "not_found"),
        (500, b"{}", "http_status"),
        (200, b"<html>card</html>", "not_json"),
        (
            200,
            b'{"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": '
            b'{"a": {"a": {"a": {"a": 1}}}}}}}}}}}}}}}}}',
            "limit_exceeded",
        ),
    ],
)
def test_other_answers_are_negatives(status: int, body: bytes, expected: str) -> None:
    with fixture_server() as fx:
        fx.route(CARD_PATH, status=status, body=body)
        res = outcome(run(fx))
    assert (res["outcome"], res["status"], res["card"]) == (expected, status, None)


def test_a_body_one_byte_over_the_cap_is_too_large_and_at_the_cap_is_read() -> None:
    body = json.dumps(card()).encode()
    with fixture_server() as fx:
        fx.route(CARD_PATH, body=body)
        over = outcome(run(fx, cfg=config(max_body_bytes=len(body) - 1)))
        at = outcome(run(fx, cfg=config(max_body_bytes=len(body))))
    assert (over["outcome"], at["outcome"]) == ("too_large", "card")


def test_a_slow_server_times_out() -> None:
    with fixture_server() as fx:
        fx.route(CARD_PATH, body=b"{}", delay=2.5)
        res = outcome(run(fx, cfg=config(timeout_seconds=1)))
    assert (res["outcome"], res["status"]) == ("timeout", None)


def test_a_closed_port_is_an_error() -> None:
    with fixture_server() as fx:
        origin = fx.origin
    allow = HostAllowlist.from_doc({"hosts": [origin]})
    doc = probe(
        allow,
        config(),
        LIMITS,
        sleep=lambda _s: None,
        experimental=False,
        tool_version="0.10.0",
        policy_versions={},
    )
    assert doc["results"][0]["outcome"] == "error"


def test_a_redirect_within_the_allowlist_is_followed() -> None:
    with fixture_server() as fx:
        fx.route(CARD_PATH, status=302, Location="/cards/main.json")
        fx.route("/cards/main.json", body=json.dumps(card()).encode())
        res = outcome(run(fx))
        assert [p for _m, p, _h in fx.requests] == [CARD_PATH, "/cards/main.json"]
    assert (res["outcome"], res["redirects"]) == ("card", 1)


def test_redirects_stop_at_the_policy_maximum() -> None:
    with fixture_server() as fx:
        fx.route(CARD_PATH, status=301, Location="/r1")
        fx.route("/r1", status=307, Location="/r2")
        fx.route("/r2", status=308, Location="/r3")
        fx.route("/r3", body=json.dumps(card()).encode())
        stopped = outcome(run(fx, cfg=config(max_redirects=2)))
        followed = outcome(run(fx, cfg=config(max_redirects=3)))
    assert (stopped["outcome"], stopped["redirects"]) == ("too_many_redirects", 2)
    assert (followed["outcome"], followed["redirects"]) == ("card", 3)


def test_requests_are_paced_by_the_minimum_interval() -> None:
    sleeps: list[float] = []
    with fixture_server() as fx:
        fx.route(CARD_PATH, status=302, Location="/c.json")
        fx.route("/c.json", body=json.dumps(card()).encode())
        run(fx, experimental=True, sleeps=sleeps, cfg=config(min_interval_ms=250))
        assert len(fx.requests) == 3
    assert sleeps == [0.25, 0.25]  # no wait before the first request, one before each other


def test_experimental_paths_are_probed_only_on_request() -> None:
    with fixture_server() as fx:
        fx.route(CATALOG_PATH, body=b'{"entries": []}')
        plain = run(fx)
        assert CATALOG_PATH not in {p for _m, p, _h in fx.requests}
        flagged = run(fx, experimental=True)
    assert [r["path"] for r in plain["results"]] == [CARD_PATH]
    assert outcome(flagged, CATALOG_PATH)["outcome"] == "catalog_present"
    assert flagged["experimental"] is True


def test_a_catalog_that_is_not_an_object_is_not_a_catalog() -> None:
    with fixture_server() as fx:
        fx.route(CATALOG_PATH, body=b"[1, 2]")
        res = outcome(run(fx, experimental=True), CATALOG_PATH)
    assert res["outcome"] == "not_catalog"


@pytest.mark.parametrize("name", ["x" * 201, "bad\x1b[2Jname", "line\nbreak"])
def test_long_or_unprintable_card_text_is_not_echoed(name: str) -> None:
    with fixture_server() as fx:
        fx.route(CARD_PATH, body=json.dumps(card(name=name)).encode())
        res = outcome(run(fx))
    assert res["outcome"] == "card"
    assert res["card"]["name"] is None and res["card"]["version"] == "1.0.0"


def test_an_invalid_card_schema_in_policy_fails_closed(tmp_path: Path) -> None:
    import shutil

    shutil.copytree(default_policy_dir(), tmp_path / "policy")
    paths = tmp_path / "policy" / "wellknown" / "paths.yaml"
    paths.write_text(paths.read_text().replace("      type: object\n", "      type: 7\n", 1))
    with pytest.raises(PolicyError, match="card_schema"):
        load_config(load_policy(tmp_path / "policy"))


def test_output_is_byte_identical_across_runs() -> None:
    from orthrus.report.canonical_json import canonicalize

    with fixture_server() as fx:
        fx.route(CARD_PATH, body=json.dumps(card()).encode())
        fx.route(CATALOG_PATH, status=404)
        first = canonicalize(run(fx, experimental=True))
        second = canonicalize(run(fx, experimental=True))
    assert first == second


def test_cli_probe_reports_a_card_and_exits_1(tmp_path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(clock, "sleep", lambda _s: None)
    with fixture_server() as fx:
        fx.route(CARD_PATH, body=json.dumps(card()).encode())
        allow = tmp_path / "allow.yaml"
        allow.write_text(f'schema_version: "1"\nhosts:\n  - "{fx.origin}"\n')
        code = cli.main(["probe", "wellknown", "--allow", str(allow)])
    doc = json.loads(capsys.readouterr().out)
    validate(doc, schemas_dir(), "probe-v1.schema.json")
    assert code == EXIT_FINDINGS
    assert [(r["origin"], r["outcome"]) for r in doc["results"]] == [(fx.origin, "card")]
    assert "wellknown/paths.yaml" in doc["policy_versions"]


def test_cli_probe_without_a_card_exits_0(tmp_path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(clock, "sleep", lambda _s: None)
    with fixture_server() as fx:
        allow = tmp_path / "allow.yaml"
        allow.write_text(f'schema_version: "1"\nhosts:\n  - "{fx.origin}"\n')
        code = cli.main(
            ["probe", "wellknown", "--allow", str(allow), "--out", str(tmp_path / "p.json")]
        )
    assert code == EXIT_CLEAN
    assert json.loads((tmp_path / "p.json").read_text())["results"][0]["outcome"] == "not_found"
    capsys.readouterr()
