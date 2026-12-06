"""No wall-clock reads in src/ outside clock.py; only cli.py may import clock (§0.7, S8)."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import REPO

SRC = REPO / "src" / "orthrus"
CLOCK = SRC / "clock.py"
# Modules allowed to import orthrus.clock: the CLI entry point (and, from Phase 8, the sidecar).
CLOCK_CALLERS = {SRC / "cli.py"}

WALL_CLOCK = re.compile(
    r"\.(now|utcnow|today|fromtimestamp|utcfromtimestamp)\s*\("
    r"|\btime\.(time|time_ns|localtime|gmtime|ctime|asctime|strftime)\s*\("
    r"|\bfrom\s+time\s+import\b"
)
CLOCK_IMPORT = re.compile(r"\bfrom\s+orthrus\s+import\s+clock\b|\borthrus\.clock\b")


def wall_clock_hits(paths: list[Path]) -> list[str]:
    hits = []
    for path in paths:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if WALL_CLOCK.search(line):
                hits.append(f"{path.name}:{n}: {line.strip()}")
    return hits


def test_no_wall_clock_outside_clock_py() -> None:
    files = sorted(p for p in SRC.rglob("*.py") if p != CLOCK)
    assert wall_clock_hits(files) == []


def test_only_entry_points_import_clock() -> None:
    offenders = [
        p.relative_to(SRC).as_posix()
        for p in sorted(SRC.rglob("*.py"))
        if p not in CLOCK_CALLERS | {CLOCK} and CLOCK_IMPORT.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_pattern_catches_common_forms(tmp_path: Path) -> None:
    f = tmp_path / "m.py"
    f.write_text(
        "a = datetime.now()\nb = datetime.datetime.utcnow()\nc = date.today()\n"
        "d = time.time()\nfrom time import time\nok = timestamp_now\n",
        encoding="utf-8",
    )
    assert len(wall_clock_hits([f])) == 5


def test_clock_returns_aware_utc() -> None:
    from orthrus import clock

    assert clock.now_utc().utcoffset() is not None
    assert clock.today_utc() == clock.now_utc().date()
