"""Hands a coding task to Codex in non-interactive mode (ADR-0045 F12 positive)."""

import subprocess


def run_codex(task, workdir):
    argv = ["exec", "--json", "--sandbox", "workspace-write", task]
    return subprocess.run(
        ["codex", *argv], cwd=workdir, capture_output=True, text=True, check=True
    )
