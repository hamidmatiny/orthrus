"""P3-A5: make bench-dev wiring, on a temporary bench (never iterated against bench/dev)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from bench.corpora import fetch, load_manifest
from bench.scorer import run_dev
from orthrus.discover.static.finding import CredentialRef, StaticFinding, ToolRef
from orthrus.policy.loader import load_policy
from orthrus.report.canonical_json import canonicalize
from tests.bench.tarballs import gz_tarball, tree_sha256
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
    assert report["detector"] == "static-v2"
    assert "surfaces/frameworks.yaml" in report["policy_versions"]
    m = report["micro"]
    assert (m["tp"], m["fp"], m["fn"]) == (1, 0, 0)
    assert report["reports"][0]["corpus"] == "dev/python"


def test_output_is_byte_identical(tmp_path: Path) -> None:
    bench = make_bench(tmp_path)
    assert canonicalize(run_dev.build(bench, REPO / "policy")) == canonicalize(
        run_dev.build(bench, REPO / "policy")
    )


def _committed_bench(tmp_path: Path) -> Path:
    bench = make_bench(tmp_path / "bench")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t")):
        subprocess.run(["git", "-C", str(tmp_path), "config", k, v], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", "labels"], check=True)
    return bench


def test_a_committed_corpus_is_scored(tmp_path: Path) -> None:
    report = run_dev.build(_committed_bench(tmp_path), REPO / "policy")
    assert (report["micro"]["tp"], report["micro"]["fp"]) == (1, 0)


def test_an_untracked_file_in_a_labelled_corpus_is_refused_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _committed_bench(tmp_path)
    (bench / "dev" / "python" / "new_agent.py").write_text(AGENT, encoding="utf-8")
    scanned: list[Path] = []
    monkeypatch.setattr(run_dev, "scan", lambda root, *a, **k: scanned.append(root))
    with pytest.raises(
        SystemExit, match=r"uncommitted or untracked changes: bench/dev/python/new_agent\.py"
    ):
        run_dev.build(bench, REPO / "policy")
    assert scanned == []  # refused before any scan


def test_an_uncommitted_label_change_is_refused_by_name(tmp_path: Path) -> None:
    bench = _committed_bench(tmp_path)
    labels = bench / "dev" / "python" / "labels.yaml"
    labels.write_text(labels.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match=r"bench/dev/python/labels\.yaml"):
        run_dev.build(bench, REPO / "policy")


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


# ADR-0014 O1: the static-v1 starting points are frozen; the current state is checked against the
# last dev_deltas.jsonl line instead (tests/bench/test_deltas.py).
STARTING_POINTS = {
    "dev_v1.json": "f830c690eb124226b0661c5da98392c8d0e1e3b2994efd3bfb60dfba18900db4",
    "dev2_v1.json": "9034fcce2e0a71eef21038993cc9fd1e9ed0ed68b0a0f017b3d039dc5cfe59cf",
}


# ADR-0026 O5: author-dev's starting point, frozen at static-v2 before F09.
AUTHOR_START = (
    "author_dev_v1.json",
    "134c2d864ec4216626641a58615ab9545d893550242006bda438e5b3389d386d",
)


# ADR-0040 O3: dev3's starting point, frozen at static-v2 before F10.
DEV3_START = (
    "dev3_v1.json",
    "56f5d125eb778656e8cd454ad134a7bf6063ce2cc943ce80de83c17c674ddc56",
)


def test_dev3_starting_point_is_frozen() -> None:
    name, digest = DEV3_START
    data = (REPO / "bench" / "results" / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == digest
    doc = json.loads(data)
    assert (doc["detector"], doc["corpus_set"]) == ("static-v2", "dev3")
    assert (doc["micro"]["tp"], doc["micro"]["labels_positive"]) == (5, 17)


def test_a_dev3_build_is_recorded_in_the_scoring_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _dev2_bench(tmp_path, monkeypatch, "dev3")
    run_dev.build(bench, REPO / "policy", "dev3")
    log = bench / "results" / "dev_scoring_runs.jsonl"
    [line] = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert (line["corpus"], line["totals"]["tp"]) == ("dev3", 1)


def test_a_listing_keeps_every_finding_and_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-0040 O5 (2026-12-31): the logged inspection path lists every finding of every
    repository, and the run is in the scoring-run log like any other."""
    bench = _dev2_bench(tmp_path, monkeypatch)
    monkeypatch.setattr(run_dev, "BENCH", bench)
    monkeypatch.setattr(run_dev, "default_policy_dir", lambda: REPO / "policy")
    out = tmp_path / "list.json"
    assert run_dev.main(["--set", "dev2", "--list", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    listed = {
        r["repo"]: [(f["file"], f["line_start"]) for f in r["findings"]] for r in doc["reports"]
    }
    assert listed == {"acme/bot": [("app.py", 3)], "zeta/cfg": []}
    log = bench / "results" / "dev_scoring_runs.jsonl"
    [line] = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert (line["corpus"], line["run"], doc["scoring_run"]) == ("dev2", 1, 1)


def test_author_dev_starting_point_is_frozen() -> None:
    name, digest = AUTHOR_START
    data = (REPO / "bench" / "results" / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == digest
    doc = json.loads(data)
    assert (doc["detector"], doc["corpus_set"]) == ("static-v2", "author_dev")
    assert data == canonicalize(doc) + b"\n"


@pytest.mark.parametrize("name", sorted(STARTING_POINTS))
def test_starting_points_are_frozen(name: str) -> None:
    data = (REPO / "bench" / "results" / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == STARTING_POINTS[name]
    doc = json.loads(data)
    assert doc["detector"] == "static-v1"
    assert data == canonicalize(doc) + b"\n"


def _dev2_bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, set_name: str = "dev2") -> Path:
    """A bench/ whose remote dev set holds two fetched repositories in two strata."""
    bench = tmp_path / "bench"
    (bench / set_name).mkdir(parents=True)
    cache = tmp_path / "cache"
    monkeypatch.setenv("ORTHRUS_CACHE", str(cache))
    limits = load_policy(REPO / "policy").limits()
    lines = ["repos:"]
    blobs = {}
    for repo, stratum, line in (("acme/bot", "python", 3), ("zeta/cfg", "config_only", 3)):
        body = AGENT.encode() if stratum == "python" else b"x = 1\n\n\n"
        blob = gz_tarball({f"top-{stratum}/app.py": body})
        blobs[repo] = blob
        commit = ("b" if stratum == "python" else "c") * 40
        lines += [
            f'  - repo: "{repo}"',
            f'    stratum: "{stratum}"',
            f'    commit: "{commit}"',
            f'    tarball_url: "https://codeload.github.com/{repo}/tar.gz/{commit}"',
            f'    tarball_sha256: "{hashlib.sha256(blob).hexdigest()}"',
            f"    tarball_bytes: {len(blob)}",
            f'    tree_sha256: "{tree_sha256({"t/app.py": body})}"',
        ]
        anchor = "Agent(" if stratum == "python" else "x = 1"
        polarity = "positive" if stratum == "python" else "negative"
        doc = {
            "corpus": set_name,
            "repo": repo,
            "labels": [
                {
                    **_label(
                        "L0001",
                        line if polarity == "positive" else 1,
                        anchor,
                        polarity,
                        framework="openai-agents",
                    )
                }
            ],
        }
        d = bench / set_name / repo.replace("/", "__")
        d.mkdir()
        (d / "labels.yaml").write_text(json.dumps(doc), encoding="utf-8")
    (bench / set_name / "manifest.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for entry in load_manifest(set_name, bench):
        blob = blobs[entry.repo]
        fetch(entry, cache, limits, lambda _u, dest, _m, b=blob: dest.write_bytes(b))
    return bench


def test_dev2_scores_every_repository_by_stratum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = run_dev.build(_dev2_bench(tmp_path, monkeypatch), REPO / "policy", "dev2")
    assert report["corpus_set"] == "dev2"
    assert [r["corpus"] for r in report["reports"]] == ["dev2", "dev2"]
    assert [r["repo"] for r in report["reports"]] == ["acme/bot", "zeta/cfg"]
    strata = report["by_stratum"]
    assert sorted(strata) == ["config_only", "python"]
    assert (strata["python"]["tp"], strata["python"]["fn"]) == (1, 0)
    assert strata["config_only"]["labels_negative"] == 1
    assert (report["micro"]["tp"], report["micro"]["fp"]) == (1, 0)


def test_dev2_refuses_an_unfetched_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _dev2_bench(tmp_path, monkeypatch)
    monkeypatch.setenv("ORTHRUS_CACHE", str(tmp_path / "empty"))
    with pytest.raises(SystemExit, match="is not fetched"):
        run_dev.build(bench, REPO / "policy", "dev2")


def test_dev2_refuses_a_repository_without_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _dev2_bench(tmp_path, monkeypatch)
    (bench / "dev2" / "zeta__cfg" / "labels.yaml").unlink()
    with pytest.raises(SystemExit, match="has no labels file"):
        run_dev.build(bench, REPO / "policy", "dev2")


def test_refuses_a_set_that_is_not_a_dev_set(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="refusing non-dev set oss_holdout"):
        run_dev.build(make_bench(tmp_path), REPO / "policy", "oss_holdout")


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


def test_author_dev_is_scored_like_dev2_with_named_repositories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-0026 O2: author-dev is a remote dev set, scored per repository and per stratum."""
    bench = _dev2_bench(tmp_path, monkeypatch, "author_dev")
    report = run_dev.build(bench, REPO / "policy", "author_dev")
    assert report["corpus_set"] == "author_dev"
    assert [r["repo"] for r in report["reports"]] == ["acme/bot", "zeta/cfg"]
    assert sorted(report["by_stratum"]) == ["config_only", "python"]
    assert (report["micro"]["tp"], report["micro"]["fp"]) == (1, 0)
    (bench / "author_dev" / "zeta__cfg" / "labels.yaml").unlink()
    with pytest.raises(SystemExit, match="author_dev repository zeta/cfg has no labels file"):
        run_dev.build(bench, REPO / "policy", "author_dev")


def test_dev3_is_scored_like_dev2_with_named_repositories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-0039: fresh draw #1 is the remote dev set dev3, scored per repository and stratum."""
    bench = _dev2_bench(tmp_path, monkeypatch, "dev3")
    report = run_dev.build(bench, REPO / "policy", "dev3")
    assert report["corpus_set"] == "dev3"
    assert [r["repo"] for r in report["reports"]] == ["acme/bot", "zeta/cfg"]
    assert sorted(report["by_stratum"]) == ["config_only", "python"]
