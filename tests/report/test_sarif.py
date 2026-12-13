"""SARIF 2.1.0 export (ADR-0023 O4): results per agent, threshold, levels, locations."""

from __future__ import annotations

import pytest

from orthrus.report.sarif import FINGERPRINT, KINDS, artifact_uri, to_sarif
from orthrus.report.schemas import validate_sarif
from tests.report.fixtures import report_inventory


def _run(threshold: str = "low") -> dict:
    return to_sarif(report_inventory().to_dict(), threshold)["runs"][0]


def _by_name(run: dict) -> dict[str, dict]:
    inv = {a.id: a.name for a in report_inventory().agents}
    return {inv[r["partialFingerprints"][FINGERPRINT]]: r for r in run["results"]}


@pytest.mark.parametrize("threshold", ["low", "medium", "high", "critical"])
def test_valid_against_the_official_schema(threshold: str) -> None:
    validate_sarif(to_sarif(report_inventory().to_dict(), threshold))


def test_one_result_per_agent_sorted_by_id_with_kind_rules() -> None:
    run = _run()
    ids = [r["partialFingerprints"][FINGERPRINT] for r in run["results"]]
    assert ids == sorted(a.id for a in report_inventory().agents)
    rules = run["tool"]["driver"]["rules"]
    assert [r["id"] for r in rules] == list(KINDS) == sorted(KINDS)
    for r in run["results"]:
        assert rules[r["ruleIndex"]]["id"] == r["ruleId"]


def test_levels_follow_the_band_and_unscored_is_a_warning() -> None:
    got = {n: r["level"] for n, r in _by_name(_run()).items()}
    assert got == {
        "triage": "warning",  # medium
        "review": "error",  # high
        "worker": "error",  # critical
        "helper": "note",  # low
        "filesystem": "warning",  # not scored
        "10.0.0.7": "warning",  # not scored
    }


def test_threshold_drops_lower_bands_but_never_unscored_agents() -> None:
    assert sorted(_by_name(_run("high"))) == ["10.0.0.7", "filesystem", "review", "worker"]
    assert sorted(_by_name(_run("critical"))) == ["10.0.0.7", "filesystem", "worker"]
    assert sorted(_by_name(_run("medium"))) == [
        "10.0.0.7",
        "filesystem",
        "review",
        "triage",
        "worker",
    ]
    with pytest.raises(ValueError, match="unknown risk band"):
        to_sarif(report_inventory().to_dict(), "severe")


def test_locations_are_relative_encoded_and_static_only() -> None:
    results = _by_name(_run())
    triage = results["triage"]["locations"]
    assert [x["physicalLocation"]["artifactLocation"]["uri"] for x in triage] == [
        "src/alt.py",
        "src/triage.py",
    ]
    loc = triage[1]["physicalLocation"]
    assert loc["artifactLocation"]["uriBaseId"] == "%SRCROOT%"
    assert loc["region"] == {"startLine": 40, "endLine": 47}
    worker = results["worker"]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert worker == "deploy/worker%20deploy.yaml"
    assert "locations" not in results["10.0.0.7"]


def test_artifact_uri_encodes_everything_but_slashes() -> None:
    assert artifact_uri("a b/c#d?e%f.py") == "a%20b/c%23d%3Fe%25f.py"


def test_properties_carry_names_only_and_the_run_context() -> None:
    run = _run()
    review = _by_name(run)["review"]["properties"]["orthrus"]
    assert review["credential_refs"] == ["secrets.ANTHROPIC_API_KEY"]
    assert review["risk"] == {"score": "70.0", "band": "high"}
    ctx = run["properties"]["orthrus"]
    assert ctx["as_of"] == "2026-12-06" and ctx["sarif_threshold"] == "low"
    assert [s["path"] for s in ctx["skipped"]] == ["src/big.py", "vendor/deep.json"]
