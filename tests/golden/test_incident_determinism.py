"""Incident outputs are byte-identical: twice in process and once in a fresh process (§0.7).

Covers `incident scan` and both files of `incident report` (ADR-0035 O2, O5).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus import cli
from tests.conftest import REPO
from tests.incident.helpers import (
    AGENT,
    AS_OF,
    BEFORE,
    OTHER,
    Row,
    at,
    signed_manifest,
    write_expect,
    write_log,
    write_trust,
)


def _fresh(args: list[str]) -> None:
    """`orthrus <args>` in a new interpreter with another hash seed."""
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from orthrus.cli import main; raise SystemExit(main(sys.argv[2:]))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, str(REPO), *args],
        capture_output=True,
        check=False,
        env={"PYTHONHASHSEED": "4242", "PATH": ""},
    )
    assert out.returncode in (0, 1), out.stderr.decode()


@pytest.fixture
def inputs(tmp_path: Path) -> list[str]:
    signer = Ed25519PrivateKey.generate()
    mdir, agent = signed_manifest(tmp_path, ["lookup"], signer)
    rows: list[Row] = [
        (at(1, BEFORE), AGENT, "outbound", "api.openai.com"),
        *[(at(i), agent, "tool_call", "lookup" if i % 3 else "shell") for i in range(70)],
        (at(80), OTHER, "outbound", "b.example"),
        (at(81), AGENT, "outbound", "a.example"),
        (at(82), OTHER, "credential_read", "env:OPENAI_API_KEY"),
    ]
    logdir = write_log(tmp_path / "log", rows)
    exp = write_expect(tmp_path / "expect.yaml", {agent: {"tools": ["lookup"]}})
    return [
        str(logdir),
        "--as-of",
        AS_OF,
        "--trust",
        str(write_trust(tmp_path / "trust.json")),
        "--manifests",
        str(mdir),
        "--manifest-trust",
        str(write_trust(tmp_path / "mtrust.json", signer)),
        "--expect",
        str(exp),
    ]


def _digests(paths: list[Path]) -> list[str]:
    return [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]


def test_incident_scan_output_is_byte_identical(inputs: list[str], tmp_path: Path) -> None:
    outs = [tmp_path / f"scan-{i}.json" for i in range(3)]
    for out in outs[:2]:
        cli.main(["incident", "scan", *inputs, "--out", str(out)])
    _fresh(["incident", "scan", *inputs, "--out", str(outs[2])])
    doc = json.loads(outs[0].read_bytes())
    assert {f["rule"] for f in doc["findings"]} == {"I1", "I2", "I3", "I4", "I5"}
    assert len(set(_digests(outs))) == 1


def test_incident_report_files_are_byte_identical(inputs: list[str], tmp_path: Path) -> None:
    dirs = [tmp_path / f"report-{i}" for i in range(3)]
    for d in dirs[:2]:
        cli.main(["incident", "report", *inputs, "--out", str(d)])
    _fresh(["incident", "report", *inputs, "--out", str(dirs[2])])
    for name in ("incident-report.json", "incident-report.md"):
        assert len(set(_digests([d / name for d in dirs]))) == 1
