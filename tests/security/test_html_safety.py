"""S6: HTML report safety (BUILD_PROMPT §0.8, §9; ADR-0024). Mutation M08: autoescape off."""

from __future__ import annotations

import base64
import hashlib
import html as html_lib
import re
from dataclasses import replace

from orthrus.report.html import render_html
from tests.report.fixtures import hostile_inventory, report_inventory


def _html() -> str:
    return render_html(hostile_inventory().to_dict())


def test_hostile_strings_are_escaped_everywhere() -> None:
    html = _html()
    assert "<script" not in html.lower()
    assert "&lt;script&gt;" in html
    assert '"dq"' not in html and "&#34;dq&#34;" in html
    assert "'q'" not in html and "&#39;q&#39;" in html
    # every field that carries HOSTILE shows it escaped: name, description, path, anchor, ...
    assert html.count("&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt;") >= 10


def test_no_url_and_no_followable_reference_anywhere() -> None:
    for html in (_html(), render_html(report_inventory().to_dict())):
        assert not re.search(r"(?i)https?://", html)
        for attr in ("href=", "src=", "action=", "<script", "<img", "<link", "<iframe", "<form"):
            assert attr not in html.lower(), attr


def test_a_url_in_repository_text_is_shown_defanged() -> None:
    assert "https[:]//evil.example/p" in _html()


def test_javascript_url_is_inert_text() -> None:
    inv = hostile_inventory()
    named = replace(inv, agents=(replace(inv.agents[0], name="javascript:alert(1)"),))
    html = render_html(named.to_dict())
    assert "javascript:alert(1)" in html  # shown as text ...
    assert not re.search(r"(?i)=\s*[\"']?\s*javascript:", html)  # ... never as an attribute


def test_csp_meta_is_first_in_head_and_pins_the_only_style() -> None:
    html = _html()
    head = html.split("<head>", 1)[1]
    first = head.lstrip().split("\n", 1)[0]
    m = re.fullmatch(
        r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', first.strip()
    )
    assert m, first
    csp = html_lib.unescape(m.group(1))  # browsers decode attribute entities
    assert csp.startswith("default-src 'none'; style-src 'sha256-")
    assert "img-src data:" in csp and "base-uri 'none'" in csp and "form-action 'none'" in csp
    assert "unsafe-inline" not in csp and "script-src" not in csp
    styles = re.findall(r"<style>(.*?)</style>", html, re.DOTALL)
    assert len(styles) == 1
    digest = base64.b64encode(hashlib.sha256(styles[0].encode()).digest()).decode()
    assert f"'sha256-{digest}'" in csp


def test_no_inline_event_handlers_or_style_attributes() -> None:
    html = _html()
    assert not re.search(r"(?i)<[^>]*\son[a-z]+\s*=", html)
    assert not re.search(r"(?i)<[^>]*\sstyle\s*=", html)
