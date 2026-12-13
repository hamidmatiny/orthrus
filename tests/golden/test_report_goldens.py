"""P6-A5: golden files for every output format; S7 determinism for each (§0.7).

Each format is rendered from ``tests.report.fixtures``: compared byte for byte with its
committed golden file, rendered twice, rendered from a shuffled construction order and rendered
in a fresh process with a different hash seed.
"""

from __future__ import annotations

import hashlib
import random
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace

import pytest

from orthrus.model.agent import Inventory
from orthrus.report.diff import diff, diff_bytes, render_diff_markdown
from orthrus.report.outputs import render_outputs
from tests.conftest import REPO
from tests.report.fixtures import diff_pair, report_inventory

GOLDEN = REPO / "tests" / "golden" / "reports"
FORMATS = ("cdx", "sarif", "html", "md")


def report_files(inv: Inventory) -> dict[str, bytes]:
    return dict(render_outputs(inv.to_dict(), FORMATS))


def diff_files(old: Inventory, new: Inventory) -> dict[str, bytes]:
    d = diff(old.to_dict(), new.to_dict())
    return {"diff.json": diff_bytes(d) + b"\n", "diff.md": render_diff_markdown(d).encode()}


def all_files() -> dict[str, bytes]:
    return {**report_files(report_inventory()), **diff_files(*diff_pair())}


def _shuffle(inv: Inventory, rng: random.Random) -> Inventory:
    agents = []
    for a in inv.agents:
        parts = {
            k: tuple(rng.sample(list(getattr(a, k)), len(getattr(a, k))))
            for k in ("locations", "tools", "credentials", "hitl_gates")
        }
        agents.append(replace(a, **parts))
    rng.shuffle(agents)
    versions = list(inv.policy_versions.items())
    rng.shuffle(versions)
    return replace(inv, agents=tuple(agents), policy_versions=dict(versions))


# A fixed list, not derived from the code under test, so a break cannot change what is collected.
NAMES = sorted(
    ["inventory.cdx.json", "orthrus.sarif", "report.html", "report.md", "diff.json", "diff.md"]
)


@pytest.mark.parametrize("name", NAMES)
def test_matches_committed_golden(name: str) -> None:
    assert all_files()[name] == (GOLDEN / name).read_bytes()


def test_every_golden_file_is_checked() -> None:
    assert sorted(p.name for p in GOLDEN.iterdir()) == NAMES
    assert sorted(all_files()) == NAMES


def test_two_runs_are_identical() -> None:
    assert all_files() == all_files()


@pytest.mark.parametrize("seed", range(5))
def test_construction_order_does_not_change_any_format(seed: int) -> None:
    rng = random.Random(seed)
    old, new = diff_pair()
    shuffled: Callable[[Inventory], Inventory] = lambda inv: _shuffle(inv, rng)  # noqa: E731
    got = {**report_files(shuffled(report_inventory())), **diff_files(shuffled(old), shuffled(new))}
    assert got == all_files()


def test_fresh_process_gives_the_same_bytes() -> None:
    code = (
        "import hashlib, sys; sys.path.insert(0, sys.argv[1]);"
        "from tests.golden.test_report_goldens import all_files;"
        "[print(n, hashlib.sha256(b).hexdigest()) for n, b in sorted(all_files().items())]"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, str(REPO)],
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONHASHSEED": "4242", "PATH": ""},
    )
    here = "".join(f"{n} {hashlib.sha256(b).hexdigest()}\n" for n, b in sorted(all_files().items()))
    assert out.stdout == here
