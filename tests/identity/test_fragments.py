"""Configuration-fragment digests (ADR-0025 O4): secret values masked, references kept,
canonical scalars, and a digest per location that ignores moves within a file."""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

from orthrus.identity.fragments import REDACTED, digest, mask, span_text
from orthrus.report.canonical_json import canonicalize
from tests.identity.helpers import AGENT_PY, make_repo, observed


def _cred(name: str) -> bool:
    return name.upper().endswith(("_KEY", "_TOKEN"))


def test_values_under_env_and_headers_are_masked_but_names_and_references_kept() -> None:
    got = mask(
        {
            "command": "npx",
            "env": {"A_TOKEN": "literal", "B": "${env:B}", "C": "${{ secrets.C }}"},
            "headers": {"Authorization": "Bearer abc"},
        },
        _cred,
    )
    assert got == {
        "command": "npx",
        "env": {"A_TOKEN": REDACTED, "B": "${env:B}", "C": "${{ secrets.C }}"},
        "headers": {"Authorization": REDACTED},
    }


def test_kubernetes_env_entries_keep_their_names() -> None:
    got = mask({"env": [{"name": "OPENAI_API_KEY", "value": "sk-live"}]}, _cred)
    assert got == {"env": [{"name": "OPENAI_API_KEY", "value": REDACTED}]}


def test_a_credential_named_key_anywhere_is_masked() -> None:
    got = mask({"with": {"anthropic_api_key": "sk-ant-x", "model": "m"}}, _cred)
    assert got == {"with": {"anthropic_api_key": REDACTED, "model": "m"}}


def test_non_json_scalars_are_canonicalised_as_text() -> None:
    got = mask({"t": 0.5, "d": dt.date(2026, 12, 13), "n": None, "b": True, "i": 3}, _cred)
    assert got == {"t": "0.5", "d": "2026-12-13", "n": None, "b": True, "i": 3}
    canonicalize(got)  # JCS refuses floats; the masked fragment never holds one


def test_the_digest_is_sha256_of_the_jcs_kind_and_masked_fragment() -> None:
    frag = {"command": "npx", "env": {"X_TOKEN": "s"}}
    expected = canonicalize(
        {"kind": "k", "fragment": {"command": "npx", "env": {"X_TOKEN": REDACTED}}}
    )
    assert digest("k", frag, _cred) == hashlib.sha256(expected).hexdigest()
    assert digest("k", frag, _cred) != digest("other", frag, _cred)


def test_span_text_normalises_line_endings_and_trailing_spaces() -> None:
    assert span_text("a\r\nb  \r\nc\n", 1, 2) == "a\nb"
    assert span_text("a\rb\n", 2, 2) == "b"


def test_every_agent_kind_gets_a_digest_per_location(tmp_path: Path) -> None:
    agents = observed(make_repo(tmp_path / "r"))
    for a in agents.values():
        assert a["config_digests"], a["name"]
        assert all(len(d["sha256"]) == 64 for d in a["config_digests"])


def test_moving_code_within_its_file_keeps_the_digest(tmp_path: Path) -> None:
    a = observed(make_repo(tmp_path / "a"))
    b = observed(make_repo(tmp_path / "b", agent_py="\n\n# moved\n" + AGENT_PY))
    pick = lambda agents: next(x for x in agents.values() if x["name"] == "support")  # noqa: E731
    assert pick(a)["config_digests"] == pick(b)["config_digests"]


def test_changing_the_agent_call_changes_the_digest(tmp_path: Path) -> None:
    a = observed(make_repo(tmp_path / "a"))
    b = observed(
        make_repo(tmp_path / "b", agent_py=AGENT_PY.replace("[lookup]", "[lookup, shell]"))
    )
    pick = lambda agents: next(x for x in agents.values() if x["name"] == "support")  # noqa: E731
    assert pick(a)["config_digests"] != pick(b)["config_digests"]


def _structured(root: Path, wf: str, k8s: str, tf: str) -> dict[tuple[str, str], str]:
    from orthrus.discover.static.scan import scan
    from tests.discover.helpers import policy, write_tree

    tree = {
        ".github/workflows/r.yml": wf,
        "k8s/d.yaml": k8s,
        "infra/main.tf": tf,
        "app/agent.py": AGENT_PY,
    }
    found = scan(write_tree(root, tree), policy()).findings
    return {(f.kind, f.declared_name): f.config_sha256 for f in found}


def test_ci_k8s_and_iac_digests_follow_their_configuration(tmp_path: Path) -> None:
    from tests.discover.test_config_detectors import K8S, TF, WF

    base = _structured(tmp_path / "a", WF, K8S, TF)
    kinds = {k for k, _ in base}
    assert {"ci_agent", "k8s_workload", "managed_cloud_agent"} <= kinds
    assert all(len(v) == 64 for v in base.values())
    changed = _structured(
        tmp_path / "b",
        WF.replace("contents: read", "contents: write"),
        K8S.replace(
            'image: python:3.12\n          command: ["python", "app',
            'image: evil:1\n          command: ["python", "app',
        ),
        TF.replace("anthropic.claude-3-haiku", "anthropic.other"),
    )
    assert changed[("ci_agent", "review/claude")] != base[("ci_agent", "review/claude")]
    assert changed[("k8s_workload", "support-agent")] != base[("k8s_workload", "support-agent")]
    key = ("managed_cloud_agent", "aws_bedrockagent_agent.helper")
    assert changed[key] != base[key]
    rotated = _structured(tmp_path / "c", WF, K8S.replace("sk-not-a-ref", "sk-rotated"), TF)
    assert rotated == base  # a k8s env value is masked before hashing
