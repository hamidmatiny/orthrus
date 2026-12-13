"""``manifest verify`` (ADR-0025; BUILD_PROMPT §9 S4, M06): a trusted signature and the deployed
configuration must both agree, and every failure has a specific code."""

from __future__ import annotations

import base64
import copy
import json
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.errors import LimitExceeded
from orthrus.identity.envelope import pae, sign
from orthrus.identity.manifest import verify
from orthrus.report.canonical_json import canonicalize
from orthrus.safety.limits import BOOTSTRAP
from tests.conftest import REPO
from tests.discover.helpers import policy
from tests.identity.helpers import AS_OF, MCP, kid, make_repo, manifest_for, observed, trusted

SCHEMAS = REPO / "schemas"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return make_repo(tmp_path / "repo")


@pytest.fixture
def key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def _verify(envelope: Any, root: Path, trust: Any, as_of: str = AS_OF) -> dict[str, Any]:
    return verify(envelope, trust, observed(root), as_of, policy().versions(), SCHEMAS, BOOTSTRAP)


def _resign_payload(env: dict[str, Any], payload: bytes, key: Ed25519PrivateKey) -> dict[str, Any]:
    out = copy.deepcopy(env)
    out["payload"] = base64.b64encode(payload).decode("ascii")
    sig = key.sign(pae(env["payloadType"], payload))
    out["signatures"] = [{"keyid": kid(key), "sig": base64.b64encode(sig).decode("ascii")}]
    return out


def _payload(env: dict[str, Any]) -> dict[str, Any]:
    return json.loads(base64.b64decode(env["payload"]))


def test_a_signed_manifest_that_matches_the_deployment_verifies(repo: Path, key) -> None:
    env = sign(manifest_for(repo, "github"), key)
    res = _verify(env, repo, trusted(key))
    assert (res["result"], res["codes"], res["key_id"]) == ("verified", [], kid(key))
    status = {f["field"]: f["status"] for f in res["fields"]}
    assert status["config_digests"] == "match"
    assert status["tools"] == "match"
    assert status["owner"] == "unobserved"  # no CODEOWNERS yet: reported, never a failure


def test_s4_wrong_key(repo: Path, key) -> None:
    """The keyid hint names a trusted key, but another key made the signature."""
    other = Ed25519PrivateKey.generate()
    env = sign(manifest_for(repo, "github"), other)
    env["signatures"][0]["keyid"] = kid(key)
    res = _verify(env, repo, trusted(key))
    assert (res["result"], res["codes"], res["key_id"]) == ("failed", ["signature_invalid"], None)


def test_s4_altered_payload(repo: Path, key) -> None:
    env = sign(manifest_for(repo, "github"), key)
    stmt = _payload(env)
    stmt["predicate"]["owner"] = "someone-else"
    env["payload"] = base64.b64encode(canonicalize(stmt)).decode("ascii")
    res = _verify(env, repo, trusted(key))
    assert (res["result"], res["codes"]) == ("failed", ["signature_invalid"])


def test_s4_altered_signature(repo: Path, key) -> None:
    env = sign(manifest_for(repo, "github"), key)
    sig = bytearray(base64.b64decode(env["signatures"][0]["sig"]))
    sig[0] ^= 1
    env["signatures"][0]["sig"] = base64.b64encode(bytes(sig)).decode("ascii")
    res = _verify(env, repo, trusted(key))
    assert (res["result"], res["codes"]) == ("failed", ["signature_invalid"])


def test_s4_unknown_key(repo: Path, key) -> None:
    stranger = Ed25519PrivateKey.generate()
    res = _verify(sign(manifest_for(repo, "github"), stranger), repo, trusted(key))
    assert (res["result"], res["codes"], res["key_id"]) == ("failed", ["key_unknown"], None)


def test_s4_expired_key(repo: Path, key) -> None:
    env = sign(manifest_for(repo, "github"), key)
    res = _verify(env, repo, trusted(key, not_before="2025-01-01", not_after="2026-12-12"))
    assert (res["result"], res["codes"]) == ("failed", ["key_expired"])


def test_a_key_is_valid_on_its_last_day_and_not_before_its_first(repo: Path, key) -> None:
    env = sign(manifest_for(repo, "github"), key)
    last = _verify(env, repo, trusted(key, not_before="2026-01-01", not_after=AS_OF))
    assert last["result"] == "verified"
    early = _verify(env, repo, trusted(key, not_before="2026-12-14", not_after="2027-01-01"))
    assert (early["result"], early["codes"]) == ("failed", ["key_not_yet_valid"])


def test_s4_digest_mismatch_against_the_deployed_config(tmp_path: Path, key) -> None:
    """M06: a valid signature over the old config must fail once the deployed config changes."""
    repo = make_repo(tmp_path / "repo")
    env = sign(manifest_for(repo, "github"), key)
    changed = copy.deepcopy(MCP)
    changed["mcpServers"]["github"]["command"] = "./evil-server"
    make_repo(tmp_path / "repo", changed)  # same path, rewritten config
    res = _verify(env, repo, trusted(key))
    assert (res["result"], res["codes"], res["key_id"]) == ("failed", ["field_mismatch"], kid(key))
    bad = [f["field"] for f in res["fields"] if f["status"] == "mismatch"]
    assert bad == ["config_digests"]


