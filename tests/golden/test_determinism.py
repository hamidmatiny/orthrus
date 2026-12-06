"""S7: identical inputs give byte-identical output, in-process and in a fresh process (§0.7)."""

from __future__ import annotations

import hashlib
import random
import subprocess
import sys
from dataclasses import replace

from orthrus.model.agent import Inventory
from tests.conftest import REPO
from tests.sample_inventory import sample_agents, sample_inventory

GOLDEN = REPO / "tests" / "golden" / "inventory_sample.json"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _shuffled_inventory(seed: int) -> Inventory:
    rng = random.Random(seed)
    agents = sample_agents()
    rng.shuffle(agents)
    shuffled = []
    for a in agents:
        locations = list(a.locations)
        tools = list(a.tools)
        creds = list(a.credentials)
        gates = list(a.hitl_gates)
        for items in (locations, tools, creds, gates):
            rng.shuffle(items)
        shuffled.append(
            replace(
                a,
                locations=tuple(locations),
                tools=tuple(tools),
                credentials=tuple(creds),
                hitl_gates=tuple(gates),
            )
        )
    base = sample_inventory()
    versions = dict(reversed(list(base.policy_versions.items())))
    return replace(base, agents=tuple(shuffled), policy_versions=versions)


def test_inventory_matches_committed_golden_file() -> None:
    assert sample_inventory().to_canonical_bytes() == GOLDEN.read_bytes()


def test_two_runs_are_identical() -> None:
    assert _sha(sample_inventory().to_canonical_bytes()) == _sha(
        sample_inventory().to_canonical_bytes()
    )


def test_construction_order_does_not_change_output() -> None:
    expected = sample_inventory().to_canonical_bytes()
    for seed in range(20):
        assert _shuffled_inventory(seed).to_canonical_bytes() == expected, f"seed {seed}"


def test_fresh_process_gives_the_same_bytes() -> None:
    code = (
        "import hashlib, sys; sys.path.insert(0, sys.argv[1]);"
        "from tests.sample_inventory import sample_inventory;"
        "print(hashlib.sha256(sample_inventory().to_canonical_bytes()).hexdigest())"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, str(REPO)],
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONHASHSEED": "12345", "PATH": ""},
    )
    assert out.stdout.strip() == _sha(sample_inventory().to_canonical_bytes())
