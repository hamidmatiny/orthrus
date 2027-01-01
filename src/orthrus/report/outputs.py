"""Every output format rendered from the one canonical inventory document (ADR-0023, ADR-0024).

``render_outputs`` builds and validates every requested file before the caller writes any of
them, so a failing export never leaves a half-written output directory.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from orthrus.errors import OrthrusError, UsageError
from orthrus.report.canonical_json import canonicalize
from orthrus.report.cyclonedx import to_cyclonedx
from orthrus.report.html import render_html_bytes
from orthrus.report.markdown import render_markdown_bytes
from orthrus.report.sarif import BANDS, to_sarif
from orthrus.report.schemas import validate_cyclonedx, validate_sarif
from orthrus.resources import schemas_dir
from orthrus.safety.validators import local_validator

FILES = {
    "json": "inventory.json",
    "cdx": "inventory.cdx.json",
    "sarif": "orthrus.sarif",
    "html": "report.html",
    "md": "report.md",
}


def parse_formats(text: str) -> tuple[str, ...]:
    names = [x.strip() for x in text.split(",") if x.strip()]
    unknown = sorted(set(names) - FILES.keys())
    if unknown or not names:
        raise UsageError(f"--format takes a comma-separated subset of {', '.join(FILES)}")
    return tuple(sorted(set(names), key=list(FILES).index))


def _cdx(doc: Mapping[str, Any], threshold: str) -> bytes:
    bom = to_cyclonedx(doc)
    validate_cyclonedx(bom)
    return canonicalize(bom) + b"\n"


def _sarif(doc: Mapping[str, Any], threshold: str) -> bytes:
    log = to_sarif(doc, threshold)
    validate_sarif(log)
    return canonicalize(log) + b"\n"


RENDER: dict[str, Callable[[Mapping[str, Any], str], bytes]] = {
    "json": lambda doc, _t: canonicalize(dict(doc)) + b"\n",
    "cdx": _cdx,
    "sarif": _sarif,
    "html": lambda doc, _t: render_html_bytes(doc),
    "md": lambda doc, _t: render_markdown_bytes(doc),
}


def render_outputs(
    doc: Mapping[str, Any], formats: tuple[str, ...], sarif_threshold: str = "low"
) -> list[tuple[str, bytes]]:
    if sarif_threshold not in BANDS:
        raise UsageError(f"--sarif-threshold must be one of {', '.join(BANDS)}")
    return [(FILES[f], RENDER[f](doc, sarif_threshold)) for f in formats]


def validate_diff(d: object) -> None:
    schema = json.loads((schemas_dir() / "diff-v1.schema.json").read_text(encoding="utf-8"))
    errors = sorted(local_validator(schema).iter_errors(d), key=lambda e: e.json_path)
    if errors:
        raise OrthrusError(f"diff fails its schema at {errors[0].json_path}: {errors[0].message}")
