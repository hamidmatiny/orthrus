"""docs/ is prose that tools must not rewrite (operator, 2026-12-10).

`ruff format .` once rewrote the Python code blocks inside docs/BUILD_PROMPT.md. pyproject.toml now
excludes docs/ from ruff even when a path is named explicitly (force-exclude); these tests check
that, and that the spec in the working tree is exactly the committed spec.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from tests.conftest import REPO

SPEC = "docs/BUILD_PROMPT.md"


def test_ruff_format_never_touches_docs() -> None:
    for target in (SPEC, "docs"):
        run = subprocess.run(
            [sys.executable, "-m", "ruff", "format", "--check", target],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        assert "No Python files found" in run.stderr


@pytest.mark.skipif(not (REPO / ".git").exists(), reason="needs the git history")
def test_build_prompt_matches_its_committed_version() -> None:
    git = shutil.which("git")
    assert git is not None
    committed = subprocess.run(
        [git, "show", f"HEAD:{SPEC}"], cwd=REPO, capture_output=True, check=True
    ).stdout
    assert (REPO / SPEC).read_bytes() == committed, f"{SPEC} differs from HEAD; restore it"
