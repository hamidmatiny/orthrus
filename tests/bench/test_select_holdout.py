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
