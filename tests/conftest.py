from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from orthrus.safety.limits import Limits

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "bench" / "results"


def results_fingerprint(results: Path = RESULTS) -> dict[str, str]:
    """Every file under a results directory, by relative path, with its SHA-256."""
    if not results.is_dir():
        return {}
    return {
        p.relative_to(results).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(results.rglob("*"))
        if p.is_file()
    }


def results_changes(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


@pytest.fixture(autouse=True)
def _committed_results_untouched(request: pytest.FixtureRequest) -> Iterator[None]:
    """No test may write to bench/results/ (ledgers and results are committed records)."""
    before = results_fingerprint()
    yield
    changed = results_changes(before, results_fingerprint())
    if changed:
        pytest.fail(f"{request.node.nodeid} changed bench/results/: {changed}", pytrace=False)


SMALL = Limits(
    max_file_bytes=1000,
    max_total_bytes=5000,
    max_file_count=10,
    max_dir_depth=3,
    max_archive_nesting=2,
    max_decompression_ratio=100,
    max_yaml_aliases=5,
    max_yaml_expanded_nodes=50,
    max_json_depth=4,
    max_log_line_bytes=20,
    max_log_file_bytes=200,
    max_log_lines=8,
)


def small(**overrides: int) -> Limits:
    """Small limits for boundary tests; override single fields by name."""
    return replace(SMALL, **overrides)


@pytest.fixture
def repo() -> Path:
    return REPO
