"""`orthrus runtime ingest` (ADR-0033 O6): output, exit codes and determinism."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from orthrus import cli
from orthrus.errors import EXIT_CLEAN, EXIT_FINDINGS, EXIT_USAGE
from orthrus.identity.manifest import validate
from orthrus.resources import schemas_dir
from tests.conftest import REPO

DEV = REPO / "bench" / "runtime" / "dev"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    shutil.copytree(DEV, tmp_path / "logs")
    (tmp_path / "allow.yaml").write_text(
        'schema_version: "1"\nfiles: [squid/access.log, coredns/coredns.log, envoy/access.log]\n'
    )
    return tmp_path


def run(root: Path, *logs: str, extra: tuple[str, ...] = ()) -> tuple[int, dict]:  # type: ignore[type-arg]
    out = root / "runtime.json"
    code = cli.main(
        [
            "runtime",
            "ingest",
            "--root",
            str(root / "logs"),
            "--allow",
            str(root / "allow.yaml"),
            "--out",
            str(out),
            *extra,
            *logs,
        ]
    )
    return code, (json.loads(out.read_text()) if out.exists() else {})


def test_findings_exit_1_and_the_output_validates(root: Path) -> None:
    code, doc = run(root, "squid/access.log")
    assert code == EXIT_FINDINGS
    validate(doc, schemas_dir(), "runtime-v1.schema.json")
    assert [f["source"] for f in doc["findings"]] == [
        "10.0.1.15",
        "10.0.1.22",
        "10.0.1.22",
        "10.0.1.60",
    ]
    assert doc["files"][0]["format"] == "squid" and doc["rule"]["window_seconds"] == 600
    assert "endpoints/llm_api.yaml" in doc["policy_versions"]


def test_no_finding_exits_0(root: Path) -> None:
    (root / "logs" / "squid" / "access.log").write_text(
        "1796115605.000     41 10.0.1.50 TCP_MISS/200 2310 GET http://intranet.example.org/ - "
        "HIER_DIRECT/203.0.113.20 text/html\n"
    )
    code, doc = run(root, "squid/access.log")
    assert code == EXIT_CLEAN and doc["findings"] == [] and doc["files"][0]["contacts"] == 1


def test_a_wrong_format_override_reads_nothing_as_contacts(root: Path) -> None:
    code, doc = run(root, "squid/access.log", extra=("--format", "coredns"))
    assert code == EXIT_CLEAN and doc["files"][0]["lines_unparsed"] == 24


def test_no_allowlist_means_nothing_is_read(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["runtime", "ingest", "--root", str(root / "logs"), "squid/access.log"])
    assert code == EXIT_USAGE
    assert "deny by default" in capsys.readouterr().err


def test_output_is_byte_identical_across_runs_and_processes(root: Path) -> None:
    logs = ("squid/access.log", "coredns/coredns.log", "envoy/access.log")
    run(root, *logs)
    first = hashlib.sha256((root / "runtime.json").read_bytes()).hexdigest()
    run(root, *reversed(logs))
    second = hashlib.sha256((root / "runtime.json").read_bytes()).hexdigest()
    out = root / "fresh.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "orthrus.cli",
            "runtime",
            "ingest",
            "--root",
            str(root / "logs"),
            "--allow",
            str(root / "allow.yaml"),
            "--out",
            str(out),
            *logs,
        ],
        check=False,
        capture_output=True,
    )
    third = hashlib.sha256(out.read_bytes()).hexdigest()
    assert first == second == third
