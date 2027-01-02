"""ADR-0003 A2 / ADR-0037: fresh-set capture, order, walk and stop rule (offline)."""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import sys
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.bench.tarballs import gz_tarball, tree_sha256
from tests.conftest import REPO


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fresh = _load("select_fresh")

T0 = datetime(2026, 1, 1, tzinfo=UTC)
T1 = datetime(2026, 1, 1, 0, 0, 8, tzinfo=UTC)


def _a2_key(name: str) -> str:
    return hashlib.sha256(f"orthrus-adr-0041-fresh-draw-2\n{name.lower()}".encode()).hexdigest()


def test_order_is_the_a2_salted_hash() -> None:
    expected = hashlib.sha256(b"orthrus-adr-0041-fresh-draw-2\nacme/bot").hexdigest()
    assert fresh.order_key("Acme/Bot") == expected
    names = ["b/x", "A/y", "c/z", "d/w", "e/v", "f/u"]
    assert fresh.ordered(names) == sorted(names, key=_a2_key)


def test_order_refuses_names_that_differ_only_in_case() -> None:
    with pytest.raises(fresh.FreshError, match="case"):
        fresh.ordered(["acme/bot", "Acme/Bot"])


def test_a2_constants() -> None:
    assert fresh.TOPICS == (
        "ai-agent",
        "ai-agents",
        "agentic-ai",
        "llm-agent",
        "llm-agents",
        "autonomous-agents",
        "multi-agent-systems",
    )
    assert (fresh.MIN_POSITIVES, fresh.MIN_POSITIVE_REPOS, fresh.CAP) == (60, 20, 80)
    assert fresh.SALT == "orthrus-adr-0041-fresh-draw-2"  # ADR-0041 O1(a), draw #2


