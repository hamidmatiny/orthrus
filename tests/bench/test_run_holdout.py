"""P4-A5: make bench-holdout (ADR-0012 O9), on throwaway corpora built here, never the holdout."""

from __future__ import annotations

import functools
import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from bench.corpora import MARKER, fetch, load_manifest
from bench.history import corpora_in_result
from bench.scorer import run_holdout
from bench.scorer.run_holdout import HoldoutError, build, main
from bench.scorer.score import ScoreError, pooled_attributes, pooled_by, pooled_strata
from orthrus.errors import ParseError
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.safety.limits import Limits
from tests.bench.tarballs import gz_tarball, tree_sha256
from tests.conftest import REPO


@functools.cache
def _limits() -> Limits:
    # Loaded lazily: a policy that fails to load must fail tests, not abort collection.
    return load_policy(REPO / "policy").limits()


AGENT = b"from agents import Agent\n\nsupport = Agent(name='s', tools=[lookup], model='gpt-4o')\n"
PLAIN = b"def add(a, b):\n    return a + b\n"
REPOS = {  # repo -> (stratum, file content, polarity of the label on line 3, or None)
    "acme/bot": ("python", AGENT, "positive"),
    "acme/lib": ("go", AGENT, "uncertain"),
    "acme/util": ("go", PLAIN, None),
}
ENV = {"ORTHRUS_HOLDOUT_UNSEAL": "phase-4"}


def _label(lid: str, polarity: str, line: int, anchor: str) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": lid,
        "file": "app.py",
        "line_start": line,
        "line_end": line,
        "anchor_line": line,
        "anchor": anchor,
        "polarity": polarity,
        "kind": "framework_agent",
        "rule": {"positive": "D1.K1", "negative": "D2", "uncertain": "D3"}[polarity],
    }
    if polarity == "positive":
        item["attributes"] = {"framework": "openai-agents", "tools": ["lookup"]}
    else:
        item["note"] = "test"
    return item


def _tarball(top: str, content: bytes) -> bytes:
    return gz_tarball({f"{top}/app.py": content})


def _git(repo: Path, *args: str) -> str:
    # An explicit identity: CI runners have no git user configured.
    ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
    return subprocess.run(
        ["git", "-C", str(repo), *ident, *args], check=True, capture_output=True, text=True
    ).stdout


