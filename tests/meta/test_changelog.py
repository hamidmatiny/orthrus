"""CHANGELOG.md: Keep a Changelog layout, generated numbers only (BUILD_PROMPT §0.4)."""

from __future__ import annotations

import importlib.util
import sys
from types import ModuleType

import pytest

from tests.conftest import REPO


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("changelog", REPO / "scripts" / "changelog.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["changelog"] = module
    spec.loader.exec_module(module)
    return module


cl = _load()

README_AT = {
    "v0.2.0": "x\n<!-- metrics:start -->\n| Tests passing | 20 / 20 |\n<!-- metrics:end -->\ny",
    "v0.1.0": "x\n<!-- metrics:start -->\n| Tests passing | 10 / 10 |\n<!-- metrics:end -->\ny",
}
DATES = {"v0.2.0": "2026-02-02", "v0.1.0": "2026-01-01"}
EVIDENCE = (
    "# Test evidence\n\n## Breaks\n\n| Break | File |\n|---|---|\n| M01 | a |\n| E02 | b |\n"
    "\n## Every test\n\n| t | M01 |\n\nTests collected: 7. Tests never failed: 0.\n"
)
DOC = (
    "# Changelog\n\n## [Unreleased]\n\n- Phase 4 work.\n\n"
    "## [0.2.0] - date\n\n- Second.\n\n"
    "<!-- generated:v0.2.0:start -->\n<!-- generated:v0.2.0:end -->\n\n"
    "## [0.1.0] - date\n\n- First.\n\n"
    "<!-- generated:v0.1.0:start -->\n<!-- generated:v0.1.0:end -->\n\n"
    "## Phase 0 (untagged)\n\n- Decisions.\n\n<!-- generated:links -->\n"
)


def _show(ref: str, path: str) -> str:
    return README_AT[ref] if path == "README.md" else EVIDENCE


def _fill(doc: str = DOC) -> str:
    return str(cl.fill(doc, _show, DATES.__getitem__))


def test_committed_changelog_has_no_typed_numbers() -> None:
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.startswith("# Changelog\n")
    assert "## [Unreleased]" in text
    assert cl.stray_digits(text) == []


def test_committed_changelog_lists_every_version_newest_first_with_a_link() -> None:
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    vs = cl.versions(text)
    assert vs and vs == sorted(vs, key=lambda v: tuple(int(p) for p in v.split(".")), reverse=True)
    for v in vs:
        assert f"<!-- generated:v{v}:start -->" in text
        assert f"[{v}]: {cl.RELEASES_URL}v{v}" in text


def test_typed_number_in_prose_is_flagged_but_generated_parts_are_not() -> None:
    filled = _fill()
    assert cl.stray_digits(filled) == []
    assert cl.stray_digits(filled.replace("- First.", "- First, with 12 tests.")) == [
        "- First, with 12 tests."
    ]
    with pytest.raises(SystemExit, match="typed numbers"):
        _fill(DOC.replace("- Second.", "- Second: 99% coverage."))


def test_fill_copies_each_tagged_metrics_table_date_and_link() -> None:
    out = _fill()
    assert "## [0.2.0] - 2026-02-02" in out and "## [0.1.0] - 2026-01-01" in out
    v2 = out.split("<!-- generated:v0.2.0:start -->")[1].split("<!-- generated:v0.2.0:end -->")[0]
    assert "| Tests passing | 20 / 20 |" in v2 and "10 / 10" not in v2
    assert out.endswith(
        f"<!-- generated:links -->\n[0.2.0]: {cl.RELEASES_URL}v0.2.0\n"
        f"[0.1.0]: {cl.RELEASES_URL}v0.1.0\n"
    )
    assert _fill(out) == out  # idempotent


def test_fill_refuses_versions_out_of_order() -> None:
    swapped = DOC.replace("[0.2.0]", "[9.9.9]").replace("[0.1.0]", "[0.2.0]")
    swapped = swapped.replace("[9.9.9]", "[0.1.0]")
    with pytest.raises(SystemExit, match="newest first"):
        _fill(swapped)


def test_release_notes_hold_one_section_and_the_evidence_totals() -> None:
    text = _fill()
    notes = cl.notes(text, "0.1.0", _show, lambda _ref, _dir: ["phase-1.md", "phase-10.md"])
    assert notes.startswith("- First.")
    assert "Second" not in notes and "Decisions" not in notes and "[0.1.0]:" not in notes
    assert "| Tests passing | 10 / 10 |" in notes
    assert "`docs/test-evidence/phase-10.md`" in notes
    assert "2 named breaks" in notes and "Tests collected: 7. Tests never failed: 0." in notes
