"""ADR-0050's guard: its tables change only ``model_provider``, never which findings exist.

Every ``bench/dev`` stratum is scanned twice: with the policy as it is, and with the ADR-0050
tables (base-URL hosts and patterns, and the ``without_base_url`` prefixes) taken out, which is
the code's behaviour before ADR-0050. With ``provider`` removed, the two finding lists must be
identical. Dev-2 and dev3 get the same comparison from ``run_dev --list``, recorded in the
scoring-run log (ADR-0040 O5), never from a test.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from orthrus.discover.static import scan as scan_module
from orthrus.discover.static.finding import StaticFinding
from orthrus.discover.static.scope import Scope
from tests.conftest import REPO
from tests.discover.helpers import policy

DEV = REPO / "bench" / "dev"
STRATA = sorted(p for p in DEV.iterdir() if p.is_dir() and (p / "labels.yaml").is_file())


def _without_provider(found: list[StaticFinding]) -> list[dict[str, Any]]:
    return [{k: v for k, v in dataclasses.asdict(f).items() if k != "provider"} for f in found]


def _scan(root: Path) -> list[StaticFinding]:
    return scan_module.scan(root, policy(), continue_on_limit=True).findings


@pytest.fixture(scope="module")
def pairs() -> dict[str, tuple[list[StaticFinding], list[StaticFinding]]]:
    after = {p.name: _scan(p) for p in STRATA}
    original = Scope.from_policy.__func__  # type: ignore[attr-defined]

    def before_adr0050(cls: type[Scope], pol: Any) -> Scope:
        return dataclasses.replace(
            original(cls, pol), base_url_hosts=(), base_url_patterns=(), bare_prefixes=()
        )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Scope, "from_policy", classmethod(before_adr0050))
        before = {p.name: _scan(p) for p in STRATA}
    return {name: (before[name], after[name]) for name in after}


def test_adr0050_changes_no_finding_on_dev(
    pairs: dict[str, tuple[list[StaticFinding], list[StaticFinding]]],
) -> None:
    assert len(pairs) == len(STRATA) > 0
    for stratum, (before, after) in pairs.items():
        assert _without_provider(after) == _without_provider(before), stratum


def test_adr0050_does_change_providers_on_dev(
    pairs: dict[str, tuple[list[StaticFinding], list[StaticFinding]]],
) -> None:
    """The comparison above is not empty: the provider fixtures are reported by vendor."""
    changed = {
        a.provider
        for before, after in pairs.values()
        for b, a in zip(before, after, strict=True)
        if a.provider != b.provider
    }
    assert changed == {"alibaba", "baidu", "deepseek", "minimax", "moonshot", "zhipu"}
