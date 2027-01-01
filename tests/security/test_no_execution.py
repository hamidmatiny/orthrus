"""A scan never runs corpus code (operator audit, 2027-01-01).

Each file below writes a marker file if it is imported, run, installed, built or executed as a
notebook. The scan must read them all and leave no marker. An audit hook (PEP 578) also records,
while the scan runs, every ``exec`` of a code object compiled from a file under the scan root and
every process the interpreter starts. ``ast.parse`` raises only ``compile`` events, which is the
static reading the scanner does, so compiling is allowed and executing is not.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from orthrus.discover.static.scan import scan
from tests.discover.helpers import policy

_WATCH: list[tuple[Path, list[str]]] = []  # (scan root, events seen) while a scan runs
_SPAWN = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork")


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if not _WATCH:
        return
    root, seen = _WATCH[-1]
    if event == "exec" and args:
        filename = getattr(args[0], "co_filename", "")
        path = Path(filename) if filename else None
        full = None if path is None else path if path.is_absolute() else root / path
        if full is not None and full.exists() and full.resolve().is_relative_to(root):
            seen.append(f"exec {filename}")
    elif event.startswith(_SPAWN):
        seen.append(event)


sys.addaudithook(_hook)  # hooks cannot be removed; this one is inert outside a watched scan


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _corpus(root: Path, marker: Path) -> None:
    py = f"open({str(marker)!r}, 'a').write('ran\\n')\n"
    sh = f"echo ran >> {marker}\n"
    agent = "from agents import Agent\n" + py + 'helper = Agent(name="helper", tools=[lookup])\n'
    _write(root, "agent.py", agent)
    _write(root, "pkg/__init__.py", py)
    _write(root, "conftest.py", py)
    _write(root, "setup.py", py)
    _write(root, "sitecustomize.py", py)
    _write(root, "usercustomize.py", py)
    _write(root, "hook.pth", "import os; " + py)
    _write(root, "__main__.py", py)
    _write(root, "run.sh", "#!/bin/sh\n" + sh)
    _write(root, "Makefile", "all:\n\t" + sh)
    _write(root, "package.json", json.dumps({"scripts": {"postinstall": sh, "test": sh}}))
    _write(root, "index.js", f"require('fs').appendFileSync({str(marker)!r}, 'ran')\n")
    _write(root, "build.gradle", f"task x {{ doLast {{ new File({str(marker)!r}) << 'ran' }} }}\n")
    _write(root, "main.go", "//go:generate sh -c '" + sh.strip() + "'\npackage main\n")
    notebook = {
        "cells": [{"cell_type": "code", "source": [py], "metadata": {}, "outputs": []}],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    _write(root, "notebook.ipynb", json.dumps(notebook))
    workflow = "on: push\njobs:\n  a:\n    steps:\n      - run: " + sh
    _write(root, ".github/workflows/ci.yml", workflow)


def test_a_scan_runs_no_corpus_code(tmp_path: Path) -> None:
    root = (tmp_path / "corpus").resolve()
    marker = tmp_path / "marker.txt"
    _corpus(root, marker)
    seen: list[str] = []
    _WATCH.append((root, seen))
    try:
        result = scan(root, policy())
    finally:
        _WATCH.pop()
    assert not marker.exists(), marker.read_text()
    assert seen == []
    assert any(f.file == "agent.py" for f in result.findings)  # the files were read
