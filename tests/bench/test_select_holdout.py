"""ADR-0002 D6 / ADR-0012: holdout selection criteria, seeded draw, seed and manifest (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.conftest import REPO


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sel = _load("select_holdout")

META: dict[str, Any] = {
    "repo": "acme/support-bot",
    "licence": "MIT",
    "stars": 10,
    "fork": False,
    "archived": False,
}
CHECKS: dict[str, Any] = {
    "last_commit_date": "2025-12-10T00:00:00Z",
    "tree_truncated": False,
    "files": 2000,
    "docs_share": 0.5,
    "vendored": False,
    "tutorial": False,
}


def test_cheap_pass_accepts_a_repo_at_every_boundary() -> None:
    assert sel.cheap_reason(META) is None


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"licence": "GPL-3.0"}, "licence"),
        ({"licence": None}, "licence"),
        ({"stars": 9}, "stars"),
        ({"fork": True}, "fork"),
        ({"archived": True}, "archived"),
        ({"repo": "LangChain-AI/agent-demo"}, "framework vendor"),
        ({"repo": "acme/Awesome-agents"}, "awesome-list"),
        ({"repo": "hamidmatiny/bot"}, "operator or orthrus"),
        ({"repo": "acme/orthrus-fork"}, "operator or orthrus"),
    ],
)
def test_cheap_pass_rejections(change: dict[str, Any], reason: str) -> None:
    assert sel.cheap_reason({**META, **change}) == reason


def test_expensive_pass_accepts_every_boundary() -> None:
    assert sel.expensive_reason(CHECKS) is None


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"last_commit_date": "2025-12-09T23:59:59Z"}, "inactive"),
        ({"tree_truncated": True}, "tree truncated"),
        ({"files": 2001}, "too many files"),
        ({"docs_share": 0.5001}, "mostly docs"),
        ({"vendored": True}, "vendors a framework"),
        ({"tutorial": True}, "tutorial"),
    ],
)
def test_expensive_pass_rejections(change: dict[str, Any], reason: str) -> None:
    assert sel.expensive_reason({**CHECKS, **change}) == reason


def test_docs_share_counts_doc_suffixes_and_docs_dir() -> None:
    paths = ["README.md", "docs/index.html", "src/app.py", "guide.RST"]
    assert sel.docs_share(paths) == 0.75
    assert sel.docs_share([]) == 1.0


@pytest.mark.parametrize(
    ("path", "vendored"),
    [
        ("lib/python3.12/site-packages/langchain/agents.py", True),
        ("web/node_modules/ai/index.js", True),
        ("vendor/github.com/tmc/langchaingo/agents/agent.go", True),
        ("vendor/github.com/spf13/cobra/cobra.go", False),
        ("src/agents/node_modules_helper.py", False),
    ],
)
def test_vendored_framework_paths(path: str, vendored: bool) -> None:
    assert bool(sel.VENDORED.search(path)) is vendored


def test_tutorial_is_self_description_only() -> None:
    assert sel.is_tutorial("A LangChain tutorial", [], "")
    assert sel.is_tutorial("", ["course"], "")
    assert sel.is_tutorial("", [], "intro\n# Agents Workshop\nmore")
    assert not sel.is_tutorial("Support bot", ["agents"], "# Support bot\nSee the tutorial.")


def _pools() -> tuple[dict[str, list[str]], dict[str, str]]:
    pools = {s: [f"{s}-o{i}/r{i}" for i in range(12)] for s in sel.STRATA}
    pools["go"] += ["python-o0/r0"]  # also found by a Go query
    pools["config_only"] = ["c-same/r1", "c-same/r2", "c-other/r3"]
    owners = {r: r.split("/")[0] for rs in pools.values() for r in rs}
    return pools, owners


def test_draw_is_deterministic_and_independent_of_pool_order() -> None:
    pools, owners = _pools()
    a = sel.draw(pools, owners, 7, 8, 3, lambda _r: None)
    rev = {s: list(reversed(v)) for s, v in pools.items()}
    b = sel.draw(rev, owners, 7, 8, 3, lambda _r: None)
    assert a == b
    assert a.selected != sel.draw(pools, owners, 8, 8, 3, lambda _r: None).selected


def test_draw_quota_owner_diversity_reserves_and_shortfall() -> None:
    pools, owners = _pools()
    result = sel.draw(pools, owners, 7, 8, 3, lambda r: "inactive" if r.endswith("r5") else None)
    assert all(len(result.selected[s]) == 8 for s in ("python", "ts_js", "go", "jvm_dotnet"))
    assert all(len(result.reserves[s]) == 3 for s in ("python", "ts_js", "jvm_dotnet"))
    assert not any(r.endswith("r5") for rs in result.selected.values() for r in rs)
    # one repo per owner per stratum: c-same is drawn once, so config_only falls short
    assert sorted(o.split("/")[0] for o in result.selected["config_only"]) == ["c-other", "c-same"]
    assert result.rejected["config_only"] == {"owner already drawn in stratum": 1}


def test_a_repo_is_never_drawn_for_two_strata() -> None:
    pools, owners = _pools()
    pools["go"] = ["python-o0/r0", "python-o1/r1"]
    result = sel.draw(pools, owners, 7, 12, 0, lambda _r: None)
    assert result.selected["go"] == []
    assert result.rejected["go"] == {"drawn in an earlier stratum": 2}


def test_seed_must_be_a_full_sha_already_in_history(tmp_path: Path) -> None:
    seed = tmp_path / "seed.txt"
    seed.write_text("a" * 40 + "\n# comment\n", encoding="utf-8")
    assert sel.seed_from(seed, lambda _s: True) == ("a" * 40, int("a" * 40, 16))
    with pytest.raises(sel.SelectionError, match="not an ancestor"):
        sel.seed_from(seed, lambda _s: False)
    seed.write_text("12345\n", encoding="utf-8")
    with pytest.raises(sel.SelectionError, match="40-character"):
        sel.seed_from(seed, lambda _s: True)


def test_committed_seed_is_an_ancestor_of_head() -> None:
    sha, _ = sel.seed_from(REPO / "bench" / "oss_holdout" / "seed.txt", sel._is_ancestor)
    assert sha == "1823451f1c21061be37610c833d56031c9007ff2"


def test_manifest_rendering_is_stable_yaml() -> None:
    from ruamel.yaml import YAML

    header = {
        "set": "clean",
        "strata": {"go": {"drawn": 2, "shortfall": 0}},
        "reserves": {"go": ["a/b"]},
    }
    entries = [{"repo": "a/c", "stars": 12, "commit": "f" * 40}]
    text = sel.render_manifest(header, entries)
    assert YAML(typ="safe").load(text) == {**header, "repos": entries}
    assert text == sel.render_manifest(header, entries)


@pytest.mark.parametrize(
    ("repo", "description", "excluded"),
    [
        ("acme/aps-dotnet-blazor-samples", "", True),
        ("acme/dotnet-fba-examples", "", True),
        ("acme/MicrosoftAutoGenTutorial", "", True),
        ("acme/pydantic-ai-course", "", True),
        ("acme/devops-book", "", True),
        ("acme/notebooks", "", False),
        ("acme/examplesmith", "", False),
        ("acme/llama-book2", "Building Apps, published by Packt", True),
        ("acme/x", "Companion code for chapter 3", True),
        ("acme/x", "Code for the book Agents in Action", True),
        ("acme/x", "A sample collection for the API", True),
        ("acme/x", "Samples showing patterns for RAG", True),
        ("acme/x", "An example of distributed tracing", True),
        ("acme/x", "A sample .NET Blazor web application", True),
        ("acme/x", "Agent framework that comes with examples", False),
        ("acme/x", "Agent runtime with examples", False),
        ("acme/x", "Gemini SDK including examples", False),
        ("acme/x", "A visual, example-driven guide", False),
        ("acme/x", ":books: Plug-and-play class library", False),
        ("acme/x", "Cloud CLI, see examples", False),
        ("acme/x", "One two three four five six examples", False),
    ],
)
def test_teaching_repo_rule(repo: str, description: str, excluded: bool) -> None:
    """ADR-0012 O10: name words, explicit phrases, or a description that presents it as one."""
    meta = {**META, "repo": repo, "description": description}
    assert (sel.cheap_reason(meta) == "tutorial, sample or book") is excluded


def test_google_github_actions_is_a_vendor_org() -> None:
    assert sel.cheap_reason({**META, "repo": "google-github-actions/run-gemini-cli"}) == (
        "framework vendor"
    )


# ---------------------------------------------------------------- O11 clean-corpus swaps
def _cand(sha: str) -> dict[str, Any]:
    return {
        "stars": 11,
        "checks": {"head_commit": sha, "files": 12},
        "pin": {
            "licence_at_commit": "MIT",
            "tarball_url": f"https://codeload.github.com/x/y/tar.gz/{sha}",
            "tarball_sha256": sha * 2,
            "tarball_bytes": 99,
        },
    }


def _manifest() -> dict[str, Any]:
    return {
        "set": "clean",
        "strata": {"go": {"eligible": 9, "walked": 5, "drawn": 2, "shortfall": 0}},
        "reserves": {"go": ["r/one", "r/two"]},
        "repos": [
            {"repo": "a/drawn", "stratum": "go", "commit": "a" * 40},
            {"repo": "b/drawn", "stratum": "go", "commit": "b" * 40},
        ],
    }


CANDS = {"r/one": _cand("1" * 32), "r/two": _cand("2" * 32)}


def test_swap_takes_the_first_reserve_in_place_and_records_why() -> None:
    doc = sel.apply_swap(_manifest(), CANDS, "b/drawn", "x.toml: D1.K2")
    assert [e["repo"] for e in doc["repos"]] == ["a/drawn", "r/one"]
    assert doc["repos"][1]["commit"] == "1" * 32
    assert doc["repos"][1]["tarball_sha256"] == "1" * 64
    assert doc["swaps"] == [
        {"stratum": "go", "removed": "b/drawn", "added": "r/one", "reason": "x.toml: D1.K2"}
    ]
    assert doc["strata"]["go"]["shortfall"] == 0


def test_second_swap_uses_the_next_reserve_never_a_removed_one() -> None:
    once = sel.apply_swap(_manifest(), CANDS, "b/drawn", "first")
    twice = sel.apply_swap(once, CANDS, "r/one", "second")
    assert [e["repo"] for e in twice["repos"]] == ["a/drawn", "r/two"]
    assert [s["added"] for s in twice["swaps"]] == ["r/one", "r/two"]


def test_exhausted_reserves_drop_the_repo_and_record_the_shortfall() -> None:
    doc = _manifest()
    for repo in ("b/drawn", "r/one", "r/two"):
        doc = sel.apply_swap(doc, CANDS, repo, "contaminated")
    assert [e["repo"] for e in doc["repos"]] == ["a/drawn"]
    assert doc["strata"]["go"] == {"eligible": 9, "walked": 5, "drawn": 1, "shortfall": 1}
    assert doc["swaps"][-1]["added"] == "none: reserves exhausted"


@pytest.mark.parametrize(("repo", "reason"), [("z/not-drawn", "why"), ("a/drawn", "  ")])
def test_swap_refuses_unknown_repo_or_missing_reason(repo: str, reason: str) -> None:
    with pytest.raises(sel.SelectionError):
        sel.apply_swap(_manifest(), CANDS, repo, reason)


def test_swaps_render_and_the_committed_manifest_round_trips() -> None:
    from orthrus.safety.limits import BOOTSTRAP, load_yaml

    text = (REPO / "bench" / "clean" / "manifest.yaml").read_bytes()
    doc = load_yaml(text, BOOTSTRAP)
    header = {k: v for k, v in doc.items() if k != "repos"}
    assert sel.render_manifest(header, doc["repos"]).encode() == text
    swapped = sel.apply_swap(_manifest(), CANDS, "b/drawn", "x.toml: D1.K2")
    rendered = sel.render_manifest({k: v for k, v in swapped.items() if k != "repos"}, [])
    assert load_yaml(rendered.encode(), BOOTSTRAP)["swaps"] == swapped["swaps"]


def test_draw_takes_a_quota_per_stratum_and_walks_in_the_given_order() -> None:
    pools, owners = _pools()
    order = ("go", "python")
    result = sel.draw(pools, owners, 7, {"go": 13, "python": 2}, 0, lambda _r: None, order)
    assert list(result.selected) == ["go", "python"]
    # go walks first, so the repo found by both queries lands in go and python skips it
    assert "python-o0/r0" in result.selected["go"]
    assert len(result.selected["go"]) == 13 and len(result.selected["python"]) == 2
    assert "python-o0/r0" not in result.selected["python"]
    assert set(result.eligible) == {"go", "python"}


def test_expensive_pass_takes_the_activity_cutoff() -> None:
    checks = {**CHECKS, "last_commit_date": "2025-12-10T00:00:00Z"}
    assert sel.expensive_reason(checks, "2025-12-10") is None
    assert sel.expensive_reason(checks, "2025-12-11") == "inactive"
