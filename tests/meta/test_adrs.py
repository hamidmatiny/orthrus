"""ADRs have the template headings and contiguous numbers (§0.5)."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import REPO

ADR_DIR = REPO / "docs" / "adr"
HEADINGS = ["Context", "Options considered", "Decision", "Consequences", "Sources", "Status"]
NAME_RE = re.compile(r"^(\d{4})-[a-z0-9]+(?:-[a-z0-9.]+)*\.md$")


def adr_files() -> list[Path]:
    return sorted(ADR_DIR.glob("*.md"))


def headings_missing(text: str) -> list[str]:
    lines = set(text.splitlines())
    return [h for h in HEADINGS if f"## {h}" not in lines]


def numbering_gaps(names: list[str]) -> list[int]:
    numbers = sorted(int(m.group(1)) for n in names if (m := NAME_RE.match(n)))
    return [i for i in range(1, (numbers[-1] if numbers else 0) + 1) if i not in numbers]


def test_there_are_adrs_and_names_follow_the_pattern() -> None:
    files = adr_files()
    assert files
    for f in files:
        assert NAME_RE.match(f.name), f.name


def test_every_adr_has_template_headings() -> None:
    problems = {f.name: m for f in adr_files() if (m := headings_missing(f.read_text("utf-8")))}
    assert problems == {}


def test_title_line_matches_file_number() -> None:
    for f in adr_files():
        first = f.read_text(encoding="utf-8").splitlines()[0]
        assert first.startswith(f"# ADR-{f.name[:4]}:"), f.name


def test_adr_numbers_are_contiguous_and_unique() -> None:
    names = [f.name for f in adr_files()]
    assert numbering_gaps(names) == []
    numbers = [n[:4] for n in names]
    assert len(numbers) == len(set(numbers))


def test_helpers_detect_problems() -> None:
    assert headings_missing("## Context\n## Decision\n") == [
        "Options considered",
        "Consequences",
        "Sources",
        "Status",
    ]
    assert numbering_gaps(["0001-a.md", "0003-c.md"]) == [2]