def _remote_set(bench: Path, set_name: str, repos: dict[str, Any], cache: Path) -> None:
    lines, blobs = ["repos:"], {}
    commit = "c" * 40
    for repo, (stratum, content, _pol) in sorted(repos.items()):
        blob = _tarball(repo.split("/")[1] + "-top", content)
        blobs[repo] = blob
        lines += [
            f'  - repo: "{repo}"',
            f'    stratum: "{stratum}"',
            f'    commit: "{commit}"',
            f'    tarball_url: "https://codeload.github.com/{repo}/tar.gz/{commit}"',
            f'    tarball_sha256: "{hashlib.sha256(blob).hexdigest()}"',
            f"    tarball_bytes: {len(blob)}",
            f'    tree_sha256: "{tree_sha256({"t/app.py": content})}"',
        ]
    (bench / set_name).mkdir(parents=True)
    (bench / set_name / "manifest.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for entry in load_manifest(set_name, bench):
        blob = blobs[entry.repo]
        fetch(entry, cache, _limits(), lambda _u, dest, _m, b=blob: dest.write_bytes(b))
        pol = repos[entry.repo][2]
        labels = [_label("L0001", pol, 3, "Agent(")] if pol else []
        doc: dict[str, Any] = {"corpus": set_name, "repo": entry.repo, "labels": labels}
        if set_name == "clean":
            doc["clean"] = True
            doc["labels"] = [_label("L0001", "negative", 1, "from agents")]
        d = bench / set_name / entry.dirname
        d.mkdir()
        (d / "labels.yaml").write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A committed throwaway repository: bench/ with two OSS repos, one clean, one synthetic."""
    root = tmp_path / "repo"
    bench = root / "bench"
    cache = tmp_path / "cache"
    monkeypatch.setenv("ORTHRUS_CACHE", str(cache))
    _remote_set(bench, "oss_holdout", REPOS, cache)
    _remote_set(bench, "clean", {"acme/quiet": ("ts_js", AGENT, None)}, cache)
    syn = bench / "synthetic_holdout"
    (syn / "corpus").mkdir(parents=True)
    (syn / "corpus" / "app.py").write_bytes(AGENT)
    (syn / "labels.yaml").write_text(
        json.dumps(
            {
                "corpus": "synthetic_holdout",
                "labels": [_label("L0001", "positive", 3, "Agent(")],
            }
        ),
        encoding="utf-8",
    )
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _build(root: Path, environ: dict[str, str] = ENV, **kw: Any) -> dict[str, Any]:
    line, _ledger = build(
        environ, bench=root / "bench", repo=root, policy_dir=REPO / "policy", **kw
    )
    return line


def test_ledger_line_has_every_total(repo: Path) -> None:
    line = _build(repo)
    assert line["phase"] == "phase-4"
    assert line["commit"] == _git(repo, "rev-parse", "HEAD").strip()
    assert line["continue_on_limit"] is True
    assert line["detector"] == "static-v2"
    oss, clean, syn = line["sets"]
    assert [s["corpus"] for s in line["sets"]] == ["oss_holdout", "clean", "synthetic_holdout"]
    m = oss["micro"]
    assert (oss["corpora"], m["tp"], m["fp"], m["fn"], m["labels_positive"]) == (3, 1, 0, 0, 1)
    assert (m["labels_uncertain"], m["uncertain_matched"]) == (1, 1)
    assert oss["per_repo_average"] == {
        "precision": "1.0000",
        "recall": "1.0000",
        "f1": "1.0000",
        "repos_in_precision": 1,
        "repos_in_recall": 1,
    }
    assert (clean["corpora"], clean["findings"], clean["labels_negative"]) == (1, 1, 1)
    s = syn["micro"]
    assert (syn["corpora"], s["tp"], s["fp"], s["fn"]) == (1, 1, 0, 0)
    assert line["files_skipped_limit"] == 0
    assert "per_repo_average" not in syn
    assert oss["attributes"]["tools"]["matched"] == 1


def test_small_strata_are_merged_after_pooling(repo: Path) -> None:
    oss = _build(repo)["sets"][0]
    # One positive label in total: every stratification is a single merged bucket.
    for key in ("by_stratum", "by_language", "by_framework", "by_kind"):
        assert list(oss[key]) == ["other"], key
    assert oss["by_stratum"]["other"]["merged_strata"] == 2


def test_no_file_label_or_repo_name_reaches_the_line(repo: Path) -> None:
    text = json.dumps(_build(repo))
    for leak in ("app.py", "L0001", "acme", "f0001", "details", "false_negatives"):
        assert leak not in text, leak


def test_a_named_scoring_within_a_phase_is_a_phase_id() -> None:
    """ADR-0040: the recall round's single scoring is unsealed as phase-13-recall."""
    environ = {"ORTHRUS_HOLDOUT_UNSEAL": "phase-13-recall"}
    assert run_holdout.phase_id(environ) == "phase-13-recall"


@pytest.mark.parametrize("bad", ["phase-13-", "phase-13-Recall", "phase-13-recall-2", "phase-x"])
def test_a_malformed_phase_id_is_refused(bad: str) -> None:
    with pytest.raises(HoldoutError, match="ORTHRUS_HOLDOUT_UNSEAL=phase-<n>"):
        run_holdout.phase_id({"ORTHRUS_HOLDOUT_UNSEAL": bad})


@pytest.mark.parametrize("environ", [{}, {"ORTHRUS_HOLDOUT_UNSEAL": "4"}])
def test_refuses_without_a_phase_id(repo: Path, environ: dict[str, str]) -> None:
    with pytest.raises(HoldoutError, match="ORTHRUS_HOLDOUT_UNSEAL=phase-<n>"):
        _build(repo, environ)


def test_refuses_a_dirty_tree(repo: Path) -> None:
    (repo / "stray.txt").write_text("x", encoding="utf-8")
    with pytest.raises(HoldoutError, match="uncommitted changes"):
        _build(repo)


def test_refuses_a_manifest_repo_without_labels(repo: Path) -> None:
    (repo / "bench/oss_holdout/acme__util/labels.yaml").unlink()
    _git(repo, "commit", "-qam", "drop")
    with pytest.raises(HoldoutError, match="acme/util has no labels file"):
        _build(repo)


def test_refuses_an_unfetched_tree(repo: Path, tmp_path: Path) -> None:
    for marker in (tmp_path / "cache").rglob(MARKER):
        marker.unlink()
    with pytest.raises(HoldoutError, match="is not fetched"):
        _build(repo)


def test_scan_failure_names_no_file(repo: Path) -> None:
    def boom(root: Path, policy: PolicySet) -> dict[str, Any]:
        raise ParseError(f"{root}/app.py: bad")

    with pytest.raises(HoldoutError) as info:
        _build(repo, scanner=boom)
    assert str(info.value) == "oss_holdout: scoring failed (ParseError)"


def test_main_appends_once_and_refuses_the_same_phase(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = repo / "bench/results/holdout_ledger.jsonl"
    assert _main(repo, ["--extra"]) == 2
    assert not ledger.exists()
    assert _main(repo) == 0
    first = ledger.read_bytes()
    assert capsys.readouterr().out.encode() == first
    assert first.count(b"\n") == 1
    assert json.loads(first)["outcome"] == "scored"
    assert corpora_in_result(ledger) == ["clean", "oss_holdout", "synthetic_holdout"]
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "ledger")
    assert _main(repo) == 2
    assert "phase-4 is already in the ledger" in capsys.readouterr().err
    assert _ledger_lines(ledger)[1:] == [
        {
            "phase": "phase-4",
            "commit": _git(repo, "rev-parse", "HEAD").strip(),
            "outcome": "failed",
            "error": "already_scored",
        }
    ]


# ---------------------------------------------------------------- ADR-0022 failed attempts
def _main(
    repo: Path, argv: list[str] | None = None, environ: dict[str, str] = ENV, **kw: Any
) -> int:
    return main(
        argv or [], environ, bench=repo / "bench", repo=repo, policy_dir=REPO / "policy", **kw
    )


def _ledger_lines(ledger: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines()]


def test_a_scoring_failure_appends_a_failed_line_without_totals(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(root: Path, policy: PolicySet) -> dict[str, Any]:
        raise ParseError(f"{root}/app.py: bad")

    ledger = repo / "bench/results/holdout_ledger.jsonl"
    head = _git(repo, "rev-parse", "HEAD").strip()
    assert _main(repo, scanner=boom) == 2
    assert _ledger_lines(ledger) == [
        {
            "phase": "phase-4",
            "commit": head,
            "outcome": "failed",
            "error": "scoring_failed",
            "exception": "ParseError",
        }
    ]
    err = capsys.readouterr().err
    assert "commit it before retrying" in err and "app.py" not in err


def test_an_unexpected_error_is_recorded_by_type_only(repo: Path) -> None:
    def boom(root: Path, policy: PolicySet) -> dict[str, Any]:
        raise RuntimeError(f"{root}/secret-path")

    ledger = repo / "bench/results/holdout_ledger.jsonl"
    assert _main(repo, scanner=boom) == 2
    (line,) = _ledger_lines(ledger)
    assert (line["error"], line["exception"]) == ("unexpected", "RuntimeError")
    assert "secret-path" not in ledger.read_text(encoding="utf-8")


def test_a_failed_line_is_not_a_scoring_and_blocks_retry_until_committed(repo: Path) -> None:
    def boom(root: Path, policy: PolicySet) -> dict[str, Any]:
        raise OSError("x")

    ledger = repo / "bench/results/holdout_ledger.jsonl"
    assert _main(repo, scanner=boom) == 2
    assert run_holdout.ledger_phases(ledger) == set()
    assert _main(repo) == 2  # the failed line leaves the tree dirty
    assert [x["error"] for x in _ledger_lines(ledger)] == ["scoring_failed", "dirty_tree"]
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "failed attempts")
    assert _main(repo) == 0
    assert [x["outcome"] for x in _ledger_lines(ledger)] == ["failed", "failed", "scored"]
    assert run_holdout.ledger_phases(ledger) == {"phase-4"}


@pytest.mark.parametrize("environ", [{}, {"ORTHRUS_HOLDOUT_UNSEAL": "4"}])
def test_no_line_without_a_phase_id(repo: Path, environ: dict[str, str]) -> None:
    assert _main(repo, environ=environ) == 2
    assert not (repo / "bench/results/holdout_ledger.jsonl").exists()


def test_refusals_carry_their_error_code(repo: Path) -> None:
    (repo / "bench/oss_holdout/acme__util/labels.yaml").unlink()
    _git(repo, "commit", "-qam", "drop")
    with pytest.raises(HoldoutError) as info:
        _build(repo)
    assert info.value.code == "missing_labels"


def test_head_or_unknown_when_git_fails(tmp_path: Path) -> None:
    assert run_holdout.head_or_unknown(tmp_path / "not-a-repo") == "unknown"


def _rep(by_language: dict[str, Any], tools: int = 0) -> dict[str, Any]:
    zero = {"tp": 0, "fp": 0, "fn": 0, "uncertain_matched": 0}
    attrs = {"assessed": tools, "matched": tools, "unassessed": 0}
    return {
        "totals": {**zero, "labels_positive": 6, "labels_negative": 0, "labels_uncertain": 0},
        "by_language": {
            k: {**zero, "tp": v, "labels_positive": v, "labels_negative": 0, "labels_uncertain": 0}
            for k, v in by_language.items()
        },
        "attributes": {
            n: attrs
            for n in (
                "framework",
                "model_provider",
                "tools",
                "permission_classes",
                "credential_refs",
                "enabled",
            )
        },
    }


def test_pooled_strata_merge_only_after_summing() -> None:
    reports = [_rep({"python": 6}), _rep({"python": 6, "go": 3})]
    pooled = pooled_strata(reports, "by_language")
    assert pooled["python"]["labels_positive"] == 12  # 6 + 6: kept, though each is under 10
    assert pooled["other"]["labels_positive"] == 3
    assert pooled["other"]["merged_strata"] == 1
    by = pooled_by(reports, {0: "a", 1: "a"})
    assert list(by) == ["a"]
    assert by["a"]["labels_positive"] == 12


def test_pooled_strata_refuse_premerged_reports() -> None:
    rep = _rep({})
    rep["by_language"] = {"other": {**rep["totals"], "merged_strata": 2}}
    with pytest.raises(ScoreError, match="already merged"):
        pooled_strata([rep], "by_language")


def test_pooled_attributes_sum_and_recompute_rate() -> None:
    out = pooled_attributes([_rep({}, tools=1), _rep({}, tools=2)])
    assert out["tools"] == {"assessed": 3, "matched": 3, "unassessed": 0, "rate": "1.0000"}
    assert out["enabled"]["rate"] == "1.0000"


def _set_report(stratum: str, language: str, framework: str, kind: str, pos: int) -> Any:
    zero = {"tp": pos, "fp": 0, "fn": 0, "uncertain_matched": 0}
    counters = {**zero, "labels_positive": pos, "labels_negative": 0, "labels_uncertain": 0}
    rep = _rep({language: pos})
    rep["totals"] = counters
    rep["by_framework"] = {framework: counters}
    rep["by_kind"] = {kind: counters}
    rep["files_skipped_limit"] = 0
    return SimpleNamespace(stratum=stratum), rep


def test_every_breakdown_merges_small_buckets_in_every_set(repo: Path) -> None:
    """ADR-0012 O9: the under-10 merge applies to all four breakdowns, OSS and synthetic alike."""
    big = _set_report("python", "python", "openai-agents", "framework_agent", 12)
    small = _set_report("go", "go", "langchain", "mcp_server_config", 3)
    corpora = cast(Any, [big[0], small[0]])
    for corpus in ("oss_holdout", "synthetic_holdout"):
        out = run_holdout.set_totals(corpus, corpora, [big[1], small[1]])
        for key, kept in (
            ("by_stratum", "python"),
            ("by_language", "python"),
            ("by_framework", "openai-agents"),
            ("by_kind", "framework_agent"),
        ):
            assert list(out[key]) == [kept, "other"], (corpus, key)
            assert out[key][kept]["labels_positive"] == 12
            assert out[key]["other"]["labels_positive"] == 3
            assert out[key]["other"]["merged_strata"] == 1
    line = _build(repo)
    for entry in (line["sets"][0], line["sets"][2]):
        for key in ("by_stratum", "by_language", "by_framework", "by_kind"):
            assert all(
                name == "other" or bucket["labels_positive"] >= 10
                for name, bucket in entry[key].items()
            ), (entry["corpus"], key)
