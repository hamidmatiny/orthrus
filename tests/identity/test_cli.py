"""``orthrus manifest keygen|init|sign|verify`` end to end, with ephemeral keys in tmp_path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orthrus.cli import main
from orthrus.identity.manifest import validate
from tests.conftest import REPO
from tests.identity.helpers import AS_OF, MCP, SECRET, make_repo

SCHEMAS = REPO / "schemas"


def _setup(tmp_path: Path) -> dict[str, Path]:
    p = {
        "repo": make_repo(tmp_path / "repo"),
        "key": tmp_path / "keys" / "signing.pem",
        "trust": tmp_path / "keys" / "trust.json",
        "m": tmp_path / "manifests",
    }
    p["key"].parent.mkdir()
    argv = ["manifest", "keygen", "--private", str(p["key"]), "--trust-out", str(p["trust"])]
    assert main([*argv, "--not-before", "2026-01-01", "--not-after", "2027-12-31"]) == 0
    assert main(["manifest", "init", str(p["repo"]), "--out", str(p["m"]), "--as-of", AS_OF]) == 0
    return p


def _sign_all(p: dict[str, Path]) -> list[Path]:
    envs = []
    for m in sorted(p["m"].glob("*.manifest.json")):
        env = m.with_suffix(".dsse.json")
        assert main(["manifest", "sign", str(m), "--key", str(p["key"]), "--out", str(env)]) == 0
        envs.append(env)
    return envs


def _verify(p: dict[str, Path], env: Path, out: Path) -> int:
    argv = ["manifest", "verify", str(env), "--trust", str(p["trust"]), "--path", str(p["repo"])]
    return main([*argv, "--as-of", AS_OF, "--out", str(out)])


def test_init_sign_verify_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = _setup(tmp_path)
    manifests = sorted(p["m"].glob("*.manifest.json"))
    assert len(manifests) == 2  # the MCP server and the framework agent
    for m in manifests:
        validate(json.loads(m.read_bytes()), SCHEMAS, "manifest-v1.schema.json")
        assert SECRET.encode() not in m.read_bytes()
    for env in _sign_all(p):
        out = tmp_path / "result.json"
        assert _verify(p, env, out) == 0
        res = json.loads(out.read_bytes())
        validate(res, SCHEMAS, "verify-v1.schema.json")
        assert res["result"] == "verified"
    assert "verified: urn:orthrus:agent:static:" in capsys.readouterr().err


def test_verify_exits_one_when_the_deployment_changed(tmp_path: Path) -> None:
    p = _setup(tmp_path)
    envs = _sign_all(p)
    changed = json.loads(json.dumps(MCP))
    changed["mcpServers"]["github"]["command"] = "./evil-server"
    make_repo(p["repo"], changed)
    codes = [_verify(p, e, tmp_path / f"r{i}.json") for i, e in enumerate(envs)]
    assert sorted(codes) == [0, 1]  # the framework agent is unchanged; the MCP server is not


def test_verify_output_is_byte_identical_across_runs(tmp_path: Path) -> None:
    p = _setup(tmp_path)
    env = _sign_all(p)[0]
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    assert _verify(p, env, a) == _verify(p, env, b) == 0
    assert a.read_bytes() == b.read_bytes()


def test_a_file_that_is_not_json_is_an_invalid_envelope(tmp_path: Path) -> None:
    p = _setup(tmp_path)
    junk = tmp_path / "junk.json"
    junk.write_text("{not json")
    out = tmp_path / "r.json"
    assert _verify(p, junk, out) == 1
    assert json.loads(out.read_bytes())["codes"] == ["envelope_invalid"]


def test_an_invalid_trust_file_is_a_usage_error(tmp_path: Path) -> None:
    p = _setup(tmp_path)
    env = _sign_all(p)[0]
    p["trust"].write_text('{"schema_version": "1", "keys": []}')
    assert _verify(p, env, tmp_path / "r.json") == 2
    assert not (tmp_path / "r.json").exists()


def test_sign_refuses_a_manifest_that_fails_its_schema(tmp_path: Path) -> None:
    p = _setup(tmp_path)
    m = sorted(p["m"].glob("*.manifest.json"))[0]
    doc = json.loads(m.read_bytes())
    doc["owner"] = ""
    m.write_text(json.dumps(doc))
    out = tmp_path / "e.json"
    assert main(["manifest", "sign", str(m), "--key", str(p["key"]), "--out", str(out)]) == 2
    assert not out.exists()


def test_init_can_select_one_agent_and_refuses_an_unknown_one(tmp_path: Path) -> None:
    p = _setup(tmp_path)
    one = sorted(p["m"].glob("*.manifest.json"))[0]
    aid = json.loads(one.read_bytes())["agent_id"]
    out = tmp_path / "one"
    argv = ["manifest", "init", str(p["repo"]), "--out", str(out), "--as-of", AS_OF]
    assert main([*argv, "--agent", aid]) == 0
    assert [x.name for x in out.iterdir()] == [one.name]
    assert main([*argv, "--agent", "urn:orthrus:agent:static:0000000000000000"]) == 2


def test_keygen_requires_an_end_date(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = [
        "manifest",
        "keygen",
        "--private",
        str(tmp_path / "k"),
        "--trust-out",
        str(tmp_path / "t"),
    ]
    assert main(argv) == 2
    assert "--not-after YYYY-MM-DD is required" in capsys.readouterr().err
    assert not (tmp_path / "k").exists()


def test_bad_dates_are_usage_errors(tmp_path: Path) -> None:
    p = _setup(tmp_path)
    env = _sign_all(p)[0]
    argv = ["manifest", "verify", str(env), "--trust", str(p["trust"]), "--path", str(p["repo"])]
    assert main([*argv, "--as-of", "2026-13-45"]) == 2
