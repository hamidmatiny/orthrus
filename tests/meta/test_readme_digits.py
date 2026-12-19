"""No hand-typed numbers in README Results/Status outside the metrics markers (§0.4)."""

from __future__ import annotations

import re

from tests.conftest import REPO

GUARDED = ("Results", "Status", "Supported surfaces")
BLOCK = re.compile(r"<!-- (metrics|surfaces):start -->.*?<!-- \1:end -->", re.DOTALL)


def sections(markdown: str) -> dict[str, str]:
    out: dict[str, str] = {}
    current = None
    for line in markdown.splitlines(keepends=True):
        if line.startswith("## "):
            current = line[3:].strip()
            out[current] = ""
        elif current is not None:
            out[current] += line
    return out


def stray_digits(markdown: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for name, body in sections(markdown).items():
        if name in GUARDED:
            digits = re.findall(r"\d+", BLOCK.sub("", body))
            if digits:
                found[name] = digits
    return found


def test_readme_has_guarded_sections_and_one_metrics_block() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert set(GUARDED) <= set(sections(readme))
    assert readme.count("<!-- metrics:start -->") == 1
    assert readme.count("<!-- metrics:end -->") == 1


def test_no_digits_outside_markers_in_guarded_sections() -> None:
    assert stray_digits((REPO / "README.md").read_text(encoding="utf-8")) == {}


def test_guard_flags_digits_and_ignores_marker_content() -> None:
    doc = (
        "## Status\nAll 12 tests pass.\n"
        "## Results\n<!-- metrics:start -->\n99 tests\n<!-- metrics:end -->\n"
        "## Other\nVersion 3 is fine here.\n"
    )
    assert stray_digits(doc) == {"Status": ["12"]}


def test_guard_ignores_the_generated_surfaces_table_only() -> None:
    doc = (
        "## Supported surfaces\n<!-- surfaces:start -->\n| a | 34 |\n<!-- surfaces:end -->\n"
        "Plus 7 more.\n"
    )
    assert stray_digits(doc) == {"Supported surfaces": ["7"]}
