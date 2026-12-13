"""Markdown report and its escaping (ADR-0024 O3)."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from orthrus.report.markdown import render_markdown
from orthrus.report.text import defang, md_escape
from tests.report.fixtures import hostile_inventory, report_inventory


@pytest.mark.parametrize(
    ("raw", "escaped"),
    [
        ("2026-12-13", "2026-12-13"),
        ("a|b", "a\\|b"),
        ("<script>", "&lt;script&gt;"),
        ("a & b", "a &amp; b"),
        ("[x](javascript:alert(1))", "\\[x\\](javascript:alert(1))"),
        ("*b* _i_ `c` ~s~ # h", "\\*b\\* \\_i\\_ \\`c\\` \\~s\\~ \\# h"),
        ("back\\slash", "back\\\\slash"),
        ("line\nbreak\r\tend\u2028x", "line break end x"),
        ("https://e.com/x", "https\\[:\\]//e.com/x"),
        ("see www.evil.com", "see www\\[.\\]evil.com"),
        ("mail a.b@evil.com", "mail a.b\\[@\\]evil.com"),
        ("npx @scope/pkg and x@v4", "npx @scope/pkg and x@v4"),
    ],
)
def test_md_escape(raw: str, escaped: str) -> None:
    assert md_escape(raw) == escaped


def test_defang_covers_every_scheme_in_any_case() -> None:
    assert defang("HTTPS://a ftp://b file:///c") == "HTTPS[:]//a ftp[:]//b file[:]///c"


def test_hostile_report_has_no_raw_markup_or_links() -> None:
    md = render_markdown(hostile_inventory().to_dict())
    assert "<script" not in md and "://" not in md
    # the only raw HTML is the report's own line breaks inside table cells
    assert set(re.findall(r"<[^>]*>", md)) <= {"<br>"}
    for line in md.splitlines():
        if line.startswith("|"):  # a hostile value cannot add or remove table columns
            assert len(re.findall(r"(?<!\\)\|", line)) in (3, 7)


def test_report_lists_every_agent_in_id_order() -> None:
    inv = report_inventory()
    md = render_markdown(inv.to_dict())
    order = [a.id for a in sorted(inv.agents, key=lambda a: a.id)]
    positions = [md.index(f"| ID | {md_escape(i)} |") for i in order]
    assert positions == sorted(positions)
    assert "Agents found: 6." in md
    assert "| framework\\_agent | 2 |" in md
    assert "src/big.py" in md and "file larger than max\\_file\\_bytes" in md


def test_credentials_show_names_and_the_literal_flag_only() -> None:
    md = render_markdown(report_inventory().to_dict())
    assert "ZZ\\_TOKEN (env); literal secret present (value not shown)" in md


def test_terminal_escape_sequences_cannot_reach_markdown_output() -> None:
    # threat model: terminal escape injection in text/Markdown output (ESC, CSI, OSC 8 links)
    for seq in ("\x1b[31mred", "\x9b31mred", "\x1b]8;;x\x1b\\link", "\x07bell\x00nul"):
        md = render_markdown(
            replace(
                report_inventory(),
                agents=(replace(report_inventory().agents[0], name=seq, description=seq),),
            ).to_dict()
        )
        assert not re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", md), repr(seq)
