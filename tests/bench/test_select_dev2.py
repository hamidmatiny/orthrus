"""ADR-0013: dev-2 selection, and its disjointness from every holdout set."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from orthrus.safety.limits import BOOTSTRAP, load_yaml
from tests.conftest import REPO


def _load(name: str) -> ModuleType:
    scripts = str(REPO / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sd = _load("select_dev2")

META: dict[str, Any] = {
    "repo": "acme/support-bot",
    "owner": "acme",
    "licence": "MIT",
    "stars": 10,
    "fork": False,
    "archived": False,
    "hits": ["python"],
}


def _manifest(path: Path) -> dict[str, Any]:
    doc: dict[str, Any] = load_yaml(path.read_bytes(), BOOTSTRAP)
    return doc


def test_excluded_covers_drawn_reserves_and_swapped_out_repos() -> None:
    manifests = [
        {"repos": [{"repo": "Alpha/one"}], "reserves": {"python": ["beta/two"]}},
        {"repos": [{"repo": "gamma/three"}], "swaps": [{"removed": "Delta/four"}]},
    ]
    repos, owners = sd.excluded(manifests)
    assert repos == {"Alpha/one", "beta/two", "gamma/three", "Delta/four"}
    assert owners == {"alpha", "beta", "gamma", "delta"}


def test_dev2_reason_order_and_owner_case() -> None:
    repos, owners = frozenset({"other/x"}), frozenset({"acme"})
    assert sd.dev2_reason({**META, "fork": True}, repos, owners) == "fork"
    assert sd.dev2_reason({**META, "repo": "other/x", "owner": "other"}, repos, owners) == (
        "in a holdout set"
    )
    assert sd.dev2_reason({**META, "owner": "ACME"}, repos, owners) == (
        "owner has a repo in a holdout set"
    )
    assert sd.dev2_reason({**META, "repo": "free/y", "owner": "free"}, repos, owners) is None


def test_pools_for_counts_rejections_and_keeps_every_stratum_hit() -> None:
    cands = {
        "free/y": {**META, "repo": "free/y", "owner": "free", "hits": ["python", "go"]},
        "acme/z": {**META, "repo": "acme/z", "owner": "acme"},
    }
    pools, rejects = sd.pools_for(cands, frozenset(), frozenset({"acme"}))
    assert pools["python"] == ["free/y"] and pools["go"] == ["free/y"]
    assert rejects == {"owner has a repo in a holdout set": 1}


def test_quotas_and_walk_order_are_adr_0013_o4() -> None:
    assert sd.STRATA == ("python", "jvm_dotnet", "go", "ts_js", "config_only")
    assert sd.QUOTAS == {"python": 5, "jvm_dotnet": 5, "go": 4, "ts_js": 4, "config_only": 2}
    assert sd.PUSHED == "2025-12-11"


def test_a_changed_pool_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sd, "POOL_SHA256", "0" * 64)
    with pytest.raises(sd.sel.SelectionError, match="changed since ADR-0013"):
        sd.run(offline=True)


def test_committed_manifest_reproduces_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("seed.txt", "checks.json", "manifest.yaml"):
        shutil.copy(sd.DEV2 / name, tmp_path / name)
    monkeypatch.setattr(sd, "DEV2", tmp_path)
    text = sd.run(offline=True)
    assert text == (REPO / "bench" / "dev2" / "manifest.yaml").read_text(encoding="utf-8")


def test_dev2_is_disjoint_from_every_holdout_set() -> None:
    held = [_manifest(REPO / "bench" / s / "manifest.yaml") for s in sd.HOLDOUT_SETS]
    repos, owners = sd.excluded(held)
    dev2 = _manifest(REPO / "bench" / "dev2" / "manifest.yaml")
    drawn = [str(e["repo"]) for e in dev2["repos"]]
    assert len(drawn) == sum(sd.QUOTAS.values())
    assert not set(drawn) & repos
    assert not {r.split("/")[0].lower() for r in drawn} & owners
    assert dev2["excluded_repos"] == len(repos)
    assert dev2["excluded_owners"] == len(owners)
