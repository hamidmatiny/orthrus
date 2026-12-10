"""P3-A5: make bench-dev wiring, on a temporary bench (never iterated against bench/dev)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bench.scorer import run_dev
from orthrus.discover.static.finding import CredentialRef, StaticFinding, ToolRef
from orthrus.policy.loader import load_policy
from orthrus.report.canonical_json import canonicalize
from tests.conftest import REPO

AGENT = "from agents import Agent\n\nsupport = Agent(name='s', tools=[lookup], model='gpt-4o')\n"


def _label(lid: str, line: int, anchor: str, polarity: str, **attrs: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": lid,
        "file": "app.py",
        "line_start": line,
        "line_end": line,
        "anchor_line": line,
        "anchor": anchor,
        "polarity": polarity,
        "kind": "framework_agent",
        "rule": "D1.K1" if polarity == "positive" else "D2",
    }
    if polarity == "positive":
        item["attributes"] = attrs
    else:
        item["note"] = "test"
    return item


def make_bench(root: Path, corpus: str = "dev/python") -> Path:
    stratum = root / "dev" / corpus.split("/")[-1]
    stratum.mkdir(parents=True)
    (stratum / "app.py").write_text(AGENT, encoding="utf-8")
    labels = [
        _label("L0001", 3, "Agent(", "positive", framework="openai-agents", tools=["lookup"]),
        _label("L0002", 1, "from agents", "negative"),
    ]
    (stratum / "labels.yaml").write_text(
        json.dumps({"corpus": corpus, "labels": labels}), encoding="utf-8"
    )
    return root


def test_scores_temporary_bench(tmp_path: Path) -> None:
    report = run_dev.build(make_bench(tmp_path), REPO / "policy")
    assert report["detector"] == "static-v1"
    assert "surfaces/frameworks.yaml" in report["policy_versions"]
    m = report["micro"]
    assert (m["tp"], m["fp"], m["fn"]) == (1, 0, 0)
    assert report["reports"][0]["corpus"] == "dev/python"


def test_output_is_byte_identical(tmp_path: Path) -> None:
    bench = make_bench(tmp_path)
    assert canonicalize(run_dev.build(bench, REPO / "policy")) == canonicalize(
        run_dev.build(bench, REPO / "policy")
    )


def test_refuses_a_holdout_corpus_placed_under_dev(tmp_path: Path) -> None:
    bench = make_bench(tmp_path, corpus="dev/python")
    path = bench / "dev" / "python" / "labels.yaml"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["corpus"] = "synthetic_holdout"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(SystemExit, match="refusing non-dev corpus"):
        run_dev.build(bench, REPO / "policy")


def test_bench_finding_never_carries_values() -> None:
    f = StaticFinding(
        "mcp_server_config",
        ".cursor/mcp.json",
        3,
        3,
        '"gh"',
        "gh",
        framework="cursor",
        provider="unknown",
        tools=(ToolRef("gh", "mcp_server"),),
        credentials=(CredentialRef("GITHUB_TOKEN", "env", True),),
        enabled=False,
    )
    assert run_dev.to_bench_finding(f, 7) == {
        "id": "f0007",
        "file": ".cursor/mcp.json",
        "line_start": 3,
        "line_end": 3,
        "kind": "mcp_server_config",
        "attributes": {
            "credential_refs": ["GITHUB_TOKEN"],
            "enabled": False,
            "framework": "cursor",
            "model_provider": "unknown",
            "tools": ["gh"],
        },
    }


def test_provider_outside_label_enum_is_omitted() -> None:
    f = StaticFinding("framework_agent", "a.py", 1, 1, "a", "a", provider="cohere")
    assert "model_provider" not in run_dev.to_bench_finding(f, 1)["attributes"]


def test_committed_dev_v1_matches_a_fresh_run() -> None:
    committed = (REPO / "bench" / "results" / "dev_v1.json").read_bytes()
    assert committed == canonicalize(run_dev.build()) + b"\n"


def test_findings_doc_scans_past_limits_and_counts_them(tmp_path: Path) -> None:
    """ADR-0011: benchmark scans use continue_on_limit and report how many files they skipped."""
    deep = '{"mcpServers": {"a": ' + "[" * 80 + "]" * 80 + "}}"
    root = tmp_path / "corpus"
    (root / ".kiro" / "settings").mkdir(parents=True)
    (root / ".kiro" / "settings" / "mcp.json").write_text(deep, encoding="utf-8")
    (root / ".cursor").mkdir()
    (root / ".cursor" / "mcp.json").write_text(
        '{"mcpServers": {"fs": {"command": "npx"}}}', encoding="utf-8"
    )
    doc = run_dev.findings_doc(root, load_policy(REPO / "policy"))
    assert doc["files_skipped_limit"] == 1
    assert [f["file"] for f in doc["findings"]] == [".cursor/mcp.json"]