class FakeSearch:
    """Repositories with given creation times; two names per page."""

    def __init__(self, created: dict[str, datetime]) -> None:
        self.created = created
        self.queries: list[tuple[str, int]] = []

    def __call__(self, query: str, page: int) -> tuple[int, list[str]]:
        self.queries.append((query, page))
        lo, hi = query.split("created:")[1].split("..")
        a = datetime.strptime(lo, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        b = datetime.strptime(hi, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        hits = sorted(n for n, t in self.created.items() if a <= t <= b)
        return len(hits), hits[(page - 1) * 2 : page * 2]


@pytest.fixture
def small_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fresh, "SEARCH_CAP", 3)
    monkeypatch.setattr(fresh, "PAGES", 2)


def test_split_until_no_part_reaches_the_cap(small_cap: None) -> None:
    created = {f"o/r{i}": T0 + timedelta(seconds=i) for i in range(9)}
    search = FakeSearch(created)
    names, log = fresh.collect_topic("ai-agents", "stars:>=10", T0, T1, search)
    assert names == set(created)
    assert all(r["total_count"] < 3 for r in log)
    assert all(r["collected"] == r["total_count"] for r in log)
    assert all(q.startswith("topic:ai-agents stars:>=10 created:") for q, _ in search.queries)


def test_a_one_second_range_at_the_cap_is_an_error(small_cap: None) -> None:
    created = {f"o/r{i}": T0 for i in range(3)}
    with pytest.raises(fresh.FreshError, match="one second"):
        fresh.collect_topic("ai-agents", "", T0, T1, FakeSearch(created))


def test_short_pages_are_logged_not_hidden(small_cap: None) -> None:
    class Short(FakeSearch):
        def __call__(self, query: str, page: int) -> tuple[int, list[str]]:
            total, hits = super().__call__(query, page)
            return total, hits[:1] if page == 1 else []

    created = {"o/a": T0, "o/b": T0 + timedelta(seconds=1), "o/late": T1}
    doc = fresh.capture("", T1, Short(created), topics=("ai-agent",))
    assert doc["short_queries"] >= 1
    assert any(r["collected"] < r["total_count"] for r in doc["queries"])


def test_capture_unions_topics(small_cap: None) -> None:
    created = {"o/a": T0, "o/b": T1}
    doc = fresh.capture("stars:>=10", T1, FakeSearch(created), topics=("ai-agent", "llm-agent"))
    assert doc["candidates"] == {
        "o/a": ["ai-agent", "llm-agent"],
        "o/b": ["ai-agent", "llm-agent"],
    }
    assert doc["qualifiers"] == "stars:>=10"
    assert doc["captured"] == "2026-01-01T00:00:08Z"


def test_exclusions() -> None:
    others = {"acme/bot"}
    assert fresh.exclusion_reason("hamidmatiny/x", others) == "owned by the operator"
    assert fresh.exclusion_reason("Acme/Bot", others) == "already in an ORTHRUS set"
    assert fresh.exclusion_reason("acme/other", others) is None


def test_other_sets_are_read_from_every_manifest() -> None:
    repos = fresh.other_set_repos(REPO / "bench")
    assert "hamidmatiny/bourse" in repos  # author_holdout
    assert "hamidmatiny/meridian" in repos  # author_dev
    assert "kongxiaoan/kdev" in repos  # dev3 (ADR-0039): fresh draw #1
    assert len(repos) >= 70


def test_walk_never_passes_over_an_eligible_candidate() -> None:
    order = ["a/1", "a/2", "a/3", "a/4", "a/5"]
    bad = {"a/2": "stars"}
    seen: list[str] = []

    def check(r: str) -> str | None:
        seen.append(r)
        return bad.get(r)

    w = fresh.walk(order, check, 3)
    assert w.taken == ["a/1", "a/3", "a/4"]
    assert w.skipped == {"a/2": "stars"}
    assert w.walked == 4
    assert seen == order[:4]


META: dict[str, Any] = {
    "repo": "acme/support-bot",
    "licence": "MIT",
    "stars": 10,
    "fork": False,
    "archived": False,
    "description": "",
}
CHECKS: dict[str, Any] = {
    "last_commit_date": "2025-12-19T00:00:00Z",
    "tree_truncated": False,
    "files": 2000,
    "docs_share": 0.5,
    "vendored": False,
    "tutorial": False,
}
PIN: dict[str, Any] = {"tarball_too_big": False, "licence_at_commit": "MIT"}
OK: dict[str, Any] = {"tree_sha256": "0" * 64}  # ADR-0052 verdict: extracted


def test_eligibility_reuses_adr_0012_rules() -> None:
    floor = fresh.pushed_floor("2026-12-19T10:00:00Z")
    assert floor == "2025-12-19"
    assert fresh.eligibility(META, CHECKS, PIN, floor, OK) is None
    assert fresh.eligibility(None, None, None, floor, OK) == "repository no longer exists"
    assert fresh.eligibility({**META, "stars": 9}, None, None, floor, OK) == "stars"
    assert fresh.eligibility(META, {**CHECKS, "files": 2001}, PIN, floor, OK) == "too many files"
    old = {**CHECKS, "last_commit_date": "2025-12-18T23:59:59Z"}
    assert fresh.eligibility(META, old, PIN, floor, OK) == "inactive"
    gpl = {**PIN, "licence_at_commit": "GPL-3.0"}
    assert fresh.eligibility(META, CHECKS, gpl, floor, OK) == "licence at commit"
    big = {**PIN, "tarball_too_big": True}
    assert fresh.eligibility(META, CHECKS, big, floor, OK) == "tarball over max_total_bytes"


def test_stop_rule() -> None:
    met = fresh.stop_rule([3] * 20)
    assert (met.stop_after, met.positives, met.positive_repos) == (20, 60, 20)
    few_repos = fresh.stop_rule([10] * 6 + [0] * 10)
    assert few_repos.stop_after is None and not few_repos.cap_reached
    late = fresh.stop_rule([0] * 5 + [3] * 19 + [4])
    assert late.stop_after == 25 and late.positive_repos == 20
    cap = fresh.stop_rule([5] * 19 + [0] * 70)
    assert cap.stop_after is None and cap.cap_reached and cap.labelled == 80
    assert fresh.stop_rule([0] * 60 + [3] * 20).stop_after == 80


def test_stratum_is_informational() -> None:
    assert fresh.stratum_of("Python") == "python"
    assert fresh.stratum_of("C#") == "jvm_dotnet"
    assert fresh.stratum_of("Rust") == "other"
    assert fresh.stratum_of(None) == "other"


def test_collect_refuses_a_second_capture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fresh, "FRESH", tmp_path)
    (tmp_path / "candidates.json").write_text("{}", encoding="utf-8")
    assert fresh.main(["collect"]) == 2


# ------------------------------------------------------------------ ADR-0052
def _limits() -> Any:
    from orthrus.policy.loader import load_policy

    return load_policy(REPO / "policy").limits()


def _pin(blob: bytes) -> dict[str, Any]:
    return {
        "tarball_url": "https://codeload.github.com/acme/bot/tar.gz/" + "c" * 40,
        "tarball_sha256": hashlib.sha256(blob).hexdigest(),
        "tarball_bytes": len(blob),
        "tarball_too_big": False,
        "licence_at_commit": "MIT",
    }


def _serve(blob: bytes, calls: list[str]) -> Any:
    def download(url: str, dest: Path, max_bytes: int) -> None:
        calls.append(url)
        dest.write_bytes(blob[:max_bytes])

    return download


