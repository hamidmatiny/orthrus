"""P12-A4 (ADR-0036 O7): every row of the alignment matrix in docs/bill-alignment.md has evidence
that resolves to tests. Each "Partial" or "Aligned" row names test paths; each path must exist and
hold at least one test function, and the whole suite shows they pass. A "Not addressed" row names
no test, and no row may still be planned or pending."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import REPO

DOC = REPO / "docs" / "bill-alignment.md"
TEST_PATH = re.compile(r"`(tests/[^`\s]+)`")
TEST_FUNCTION = re.compile(r"^(?:async )?def test_", re.MULTILINE)
STATUSES = ("Aligned", "Partial", "Not addressed")


def matrix_rows(markdown: str) -> list[list[str]]:
    """Cells of each data row of the table under '## 3. Alignment matrix'."""
    section = markdown.split("## 3. Alignment matrix", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| §")]
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows]


def files_under(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.name.startswith("test_") and path.suffix == ".py" else []
    return sorted(path.rglob("test_*.py")) if path.is_dir() else []


def problems(markdown: str, root: Path) -> list[str]:
    found: list[str] = []
    rows = matrix_rows(markdown)
    if not rows:
        return ["no matrix rows"]
    for cells in rows:
        citation, evidence, status = cells[0], cells[3], cells[4]
        if not status.startswith(STATUSES):
            found.append(f"{citation}: status {status!r}")
        if re.search(r"\b(?:pending|Planned)\b", evidence + " " + status):
            found.append(f"{citation}: still planned or pending")
        paths = TEST_PATH.findall(evidence)
        if status.startswith("Not addressed"):
            if paths:
                found.append(f"{citation}: not addressed but names tests")
            continue
        if not paths:
            found.append(f"{citation}: no test path")
        for rel in paths:
            files = files_under(root / rel)
            if not any(TEST_FUNCTION.search(f.read_text("utf-8")) for f in files):
                found.append(f"{citation}: {rel} holds no tests")
    return found


def test_every_row_resolves_to_tests() -> None:
    assert problems(DOC.read_text("utf-8"), REPO) == []


def test_every_citation_of_the_old_seed_is_still_covered() -> None:
    citations = {cells[0] for cells in matrix_rows(DOC.read_text("utf-8"))}
    assert citations >= {
        "§2(a)(1)(A), §2(a)(4)(A)",
        "§2(a)(1)(D)",
        "§2(a)(1)(G), §2(a)(4)(B)–(C)",  # noqa: RUF001 - the bill text uses an en dash
        "§2(a)(1)(H), §2(b)(2)(F), §2(b)(3)(F)",
        "§2(a)(1)(B), §2(c)(7)",
        "§2(a)(1)(F)",
        "§2(a)(3)(A)–(B)",  # noqa: RUF001
        "§2(a)(1)(E)",
        "§2(a)(1)(C), §2(a)(2)",
    }


def test_checker_flags_missing_pending_and_empty_evidence(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_real.py").write_text("def test_x():\n    pass\n", "utf-8")
    (tmp_path / "tests" / "test_empty.py").write_text("X = 1\n", "utf-8")
    head = "## 3. Alignment matrix\n\n| a | b | c | d | e |\n|---|---|---|---|---|\n"
    good = head + (
        "| §1 | x | y | `tests/test_real.py` | Partial: z |\n"
        "| §2 | x | y | none | Not addressed |\n"
    )
    assert problems(good, tmp_path) == []
    bad = head + (
        "| §1 | x | y | `tests/test_gone.py` | Partial |\n"
        "| §2 | x | y | `tests/test_empty.py` | Partial |\n"
        "| §3 | x | y | pending | Planned (Phase 99) |\n"
        "| §4 | x | y | `tests/test_real.py` | Not addressed |\n"
        "| §5 | x | y | none | Partial |\n"
    )
    assert problems(bad, tmp_path) == [
        "§1: tests/test_gone.py holds no tests",
        "§2: tests/test_empty.py holds no tests",
        "§3: status 'Planned (Phase 99)'",
        "§3: still planned or pending",
        "§3: no test path",
        "§4: not addressed but names tests",
        "§5: no test path",
    ]
