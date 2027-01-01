"""The detector freeze for the fresh set (ADR-0037 O6).

The static detector, the runtime detector (both under ``src/orthrus/discover/``) and every policy
file (``policy/``) are frozen at the tag ``detector-frozen-draw2`` (ADR-0041 O1(a)). Once
``bench/fresh/`` exists, any difference from the tag in those paths (a changed, deleted or new
file) voids the fresh set.

This module only runs git. It never imports a detector, scanner or scorer.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

# ADR-0041 O1(a). Draw #1 was frozen at detector-frozen-phase13.
FREEZE_TAG = "detector-frozen-draw2"
FROZEN_PATHS = ("src/orthrus/discover", "policy")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )


def frozen_changes(repo: Path, tag: str = FREEZE_TAG) -> list[str]:
    """Paths under FROZEN_PATHS that differ from ``tag``: changed, deleted or untracked.

    Raises ``LookupError`` if the tag is not in the repository (fail closed).
    """
    if _git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}").returncode != 0:
        raise LookupError(f"tag {tag} not found: fetch tags (CI checks out with fetch-depth: 0)")
    diff = _git(repo, "diff", "--name-only", f"{tag}^{{commit}}", "--", *FROZEN_PATHS)
    new = _git(repo, "ls-files", "--others", "--exclude-standard", "--", *FROZEN_PATHS)
    for proc in (diff, new):
        if proc.returncode != 0:
            raise LookupError(f"git failed: {proc.stderr.strip()}")
    return sorted({*diff.stdout.split("\n"), *new.stdout.split("\n")} - {""})


def freeze_problems(repo: Path, tag: str = FREEZE_TAG) -> list[str]:
    """Empty unless ``bench/fresh/`` exists and the frozen paths differ from ``tag``."""
    if not (repo / "bench" / "fresh").exists():
        return []
    try:
        changed = frozen_changes(repo, tag)
    except LookupError as exc:
        return [str(exc)]
    return [f"{p}: differs from {tag}; this voids the fresh set (ADR-0037 O6)" for p in changed]