def _escaping_tarball() -> bytes:
    """A tarball whose link points outside the tree, like draw #2's position 40."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        data = b"x = 1\n"
        info = tarfile.TarInfo("bot-c/app.py")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("bot-c/node_modules")
        link.type = tarfile.SYMTYPE
        link.linkname = "/Users/someone/node_modules"
        tf.addfile(link)
    return gzip.compress(buf.getvalue(), mtime=0)


def test_an_unextractable_tarball_is_ineligible() -> None:
    floor = fresh.pushed_floor("2026-12-19T10:00:00Z")
    refused = {"refused": "PathEscape"}
    assert fresh.eligibility(META, CHECKS, PIN, floor, refused) == fresh.REFUSED
    assert fresh.REFUSED == "tarball refused by the guarded extraction"
    with pytest.raises(fresh.FreshError, match="no extraction verdict"):
        fresh.eligibility(META, CHECKS, PIN, floor, None)


def test_a_clean_tarball_is_cached_and_gives_its_tree_hash(tmp_path: Path) -> None:
    members = {"bot-c/app.py": b"x = 1\n", "bot-c/pkg/u.py": b"y = 2\n"}
    blob = gz_tarball(members)
    calls: list[str] = []
    verdict = fresh.extraction_verdict(_pin(blob), tmp_path, _limits(), _serve(blob, calls))
    assert verdict == {"tree_sha256": tree_sha256(members)}
    assert (tmp_path / f"{hashlib.sha256(blob).hexdigest()}.tar.gz").read_bytes() == blob
    again = fresh.extraction_verdict(_pin(blob), tmp_path, _limits(), _serve(blob, calls))
    assert again == verdict and len(calls) == 1  # a cached match is not downloaded again


def test_an_escaping_link_is_a_refusal_not_an_error(tmp_path: Path) -> None:
    blob = _escaping_tarball()
    verdict = fresh.extraction_verdict(_pin(blob), tmp_path, _limits(), _serve(blob, []))
    assert verdict == {"refused": "PathEscape"}


def test_a_download_that_does_not_match_its_pin_is_an_error(tmp_path: Path) -> None:
    blob = gz_tarball({"bot-c/app.py": b"x = 1\n"})
    pin = {**_pin(blob), "tarball_sha256": "0" * 64}
    with pytest.raises(fresh.FreshError, match="does not match its pin"):
        fresh.extraction_verdict(pin, tmp_path, _limits(), _serve(blob, []))
    assert list(tmp_path.iterdir()) == []


def _walk_bench(tmp_path: Path, verdicts: dict[str, dict[str, str] | None]) -> Path:
    bench = tmp_path / "bench"
    (bench / "fresh").mkdir(parents=True)
    captured = "2026-12-19T10:00:00Z"
    cands = {"captured": captured, "candidates": {r: ["ai-agent"] for r in verdicts}}
    (bench / "fresh" / "candidates.json").write_text(json.dumps(cands), encoding="utf-8")
    cache: dict[str, Any] = {}
    for repo, verdict in verdicts.items():
        blob = repo.encode()
        entry: dict[str, Any] = {
            "meta": {**META, "repo": repo, "primary_language": "Python"},
            "checks": {**CHECKS, "head_commit": "c" * 40},
            "pin": _pin(blob),
        }
        if verdict is not None:
            entry["extract"] = verdict
        cache[repo] = entry
    (bench / "fresh" / "walk.json").write_text(json.dumps(cache), encoding="utf-8")
    return bench


def test_the_walk_skips_a_refused_tarball_and_pins_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fresh, "other_set_repos", lambda _b: set())
    names = fresh.ordered(["a/one", "b/two", "c/three"])
    verdicts: dict[str, dict[str, str] | None] = {n: OK for n in names}
    verdicts[names[0]] = {"refused": "PathEscape"}
    bench = _walk_bench(tmp_path, verdicts)
    text = fresh.run_walk(2, True, bench, tmp_path / "tarballs", None)
    pinned = text.split("\nrepos:\n", 1)[1]
    assert f'repo: "{names[1]}"' in pinned and f'repo: "{names[2]}"' in pinned
    assert names[0] not in pinned
    assert "walked: 3" in text and "taken: 2" in text
    assert pinned.count(f'    tree_sha256: "{"0" * 64}"\n') == 2  # from the cached verdicts
    assert f'{{repo: "{names[0]}", reason: "tarball refused by the guarded extraction"}}' in text


def test_the_offline_walk_needs_a_cached_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fresh, "other_set_repos", lambda _b: set())
    bench = _walk_bench(tmp_path, {"a/one": None})
    with pytest.raises(fresh.FreshError, match="no extraction verdict cached for a/one"):
        fresh.run_walk(1, True, bench, tmp_path / "tarballs", None)


def test_the_walk_never_changes_a_pinned_tree_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fresh, "other_set_repos", lambda _b: set())
    bench = _walk_bench(tmp_path, {"a/one": OK})
    text = fresh.run_walk(1, True, bench, tmp_path / "tarballs", None)
    assert fresh.run_walk(1, True, bench, tmp_path / "tarballs", None) == text  # repeatable
    manifest = bench / "fresh" / "manifest.yaml"
    manifest.write_text(text.replace("0" * 64, "1" * 64), encoding="utf-8")
    with pytest.raises(fresh.FreshError, match="pins another tree_sha256"):
        fresh.run_walk(1, True, bench, tmp_path / "tarballs", None)
