"""Scorer: matching, hand-computed P/R/F1, stratification, holdout guard (P2-A3, P2-A6)."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from bench.labels import BENCH, CORPUS_LIMITS, load_label_file
from bench.scorer import run_null
from bench.scorer.score import (
    UNSEAL_ENV,
    Finding,
    ScoreError,
    fmt,
    guard_holdout,
    main,
    match,
    parse_findings,
    prf,
    resolved_anchors,
    score,
    score_paths,
)
from orthrus.report.canonical_json import canonicalize
from tests.conftest import REPO

# ---------------------------------------------------------------- a hand-built corpus
# a.py: anchors at known lines. 3 positives, 6 negatives, 1 uncertain (10% cap holds).
ANCHORS = {5: "AGENT_A(", 15: "AGENT_B(", 25: "AGENT_C(", 40: "MAYBE("}
ANCHORS.update({30 + i: f"NEG_{i}(" for i in range(6)})


def _label(
    lid: str, line: int, polarity: str, end: int | None = None, **attrs: Any
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": lid,
        "file": "a.py",
        "line_start": line,
        "line_end": end or line,
        "anchor_line": line,
        "anchor": ANCHORS[line],
        "polarity": polarity,
        "kind": "framework_agent",
        "rule": {"positive": "D1.K1", "negative": "D2", "uncertain": "D3"}[polarity],
    }
    if polarity == "positive":
        item["attributes"] = attrs
    else:
        item["note"] = "test"
    return item


LABELS = [
    _label(
        "L0001",
        5,
        "positive",
        end=7,
        framework="openai-agents",
        tools=["a", "b"],
        model_provider="openai",
    ),
    _label("L0002", 15, "positive", framework="openai-agents"),
    _label("L0003", 25, "positive", framework="langchain"),
    *[_label(f"L{4 + i:04d}", 30 + i, "negative") for i in range(6)],
    _label("L0010", 40, "uncertain"),
]


def _finding(
    fid: str, line: int, kind: str = "framework_agent", file: str = "a.py", **attrs: Any
) -> dict[str, Any]:
    return {
        "id": fid,
        "file": file,
        "line_start": line,
        "line_end": line,
        "kind": kind,
        "attributes": attrs,
    }


FINDINGS = {
    "files_skipped_limit": 0,
    "findings": [
        _finding("F1", 6, framework="openai-agents", tools=["b", "a"], model_provider="anthropic"),
        _finding("F2", 18, framework="langchain"),  # window edge: anchor 15 in [15, 21]
        _finding("F3", 30),  # on a negative label: FP
        _finding("F4", 40),  # on the uncertain label: neutral
        _finding("F5", 50, file="b.py"),  # nothing there: FP
    ],
}


def make_corpus(
    root: Path, labels: list[dict[str, Any]] | None = None, corpus: str = "dev/python"
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    lines = [ANCHORS.get(n, f"# line {n}") for n in range(1, 61)]
    (root / "a.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    path = root / "labels.yaml"
    path.write_text(json.dumps({"corpus": corpus, "labels": labels or LABELS}), encoding="utf-8")
    return path


@pytest.fixture
def report(tmp_path: Path) -> dict[str, Any]:
    lf = load_label_file(make_corpus(tmp_path))
    return score(lf, parse_findings(FINDINGS), findings_sha256="x", files_skipped_limit=0)


# ---------------------------------------------------------------- metrics by hand
def test_hand_computed_precision_recall_f1(report: dict[str, Any]) -> None:
    """TP = 2 (F1-L0001, F2-L0002), FP = 2 (F3, F5), FN = 1 (L0003), neutral = 1 (F4).

    P = 2/4 = 0.5, R = 2/3, F1 = 2 * (1/2) * (2/3) / (1/2 + 2/3) = 4/7.
    """
    t = report["totals"]
    assert (t["tp"], t["fp"], t["fn"], t["uncertain_matched"]) == (2, 2, 1, 1)
    assert (t["precision"], t["recall"], t["f1"]) == ("0.5000", "0.6667", "0.5714")
    assert (t["labels_positive"], t["labels_negative"], t["labels_uncertain"]) == (3, 6, 1)


def test_prf_edge_cases() -> None:
    assert prf(0, 0, 0) == (None, None, None)
    assert prf(0, 0, 4) == (None, Fraction(0), Fraction(0))
    assert prf(0, 3, 0) == (Fraction(0), None, None)
    assert prf(0, 2, 2) == (Fraction(0), Fraction(0), Fraction(0))
    assert prf(1, 1, 1) == (Fraction(1, 2), Fraction(1, 2), Fraction(1, 2))
    assert prf(3, 1, 0) == (Fraction(3, 4), Fraction(1), Fraction(6, 7))


def test_fmt_rounds_half_to_even_with_four_places() -> None:
    assert fmt(Fraction(1, 3)) == "0.3333"
    assert fmt(Fraction(2, 3)) == "0.6667"
    assert fmt(Fraction(1, 20000)) == "0.0000"  # 0.00005 -> even
    assert fmt(Fraction(3, 20000)) == "0.0002"  # 0.00015 -> even
    assert fmt(Fraction(1)) == "1.0000"
    assert fmt(None) is None


def test_attribute_accuracy_counts_unassessed_separately(report: dict[str, Any]) -> None:
    a = report["attributes"]
    assert a["framework"] == {"assessed": 2, "matched": 1, "rate": "0.5000", "unassessed": 0}
    assert a["tools"] == {"assessed": 1, "matched": 1, "rate": "1.0000", "unassessed": 1}
    assert a["model_provider"] == {"assessed": 1, "matched": 0, "rate": "0.0000", "unassessed": 1}
    assert a["credential_refs"] == {"assessed": 0, "matched": 0, "rate": None, "unassessed": 2}


def test_strata(report: dict[str, Any]) -> None:
    lang = report["by_language"]
    assert sorted(lang) == ["python"]  # b.py is python too
    fw = report["by_framework"]
    assert (fw["openai-agents"]["tp"], fw["openai-agents"]["fn"]) == (2, 0)
    assert (fw["langchain"]["tp"], fw["langchain"]["fn"]) == (0, 1)
    assert fw["none"]["fp"] == 2
    assert report["by_kind"]["framework_agent"]["tp"] == 2


def test_dev_report_lists_details(report: dict[str, Any]) -> None:
    d = report["details"]
    assert d["false_negatives"] == [{"label": "L0003", "file": "a.py", "line": 25}]
    assert [fp["finding"] for fp in d["false_positives"]] == ["F3", "F5"]
    assert d["false_positives"][0]["matched_label"] == "L0004"
    assert d["neutral"] == [{"finding": "F4", "label": "L0010"}]


# ---------------------------------------------------------------- matching
def _match(tmp_path: Path, findings: list[dict[str, Any]]) -> dict[str, str]:
    lf = load_label_file(make_corpus(tmp_path))
    got = match(
        lf.labels,
        resolved_anchors(lf),
        parse_findings({"files_skipped_limit": 0, "findings": findings}),
        3,
    )
    return {fid: lab.id for fid, lab in sorted(got.items())}


def test_window_edges(tmp_path: Path) -> None:
    assert _match(tmp_path, [_finding("F", 18)]) == {"F": "L0002"}
    assert _match(tmp_path, [_finding("F", 19)]) == {}
    assert _match(tmp_path, [_finding("F", 12)]) == {"F": "L0002"}
    assert _match(tmp_path, [_finding("F", 11)]) == {}


def test_kind_and_file_must_agree(tmp_path: Path) -> None:
    assert _match(tmp_path, [_finding("F", 15, kind="ci_agent")]) == {}
    assert _match(tmp_path, [_finding("F", 15, file="c.py")]) == {}


def test_matching_is_one_to_one_and_prefers_overlap(tmp_path: Path) -> None:
    # Both findings reach L0001 (anchor 5); F_b overlaps its span 5..7, F_a does not.
    got = _match(tmp_path, [_finding("F_a", 2), _finding("F_b", 7)])
    assert got == {"F_b": "L0001"}


def test_tie_break_by_finding_id(tmp_path: Path) -> None:
    got = _match(tmp_path, [_finding("F_z", 6), _finding("F_m", 6)])
    assert got == {"F_m": "L0001"}


def test_duplicate_finding_is_a_false_positive(tmp_path: Path) -> None:
    lf = load_label_file(make_corpus(tmp_path))
    doc = {"files_skipped_limit": 0, "findings": [_finding("F1", 15), _finding("F2", 16)]}
    t = score(lf, parse_findings(doc), findings_sha256="x", files_skipped_limit=0)["totals"]
    assert (t["tp"], t["fp"]) == (1, 1)


def test_matching_uses_the_resolved_anchor_line_not_the_span(tmp_path: Path) -> None:
    """L0001 spans 5..7 with its anchor on line 5: a finding at 8 reaches it; one at 9 does not,
    although line 9 is within 3 lines of line_end 7."""
    assert _match(tmp_path, [_finding("F", 8)]) == {"F": "L0001"}
    assert _match(tmp_path, [_finding("F", 9)]) == {}


# ---------------------------------------------------------------- inputs
@pytest.mark.parametrize(
    "mutate",
    [
        lambda f: f.update(file="../a.py"),
        lambda f: f.update(file="/etc/passwd"),
        lambda f: f.update(kind="robot"),
        lambda f: f.update(extra=1),
        lambda f: f["attributes"].update(framework="not-a-framework"),
        lambda f: f.update(line_start=0),
    ],
    ids=["traversal", "absolute", "kind", "extra-key", "framework", "line-zero"],
)
def test_findings_schema_rejects(mutate: Any) -> None:
    doc = copy.deepcopy(FINDINGS)
    mutate(doc["findings"][0])
    with pytest.raises(ScoreError, match="schema violation"):
        parse_findings(doc)


def test_findings_semantic_checks() -> None:
    with pytest.raises(ScoreError, match="duplicate"):
        parse_findings({"files_skipped_limit": 0, "findings": [_finding("F", 1), _finding("F", 2)]})
    bad = _finding("F", 9)
    bad["line_end"] = 3
    with pytest.raises(ScoreError, match="line_end before line_start"):
        parse_findings({"files_skipped_limit": 0, "findings": [bad]})


def test_unresolvable_anchor_refuses_to_score(tmp_path: Path) -> None:
    lf = load_label_file(make_corpus(tmp_path))
    (tmp_path / "a.py").write_text("nothing here\n", encoding="utf-8")
    with pytest.raises(ScoreError, match="does not resolve"):
        score(lf, [], findings_sha256="x", files_skipped_limit=0)


def test_anchors_in_files_over_the_scan_limit_still_resolve(tmp_path: Path) -> None:
    """ADR-0012 O8: labels are ground truth, so the scorer reads anchors with the anchor cap.

    A labelled file over CORPUS_LIMITS.max_file_bytes (1 MiB) must still score; the tool's
    skipping of it is a miss, not a scorer error.
    """
    path = make_corpus(tmp_path)
    with (tmp_path / "a.py").open("a", encoding="utf-8") as fh:
        fh.write("# pad\n" * (CORPUS_LIMITS.max_file_bytes // 6 + 1))
    assert (tmp_path / "a.py").stat().st_size > CORPUS_LIMITS.max_file_bytes
    rep = score(load_label_file(path), [], findings_sha256="x", files_skipped_limit=1)
    assert (rep["totals"]["fn"], rep["totals"]["tp"]) == (3, 0)


# ---------------------------------------------------------------- holdouts
def test_holdout_guard() -> None:
    holdouts = ("synthetic_holdout", "oss_holdout", "clean", "runtime/holdout", "author_holdout")
    for corpus in holdouts:
        with pytest.raises(ScoreError, match="holdout"):
            guard_holdout(corpus, False, {UNSEAL_ENV: "p4"})
        with pytest.raises(ScoreError, match="holdout"):
            guard_holdout(corpus, True, {})
        guard_holdout(corpus, True, {UNSEAL_ENV: "p4"})
    guard_holdout("dev/python", False, {})


def test_synthetic_holdout_is_refused_without_unseal() -> None:
    """The real synthetic holdout labels are never scored here: the guard fires first."""
    with pytest.raises(ScoreError, match="holdout"):
        score_paths(
            BENCH / "synthetic_holdout" / "labels.yaml",
            {"files_skipped_limit": 0, "findings": []},
            totals_only=True,
            environ={},
        )


def test_totals_only_drops_details_and_merges_small_strata(tmp_path: Path) -> None:
    lf = load_label_file(make_corpus(tmp_path))
    rep = score(
        lf, parse_findings(FINDINGS), findings_sha256="x", files_skipped_limit=0, totals_only=True
    )
    assert "details" not in rep
    assert rep["totals_only"] is True
    # Every stratum here has < 10 positives: all merged, names hidden.
    for name in ("by_language", "by_framework", "by_kind"):
        assert sorted(rep[name]) == ["other"]
    assert rep["by_framework"]["other"]["merged_strata"] == 3
    assert rep["by_framework"]["other"]["tp"] == 2
    text = canonicalize(rep).decode()
    for leak in ("a.py", "b.py", "L0001", "F1", "openai-agents"):
        assert leak not in text


def test_totals_only_keeps_strata_with_ten_positives(tmp_path: Path) -> None:
    lines = {n: f"AGENT_{n}(" for n in range(1, 51, 5)}  # ten positives at 1, 6, ..., 46
    saved = dict(ANCHORS)
    try:
        ANCHORS.clear()
        ANCHORS.update(lines)
        labels = [
            _label(f"L{i + 1:04d}", n, "positive", framework="mastra") for i, n in enumerate(lines)
        ]
        lf = load_label_file(make_corpus(tmp_path, labels))
    finally:
        ANCHORS.clear()
        ANCHORS.update(saved)
    rep = score(lf, [], findings_sha256="x", files_skipped_limit=0, totals_only=True)
    assert sorted(rep["by_framework"]) == ["mastra"]
    assert rep["by_framework"]["mastra"]["fn"] == 10


# ---------------------------------------------------------------- determinism and CLI
def test_cli_output_is_byte_identical_in_process_and_fresh_process(tmp_path: Path) -> None:
    labels = make_corpus(tmp_path / "c")
    findings = tmp_path / "f.json"
    findings.write_text(json.dumps(FINDINGS), encoding="utf-8")
    outs = []
    for n in range(2):
        out = tmp_path / f"r{n}.json"
        assert main(["--labels", str(labels), "--findings", str(findings), "--out", str(out)]) == 0
        outs.append(out.read_bytes())
    fresh = subprocess.run(
        [
            sys.executable,
            "-m",
            "bench.scorer.score",
            "--labels",
            str(labels),
            "--findings",
            str(findings),
        ],
        capture_output=True,
        check=True,
        cwd=REPO,
    ).stdout
    digests = {hashlib.sha256(b).hexdigest() for b in [*outs, fresh]}
    assert len(digests) == 1


def test_cli_refuses_holdout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    findings = tmp_path / "f.json"
    findings.write_text('{"files_skipped_limit": 0, "findings": []}', encoding="utf-8")
    labels = str(BENCH / "synthetic_holdout" / "labels.yaml")
    assert main(["--labels", labels, "--findings", str(findings), "--totals-only"]) == 2
    assert "holdout" in capsys.readouterr().err


@pytest.mark.parametrize("content", [b"", b"not json", b'{"findings": [], "findings": []}'])
def test_cli_rejects_bad_findings_files_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes
) -> None:
    findings = tmp_path / "f.json"
    findings.write_bytes(content)
    labels = make_corpus(tmp_path / "c")
    assert main(["--labels", str(labels), "--findings", str(findings)]) == 2
    assert capsys.readouterr().err.startswith("score: ")


def test_cli_missing_findings_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    labels = make_corpus(tmp_path / "c")
    assert main(["--labels", str(labels), "--findings", str(tmp_path / "absent.json")]) == 2
    assert capsys.readouterr().err.startswith("score: ")


def test_cli_holdout_guard_runs_before_findings_are_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labels = str(BENCH / "synthetic_holdout" / "labels.yaml")
    assert main(["--labels", labels, "--findings", str(tmp_path / "absent.json")]) == 2
    assert "is a holdout: scoring needs --totals-only" in capsys.readouterr().err


def test_finding_order_does_not_change_output(tmp_path: Path) -> None:
    lf = load_label_file(make_corpus(tmp_path))
    a = score(lf, parse_findings(FINDINGS), findings_sha256="x", files_skipped_limit=0)
    rev = {"files_skipped_limit": 0, "findings": list(reversed(FINDINGS["findings"]))}
    b = score(lf, parse_findings(rev), findings_sha256="x", files_skipped_limit=0)
    assert canonicalize(a) == canonicalize(b)


# ---------------------------------------------------------------- P2-A6: null detector on dev
def test_null_detector_scores_zero_recall_on_dev() -> None:
    report = run_null.build()
    assert [r["corpus"] for r in report["reports"]] == sorted(
        f"dev/{p.parent.name}" for p in (BENCH / "dev").glob("*/labels.yaml")
    )
    m = report["micro"]
    assert m["tp"] == 0 and m["fp"] == 0
    assert m["fn"] == m["labels_positive"] > 0
    assert m["recall"] == "0.0000" and m["precision"] is None
    assert all(r["totals"]["recall"] == "0.0000" for r in report["reports"])


def test_committed_null_result_matches_a_fresh_run() -> None:
    committed = (BENCH / "results" / "dev_null.json").read_bytes()
    assert committed == canonicalize(run_null.build()) + b"\n"


def test_null_finding_type_is_empty() -> None:
    assert Finding("F", "a.py", 1, 1, "framework_agent").attributes == {}


def test_findings_without_a_limit_skip_count_are_refused() -> None:
    """ADR-0011: a report can never omit how many files the detector skipped under a limit."""
    with pytest.raises(ScoreError, match="files_skipped_limit"):
        parse_findings({"findings": []})


def test_report_carries_the_limit_skip_count(tmp_path: Path) -> None:
    lf = load_label_file(make_corpus(tmp_path))
    for totals_only in (False, True):
        rep = score(lf, [], findings_sha256="x", files_skipped_limit=4, totals_only=totals_only)
        assert rep["files_skipped_limit"] == 4