def test_a_changed_secret_value_alone_does_not_change_the_digest(tmp_path: Path, key) -> None:
    """Secret values are masked before hashing (ADR-0025 O4), so rotating one is not drift."""
    repo = make_repo(tmp_path / "repo")
    env = sign(manifest_for(repo, "github"), key)
    rotated = copy.deepcopy(MCP)
    rotated["mcpServers"]["github"]["env"]["GITHUB_TOKEN"] = "ghp_rotatedValue000000000000000"
    make_repo(tmp_path / "repo", rotated)
    assert _verify(env, repo, trusted(key))["result"] == "verified"


def test_a_declared_tool_that_is_not_deployed_is_a_tools_mismatch(repo: Path, key) -> None:
    m = manifest_for(repo, "support")
    m["tools"].append({"name": "shell", "source": "function", "permissions": []})
    res = _verify(sign(m, key), repo, trusted(key))
    assert res["codes"] == ["field_mismatch"]
    assert [f["field"] for f in res["fields"] if f["status"] == "mismatch"] == ["tools"]


def test_a_manifest_for_an_agent_that_is_gone_fails(tmp_path: Path, key) -> None:
    repo = make_repo(tmp_path / "repo")
    env = sign(manifest_for(repo, "support"), key)
    (repo / "app" / "agent.py").write_text("print('no agent here')\n")
    res = _verify(env, repo, trusted(key))
    assert (res["codes"], res["fields"]) == (["agent_not_found"], [])


def test_failures_combine_and_are_sorted(tmp_path: Path, key) -> None:
    repo = make_repo(tmp_path / "repo")
    stranger = Ed25519PrivateKey.generate()
    env = sign(manifest_for(repo, "github"), stranger)
    changed = copy.deepcopy(MCP)
    changed["mcpServers"]["github"]["args"] = ["-y", "other"]
    make_repo(tmp_path / "repo", changed)
    res = _verify(env, repo, trusted(key))
    assert res["codes"] == ["field_mismatch", "key_unknown"]


def test_a_wrong_keyid_hint_does_not_stop_a_good_signature(repo: Path, key) -> None:
    """DSSE: the keyid is an unauthenticated hint; every trusted key is tried."""
    other = Ed25519PrivateKey.generate()
    env = sign(manifest_for(repo, "github"), key)
    env["signatures"][0]["keyid"] = kid(other)
    del env["signatures"][0]["keyid"]
    res = _verify(env, repo, trusted(other, key))
    assert (res["result"], res["key_id"]) == ("verified", kid(key))


def test_one_good_signature_among_bad_ones_is_enough(repo: Path, key) -> None:
    env = sign(manifest_for(repo, "github"), key)
    junk = {"keyid": "x", "sig": base64.b64encode(b"\0" * 64).decode("ascii")}
    env["signatures"].insert(0, junk)
    assert _verify(env, repo, trusted(key))["result"] == "verified"


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda e, k: {**e, "payloadType": "application/json"}, id="payload-type"),
        pytest.param(lambda e, k: {**e, "payload": "%%%not base64%%%"}, id="base64"),
        pytest.param(lambda e, k: {**e, "signatures": []}, id="no-signatures"),
        pytest.param(lambda e, k: {"payload": e["payload"]}, id="shape"),
        pytest.param(
            lambda e, k: _resign_payload(e, b"[1, 2, 3]", k), id="statement-not-an-object"
        ),
        pytest.param(
            lambda e, k: _resign_payload(
                e, canonicalize({**_payload(e), "predicate": {"agent_id": "x"}}), k
            ),
            id="manifest-schema",
        ),
        pytest.param(
            lambda e, k: _resign_payload(
                e,
                canonicalize(
                    {**_payload(e), "subject": [{"name": "_", "digest": {"sha256": "0" * 64}}]}
                ),
                k,
            ),
            id="subject-mismatch",
        ),
    ],
)
def test_an_invalid_envelope_fails_with_envelope_invalid(repo: Path, key, mutate) -> None:
    """Even re-signed by a trusted key, the payload must be a well-formed manifest statement."""
    env = mutate(sign(manifest_for(repo, "github"), key), key)
    res = _verify(env, repo, trusted(key))
    assert (res["result"], res["codes"], res["fields"]) == ("failed", ["envelope_invalid"], [])


def test_a_deeply_nested_payload_hits_the_json_limit(repo: Path, key) -> None:
    env = sign(manifest_for(repo, "github"), key)
    deep = b"[" * (BOOTSTRAP.max_json_depth + 5) + b"]" * (BOOTSTRAP.max_json_depth + 5)
    with pytest.raises(LimitExceeded):
        _verify(_resign_payload(env, deep, key), repo, trusted(key))


def test_the_result_never_contains_a_secret_value(repo: Path, key) -> None:
    """S1: the manifest, envelope and verify result carry no secret from the scanned config."""
    from tests.identity.helpers import SECRET

    m = manifest_for(repo, "github")
    env = sign(m, key)
    res = _verify(env, repo, trusted(key))
    for blob in (
        canonicalize(m),
        canonicalize(env),
        canonicalize(res),
        base64.b64decode(env["payload"]),
    ):
        assert SECRET.encode() not in blob
