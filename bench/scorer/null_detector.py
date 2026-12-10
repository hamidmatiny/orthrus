"""The null detector (ADR-0007 O6): reports nothing; the floor every detector is scored against."""

from __future__ import annotations

from typing import Any


def detect(corpus_root: object) -> dict[str, Any]:
    """Return an empty findings document for any corpus. It reads no file, so it skips none."""
    del corpus_root
    return {"findings": [], "files_skipped_limit": 0}
