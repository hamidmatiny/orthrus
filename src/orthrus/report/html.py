"""HTML report (ADR-0024; BUILD_PROMPT §0.8, S6).

Jinja2 with ``autoescape=True``; one hash-pinned ``<style>``; a Content-Security-Policy meta
element first in ``<head>``; no script, link, image, form or URL. Untrusted strings are
defanged in the view before the template sees them.
"""

from __future__ import annotations

import base64
import functools
import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from orthrus.report.view import build_view

TEMPLATES = Path(__file__).resolve().parent / "templates"


@functools.cache
def environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=True,
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )


def stylesheet() -> str:
    return (TEMPLATES / "report.css").read_text(encoding="utf-8").strip()


def csp_for(style: str) -> str:
    digest = base64.b64encode(hashlib.sha256(style.encode("utf-8")).digest()).decode("ascii")
    return (
        f"default-src 'none'; style-src 'sha256-{digest}'; img-src data:; "
        "base-uri 'none'; form-action 'none'"
    )


def render_html(inventory: Mapping[str, Any]) -> str:
    style = stylesheet()
    template = environment().get_template("report.html.j2")
    trusted_style = Markup(style)  # noqa: S704 - packaged constant, hash-pinned in the CSP
    return template.render(v=build_view(inventory), style=trusted_style, csp=csp_for(style))


def render_html_bytes(inventory: Mapping[str, Any]) -> bytes:
    return render_html(inventory).encode("utf-8")
