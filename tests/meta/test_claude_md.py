"""CLAUDE.md starts with BUILD_PROMPT §0 verbatim (§0, Phase 1 A6)."""

from __future__ import annotations

from tests.conftest import REPO

START = "## 0. Standing rules\n"
END = "\n\n---\n\n## 1. "


def standing_rules() -> str:
    spec = (REPO / "docs" / "BUILD_PROMPT.md").read_text(encoding="utf-8")
    begin = spec.index(START)
    return spec[begin : spec.index(END, begin)] + "\n"


def test_claude_md_begins_with_section_0_verbatim() -> None:
    claude = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
    rules = standing_rules()
    assert claude.startswith(rules), "CLAUDE.md does not start with BUILD_PROMPT §0 verbatim"


def test_section_0_is_not_trivially_short() -> None:
    rules = standing_rules()
    assert "### 0.1 Stage-by-stage with hard stops" in rules
    assert "### 0.12 Framing" in rules
