"""The file types out of scope for the fresh set from draw #2 on (ADR-0002 D7, ADR-0054).

The rule reads only a path, never its contents, and nothing of ORTHRUS's detection rules: a
file is out of scope when its name ends in one of the suffixes, or is one of the lockfile names,
compared case-insensitively. The lists are data, in ``bench/label_scope.json``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCOPE_FILE = Path(__file__).resolve().parent / "label_scope.json"
_DOC: dict[str, Any] = json.loads(SCOPE_FILE.read_text(encoding="utf-8"))
ADR: str = _DOC["adr"]
REASON: str = _DOC["reason"]
SUFFIXES: tuple[str, ...] = tuple(s.lower() for s in _DOC["suffixes"])
NAMES: frozenset[str] = frozenset(n.lower() for n in _DOC["names"])


def out_of_scope(rel: str) -> bool:
    """Whether the repository path ``rel`` is of a type that can never hold a positive."""
    name = rel.rsplit("/", 1)[-1].lower()
    return name in NAMES or name.endswith(SUFFIXES)


def passage() -> str:
    """The prompt's out-of-scope passage, as the template has it under "How to work", step 2."""
    suffixes = ", ".join(f"`{s}`" for s in _DOC["suffixes"])
    names = ", ".join(f"`{n}`" for n in _DOC["names"])
    kept = ", ".join(f"`{k}`" for k in _DOC["kept"])
    return (
        "   - **Out of scope** (ADR-0002 D7, clarification of 2027-01-02; ADR-0054): files of "
        "these types can never hold a positive, so never label them, not even as negatives: "
        f"{suffixes}, and the lockfiles {names}. {kept} and shell files are in scope.\n"
    )
