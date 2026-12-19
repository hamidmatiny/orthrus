"""Untrusted inputs to the incident commands: manifests, expectations, damaged logs and
cut-off entries (ADR-0035 O1, O4, O6; §0.8)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.errors import EXIT_FINDINGS, EXIT_USAGE
from orthrus.tlog import log
from tests.incident.helpers import (
    AGENT,
    AS_OF,
    BEFORE,
    Row,
    at,
    run,
    signed_manifest,
    write_log,
    write_trust,
)

BASELINE: list[Row] = [(at(1, BEFORE), AGENT, "outbound", "api.openai.com")]


def scan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], logdir: Path, *extra: str
) -> tuple[int, str, str]:
    trust = write_trust(tmp_path / "trust.json")
    args = ["incident", "scan", str(logdir), "--as-of", AS_OF, "--trust", str(trust), *extra]
    return run(capsys, args)


def manifests(tmp_path: Path) -> tuple[Path, Path]:
    signer = Ed25519PrivateKey.generate()
    mdir, _ = signed_manifest(tmp_path, ["lookup"], signer)
    return mdir, write_trust(tmp_path / "mtrust.json", signer)


def test_a_manifest_that_is_not_an_envelope_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mdir, mtrust = manifests(tmp_path)
    (mdir / "junk.json").write_text('{"payload": 1}', encoding="utf-8")
    logdir = write_log(tmp_path / "log", BASELINE)
    code, _, err = scan(
        tmp_path, capsys, logdir, "--manifests", str(mdir), "--manifest-trust", str(mtrust)
    )
    assert code == EXIT_USAGE and "junk.json: not a valid signed manifest" in err


def test_two_manifests_for_one_agent_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mdir, mtrust = manifests(tmp_path)
    (mdir / "copy.json").write_bytes((mdir / "support.json").read_bytes())
    logdir = write_log(tmp_path / "log", BASELINE)
    code, _, err = scan(
        tmp_path, capsys, logdir, "--manifests", str(mdir), "--manifest-trust", str(mtrust)
    )
    assert code == EXIT_USAGE and "a second manifest for" in err


def test_a_symlinked_manifest_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mdir, mtrust = manifests(tmp_path)
    outside = tmp_path / "outside.json"
    (mdir / "support.json").rename(outside)
    (mdir / "support.json").symlink_to(outside)
    logdir = write_log(tmp_path / "log", BASELINE)
    code, _, err = scan(
        tmp_path, capsys, logdir, "--manifests", str(mdir), "--manifest-trust", str(mtrust)
    )
    assert code == EXIT_USAGE and "support.json: not a regular file" in err


@pytest.mark.parametrize("make", ["empty", "missing"])
def test_a_manifest_directory_with_nothing_to_read_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], make: str
) -> None:
    mtrust = write_trust(tmp_path / "mtrust.json")
    mdir = tmp_path / "m"
    if make == "empty":
        mdir.mkdir()
    logdir = write_log(tmp_path / "log", BASELINE)
    code, _, err = scan(
        tmp_path, capsys, logdir, "--manifests", str(mdir), "--manifest-trust", str(mtrust)
    )
    assert code == EXIT_USAGE
    assert ("no signed manifests" if make == "empty" else "not a directory") in err


def test_a_missing_expectations_file_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    logdir = write_log(tmp_path / "log", BASELINE)
    code, _, err = scan(tmp_path, capsys, logdir, "--expect", str(tmp_path / "nope.yaml"))
    assert code == EXIT_USAGE and "not a file" in err


def test_an_expectations_file_with_an_unknown_field_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exp = tmp_path / "expect.yaml"
    exp.write_text("schema_version: '1'\nagents:\n  - agent_id: a\n    tool: [x]\n")
    logdir = write_log(tmp_path / "log", BASELINE)
    assert scan(tmp_path, capsys, logdir, "--expect", str(exp))[0] == EXIT_USAGE


def test_a_log_that_is_not_a_directory_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = scan(tmp_path, capsys, tmp_path / "nope")
    assert code == EXIT_USAGE and "not a directory" in err


def test_an_unreadable_entry_ends_the_scanned_prefix(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows: list[Row] = [
        *BASELINE,
        (at(5), AGENT, "outbound", "a.example"),
        (at(6), AGENT, "outbound", "b.example"),
    ]
    logdir = write_log(tmp_path / "log", rows)
    path = logdir / log.ENTRIES
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(lines[0] + lines[1] + b"not json\n" + lines[2])
    code, out, _ = scan(tmp_path, capsys, logdir)
    doc = json.loads(out)
    assert code == EXIT_FINDINGS
    assert doc["entries"] == {"total": 4, "scanned": 2, "left_out": 2}
    assert [f["destination"] for f in doc["findings"]] == ["a.example"]


def test_cutoff_fields_that_are_not_strings_become_null(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    odd = {"operation": "cutoff_revert", "agent_id": 7, "before_sha256": ["x"]}
    rows: list[Row] = [
        (at(3, BEFORE), AGENT, "file_write", "old.json", {"operation": "cutoff_apply"}),
        (at(5), AGENT, "file_write", "mcp.json", odd),
        (at(6), AGENT, "file_write", "notes.txt", {"operation": "edit"}),
    ]
    _, out, _ = scan(tmp_path, capsys, write_log(tmp_path / "log", rows))
    assert json.loads(out)["cutoffs"] == [
        {
            "seq": 2,
            "ts": "2026-12-14T00:00:05Z",
            "operation": "cutoff_revert",
            "file": "mcp.json",
            "agent_id": None,
            "before_sha256": None,
            "after_sha256": None,
        }
    ]


def test_the_report_names_the_first_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows: list[Row] = [*BASELINE, (at(5), AGENT, "outbound", "a.example")]
    logdir = write_log(tmp_path / "log", rows)
    path = logdir / log.ENTRIES
    path.write_bytes(path.read_bytes().replace(b"a.example", b"q.example"))
    trust = write_trust(tmp_path / "trust.json")
    out = tmp_path / "out"
    args = ["incident", "report", str(logdir), "--as-of", AS_OF, "--trust", str(trust)]
    assert run(capsys, [*args, "--out", str(out)])[0] == EXIT_FINDINGS
    md = (out / "incident-report.md").read_text(encoding="utf-8")
    assert "- First failure: edit at entry 2" in md
