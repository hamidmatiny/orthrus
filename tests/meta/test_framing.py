"""ORTHRUS is 'aligned with', never 'compliant' or 'certified' (§0.12).

Scope: README.md, docs/**/*.md and report templates. docs/BUILD_PROMPT.md is the spec that
states the rule itself, so it is out of scope, and docs/test-evidence/ is generated test output
that quotes failure messages verbatim (it describes tests, it makes no claim about ORTHRUS).
A match is allowed only on a line listed verbatim in tests/meta/framing_allowlist.txt
(the Limitations line that says ORTHRUS is not compliant).
"""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import REPO

PATTERN = re.compile(r"complian|certif", re.IGNORECASE)
ALLOWLIST = REPO / "tests" / "meta" / "framing_allowlist.txt"


def scanned_files() -> list[Path]:
    files = [REPO / "README.md"]
    files += sorted(
        p
        for p in (REPO / "docs").rglob("*.md")
        if p.name != "BUILD_PROMPT.md" and "test-evidence" not in p.parts
    )
    templates = REPO / "src" / "orthrus" / "report" / "templates"
    if templates.is_dir():
        files += sorted(p for p in templates.rglob("*") if p.is_file())
    return files


def violations(files: list[Path], allowed: set[str]) -> list[str]:
    found = []
    for f in files:
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if PATTERN.search(line) and line.strip() not in allowed:
                found.append(f"{f.name}:{n}: {line.strip()[:80]}")
    return found


def allowed_lines() -> set[str]:
    return {ln.strip() for ln in ALLOWLIST.read_text(encoding="utf-8").splitlines() if ln.strip()}


def test_no_forbidden_claim_words() -> None:
    assert violations(scanned_files(), allowed_lines()) == []


def test_allowlisted_lines_are_negations_in_limitations() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    limitations = readme.split("## Limitations", 1)[1].split("\n## ", 1)[0]
    for line in allowed_lines():
        assert "**not**" in line
        assert line in limitations


def test_detector_catches_a_claim_and_honours_the_allowlist(tmp_path: Path) -> None:
    f = tmp_path / "x.md"
    f.write_text("ORTHRUS is fully compliant.\nIt is **not** certified.\nAligned.\n", "utf-8")
    assert violations([f], set()) == [
        "x.md:1: ORTHRUS is fully compliant.",
        "x.md:2: It is **not** certified.",
    ]
    assert violations([f], {"It is **not** certified."}) == ["x.md:1: ORTHRUS is fully compliant."]
