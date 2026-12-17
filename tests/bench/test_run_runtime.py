"""The runtime scorer and its runners (ADR-0032 O6, ADR-0033 O8)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from bench.labels import load_label_file
from bench.scorer.run_holdout import HoldoutError
from bench.scorer.run_runtime import LEDGER, build_dev, build_holdout, findings_for, main
from bench.scorer.runtime_score import score_runtime
from tests.conftest import REPO

DEV = REPO / "bench" / "runtime" / "dev"
UNSEAL = {"ORTHRUS_HOLDOUT_UNSEAL": "phase-10"}


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="module")
def dev_findings() -> list[dict[str, Any]]:
    return findings_for(DEV)[0]


def _score(findings: list[dict[str, Any]]) -> dict[str, Any]:
    return score_runtime(load_label_file(DEV / "labels.yaml"), findings, totals_only=False)


def test_the_dev_set_scores_with_every_format_stratum() -> None:
    report = build_dev()
    assert report["detector"] == "runtime-v1"
    assert set(report["by_format"]) == {"coredns", "envoy", "squid", "zeek"}
    t = report["totals"]
    assert (t["labels_positive"], t["tp"], t["fp"], t["fn"]) == (26, 26, 0, 0)


def test_a_missing_finding_is_a_false_negative(dev_findings: list[dict[str, Any]]) -> None:
    t = _score(dev_findings[1:])["totals"]
    assert (t["tp"], t["fn"], t["fp"]) == (25, 1, 0)


def test_an_unlabelled_source_is_a_false_positive(dev_findings: list[dict[str, Any]]) -> None:
    extra = {**dev_findings[0], "source": "10.99.0.1"}
    report = _score([*dev_findings, extra])
    assert report["totals"]["fp"] == 1
    assert report["details"]["false_positives"][0]["source"] == "10.99.0.1"


def test_a_duplicate_finding_does_not_match_twice(dev_findings: list[dict[str, Any]]) -> None:
    t = _score([*dev_findings, dict(dev_findings[0])])["totals"]
    assert (t["tp"], t["fp"]) == (26, 1)


def test_the_class_is_part_of_the_match(dev_findings: list[dict[str, Any]]) -> None:
    flipped = {**dev_findings[0], "endpoint_class": "mcp"}
    t = _score([flipped, *dev_findings[1:]])["totals"]
    assert (t["tp"], t["fp"], t["fn"]) == (25, 1, 1)


def test_sources_match_after_normalisation(dev_findings: list[dict[str, Any]]) -> None:
    v6 = next(f for f in dev_findings if ":" in f["source"])
    alt = {**v6, "source": "[" + v6["source"].upper() + "]:1"}
    t = _score([alt if f is v6 else f for f in dev_findings])["totals"]
    assert (t["tp"], t["fp"]) == (26, 0)


def test_endpoints_are_scored_by_set_equality(dev_findings: list[dict[str, Any]]) -> None:
    wrong = {**dev_findings[0], "endpoints": ["api.example.com"]}
    report = _score([wrong, *dev_findings[1:]])
    assert report["attributes"]["endpoints"] == {"assessed": 26, "matched": 25, "rate": "0.9615"}


def test_a_finding_on_an_uncertain_label_is_neutral(dev_findings: list[dict[str, Any]]) -> None:
    on_uncertain = {
        "file": "zeek/json/ssl.log",
        "line": 8,
        "source": "10.5.0.11",
        "endpoint_class": "llm",
        "endpoints": ["x.example"],
        "contacts": 4,
    }
    t = _score([*dev_findings, on_uncertain])["totals"]
    assert (t["fp"], t["uncertain_matched"]) == (0, 1)


def test_totals_only_reports_have_no_details(dev_findings: list[dict[str, Any]]) -> None:
    lf = load_label_file(DEV / "labels.yaml")
    assert "details" not in score_runtime(lf, dev_findings, totals_only=True)


# ---------------------------------------------------------------- holdout refusals
@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "bench" / "results").mkdir(parents=True)
    (root / "README").write_text("x")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _with_holdout(root: Path) -> None:
    hold = root / "bench" / "runtime" / "holdout"
    shutil.copytree(DEV, hold)
    labels = hold / "labels.yaml"
    labels.write_text(labels.read_text().replace("corpus: runtime/dev", "corpus: runtime/holdout"))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "holdout")


def test_holdout_needs_the_phase_10_unseal(repo: Path) -> None:
    for env in ({}, {"ORTHRUS_HOLDOUT_UNSEAL": "phase-9"}):
        with pytest.raises(HoldoutError, match="ORTHRUS_HOLDOUT_UNSEAL=phase-10"):
            build_holdout(env, bench=repo / "bench", repo=repo)


def _main(root: Path, environ: dict[str, str]) -> int:
    return main(["--set", "holdout"], environ, bench=root / "bench", repo=root)


def test_main_without_unseal_records_nothing(repo: Path) -> None:
    assert _main(repo, {}) == 2
    assert not (repo / "bench" / "results" / LEDGER).exists()


def test_main_records_a_refusal_as_a_failed_line(repo: Path) -> None:
    assert _main(repo, UNSEAL) == 2
    (line,) = (repo / "bench" / "results" / LEDGER).read_text().splitlines()
    assert json.loads(line) | {"commit": "x"} == {
        "commit": "x",
        "error": "missing_labels",
        "outcome": "failed",
        "phase": "phase-10",
    }


def test_main_appends_one_totals_line(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _with_holdout(repo)
    assert _main(repo, UNSEAL) == 0
    (line,) = (repo / "bench" / "results" / LEDGER).read_text().splitlines()
    assert json.loads(line)["outcome"] == "scored" and "details" not in line
    assert json.loads(capsys.readouterr().out) == json.loads(line)


def test_holdout_refuses_a_dirty_tree(repo: Path) -> None:
    _with_holdout(repo)
    (repo / "stray").write_text("x")
    with pytest.raises(HoldoutError, match="uncommitted") as exc:
        build_holdout(UNSEAL, bench=repo / "bench", repo=repo)
    assert exc.value.code == "dirty_tree"


def test_holdout_refuses_when_absent(repo: Path) -> None:
    with pytest.raises(HoldoutError) as exc:
        build_holdout(UNSEAL, bench=repo / "bench", repo=repo)
    assert exc.value.code == "missing_labels"


def test_holdout_is_scored_once_with_totals_only(repo: Path) -> None:
    _with_holdout(repo)
    line, ledger = build_holdout(UNSEAL, bench=repo / "bench", repo=repo)
    assert line["phase"] == "phase-10" and line["outcome"] == "scored"
    assert "details" not in line and "false_positives" not in json.dumps(line)
    assert set(line["by_format"]) == {"coredns", "envoy", "squid", "zeek"}
    assert ledger.name == LEDGER
    ledger.write_text(json.dumps(line) + "\n")
    with pytest.raises(HoldoutError) as exc:
        build_holdout(UNSEAL, bench=repo / "bench", repo=repo)
    assert exc.value.code == "already_scored"


def test_a_failed_attempt_does_not_count_as_a_scoring(repo: Path) -> None:
    _with_holdout(repo)
    ledger = repo / "bench" / "results" / LEDGER
    ledger.write_text('{"outcome":"failed","phase":"phase-10","error":"dirty_tree"}\n')
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "ledger")
    line, _ = build_holdout(UNSEAL, bench=repo / "bench", repo=repo)
    assert line["outcome"] == "scored"
