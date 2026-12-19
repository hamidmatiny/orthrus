"""`orthrus incident scan` and `incident report` on real logs (P11-A2, P11-A3, ADR-0035 O1, O2,
O4 to O7)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.errors import EXIT_CLEAN, EXIT_FINDINGS, EXIT_USAGE
from orthrus.identity.manifest import validate
from orthrus.resources import schemas_dir
from orthrus.tlog import log
from tests.incident.helpers import (
    AGENT,
    AS_OF,
    BEFORE,
    OTHER,
    Row,
    at,
    run,
    signed_manifest,
    write_expect,
    write_log,
    write_trust,
)
from tests.tlog.helpers import key, limits

BASELINE: list[Row] = [(at(1, BEFORE), AGENT, "outbound", "api.openai.com")]


def scan_args(tmp_path: Path, logdir: Path, *extra: str) -> list[str]:
    trust = write_trust(tmp_path / "trust.json")
    return ["incident", "scan", str(logdir), "--as-of", AS_OF, "--trust", str(trust), *extra]


def scan_doc(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], rows: list[Row], *extra: str
) -> tuple[int, dict[str, Any], str]:
    logdir = write_log(tmp_path / "log", rows)
    code, out, err = run(capsys, scan_args(tmp_path, logdir, *extra))
    doc = json.loads(out)
    validate(doc, schemas_dir(), "incident-v1.schema.json")
    return code, doc, err


def report_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], rows: list[Row], *extra: str
) -> tuple[int, dict[str, Any], str]:
    logdir = write_log(tmp_path / "log", rows)
    trust = write_trust(tmp_path / "trust.json")
    out = tmp_path / "out"
    code, _, _ = run(
        capsys,
        [
            "incident",
            "report",
            str(logdir),
            "--as-of",
            AS_OF,
            "--trust",
            str(trust),
            "--out",
            str(out),
            *extra,
        ],
    )
    doc = json.loads((out / "incident-report.json").read_bytes())
    validate(doc, schemas_dir(), "incident-v1.schema.json")
    return code, doc, (out / "incident-report.md").read_text(encoding="utf-8")


# --- scan -------------------------------------------------------------------------------------


def test_a_clean_log_exits_0_and_names_the_rules_not_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [*BASELINE, (at(5), AGENT, "outbound", "https://api.openai.com/v1")]
    code, doc, err = scan_doc(tmp_path, capsys, rows)
    assert code == EXIT_CLEAN
    assert doc["findings"] == [] and doc["verification"]["result"] == "ok"
    assert err.strip() == "findings: 0; log ok (verified through 2); rules not run: I1, I2, I4"


def test_a_finding_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc, _ = scan_doc(tmp_path, capsys, [*BASELINE, (at(5), AGENT, "outbound", "x.example")])
    assert code == EXIT_FINDINGS
    assert [f["rule"] for f in doc["findings"]] == ["I3"]
    assert doc["window"] == {"start": "2026-12-14T00:00:00Z", "end": None, "hours": None}


def test_signed_manifests_enable_scope_creep(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    signer = Ed25519PrivateKey.generate()
    mdir, agent = signed_manifest(tmp_path, ["lookup"], signer)
    mtrust = write_trust(tmp_path / "mtrust.json", signer)
    rows: list[Row] = [(at(5), agent, "tool_call", "lookup"), (at(6), agent, "tool_call", "shell")]
    code, doc, _ = scan_doc(
        tmp_path, capsys, rows, "--manifests", str(mdir), "--manifest-trust", str(mtrust)
    )
    assert code == EXIT_FINDINGS
    assert [(f["rule"], f["seq"]) for f in doc["findings"]] == [("I1", 2)]
    assert [m["agent_id"] for m in doc["inputs"]["manifests"]] == [agent]


def test_a_manifest_signed_by_an_untrusted_key_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mdir, agent = signed_manifest(tmp_path, ["lookup"], Ed25519PrivateKey.generate())
    mtrust = write_trust(tmp_path / "mtrust.json", Ed25519PrivateKey.generate())
    logdir = write_log(tmp_path / "log", [(at(5), agent, "tool_call", "shell")])
    args = scan_args(tmp_path, logdir, "--manifests", str(mdir), "--manifest-trust", str(mtrust))
    code, out, err = run(capsys, args)
    assert (code, out) == (EXIT_USAGE, "")
    assert "support.json: signature not verified (key_unknown)" in err


def test_the_log_key_alone_cannot_vouch_for_a_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mdir, _ = signed_manifest(tmp_path, ["lookup"], key())  # signed with the log's key
    other = write_trust(tmp_path / "mtrust.json", Ed25519PrivateKey.generate())
    logdir = write_log(tmp_path / "log", BASELINE)
    args = scan_args(tmp_path, logdir, "--manifests", str(mdir), "--manifest-trust", str(other))
    assert run(capsys, args)[0] == EXIT_USAGE


@pytest.mark.parametrize(
    "extra",
    [
        ["--manifests", "m"],
        ["--manifest-trust", "t.json"],
    ],
)
def test_manifests_and_their_trust_file_go_together(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]
) -> None:
    logdir = write_log(tmp_path / "log", BASELINE)
    code, _, err = run(capsys, scan_args(tmp_path, logdir, *extra))
    assert code == EXIT_USAGE and "go together" in err


def test_the_expectations_file_enables_i2_and_i4(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exp = write_expect(
        tmp_path / "expect.yaml",
        {AGENT: {"tools": ["lookup"], "credentials": ["env:OPENAI_API_KEY"]}},
    )
    rows: list[Row] = [
        (at(5), AGENT, "tool_call", "lookup"),
        (at(6), AGENT, "credential_read", "env:OPENAI_API_KEY"),
        (at(7), OTHER, "credential_read", "env:OPENAI_API_KEY"),
    ]
    code, doc, _ = scan_doc(tmp_path, capsys, rows, "--expect", str(exp))
    assert code == EXIT_FINDINGS
    assert [(f["rule"], f["seq"]) for f in doc["findings"]] == [("I4", 3)]
    assert [n["rule"] for n in doc["not_run"]] == ["I1"]


def test_an_expectations_file_listing_an_agent_twice_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exp = tmp_path / "expect.yaml"
    exp.write_text(
        "schema_version: '1'\nagents:\n  - agent_id: a\n  - agent_id: a\n", encoding="utf-8"
    )
    logdir = write_log(tmp_path / "log", BASELINE)
    code, _, err = run(capsys, scan_args(tmp_path, logdir, "--expect", str(exp)))
    assert code == EXIT_USAGE and "more than once" in err


@pytest.mark.parametrize("as_of", ["2026-02-30", "2026-12-1", "today"])
def test_as_of_must_be_a_calendar_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], as_of: str
) -> None:
    logdir = write_log(tmp_path / "log", BASELINE)
    args = scan_args(tmp_path, logdir)
    args[args.index("--as-of") + 1] = as_of
    code, _, err = run(capsys, args)
    assert code == EXIT_USAGE and "--as-of" in err


def test_as_of_is_required(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    logdir = write_log(tmp_path / "log", BASELINE)
    trust = write_trust(tmp_path / "trust.json")
    assert run(capsys, ["incident", "scan", str(logdir), "--trust", str(trust)])[0] == EXIT_USAGE


# --- verification (O4) ------------------------------------------------------------------------


def test_a_tampered_log_is_reported_scanned_up_to_the_failure_and_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows: list[Row] = [
        *BASELINE,
        (at(5), AGENT, "outbound", "a.example"),
        (at(6), AGENT, "outbound", "b.example"),
        (at(7), AGENT, "outbound", "c.example"),
    ]
    logdir = write_log(tmp_path / "log", rows)
    path = logdir / log.ENTRIES
    lines = path.read_bytes().splitlines(keepends=True)
    lines[2] = lines[2].replace(b"b.example", b"z.example")  # entry 3 edited
    path.write_bytes(b"".join(lines))
    code, out, _ = run(capsys, scan_args(tmp_path, logdir))
    doc = json.loads(out)
    assert code == EXIT_FINDINGS
    assert doc["verification"]["result"] == "tampered"
    assert doc["entries"] == {"total": 4, "scanned": 2, "left_out": 2}
    assert [(f["seq"], f["entry"]["checkpointed"]) for f in doc["findings"]] == [(2, False)]


def test_entries_after_the_last_checkpoint_are_not_checkpointed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    logdir = write_log(tmp_path / "log", [*BASELINE, (at(5), AGENT, "outbound", "a.example")])
    log.append(
        logdir,
        [{"agent_id": AGENT, "action": "outbound", "target": "b.example"}],
        lambda: at(6),
        limits(),
    )
    _, out, _ = run(capsys, scan_args(tmp_path, logdir))
    doc = json.loads(out)
    assert [(f["seq"], f["entry"]["checkpointed"]) for f in doc["findings"]] == [
        (2, True),
        (3, False),
    ]


# --- report (P11-A3) --------------------------------------------------------------------------


def test_the_report_covers_its_window_only_and_lists_cutoffs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cut = {
        "agent_id": AGENT,
        "operation": "cutoff_apply",
        "before_sha256": "1" * 64,
        "after_sha256": "2" * 64,
        "server": "github",
    }
    rows: list[Row] = [
        *BASELINE,
        (at(5), AGENT, "outbound", "a.example"),
        (at(60), AGENT, "file_write", ".cursor/mcp.json", cut),
        (at(2 * 3600), AGENT, "outbound", "late.example"),  # after a one-hour window
    ]
    code, doc, md = report_dir(tmp_path, capsys, rows, "--window", "1h")
    assert code == EXIT_FINDINGS
    assert doc["window"] == {
        "start": "2026-12-14T00:00:00Z",
        "end": "2026-12-14T01:00:00Z",
        "hours": 1,
    }
    assert [f["destination"] for f in doc["findings"]] == ["a.example"]
    assert [(c["seq"], c["operation"], c["file"]) for c in doc["cutoffs"]] == [
        (3, "cutoff_apply", ".cursor/mcp.json")
    ]
    assert "cutoff\\_apply on .cursor/mcp.json" in md


def test_the_report_carries_the_framing_and_every_section(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, _, md = report_dir(tmp_path, capsys, [*BASELINE, (at(5), AGENT, "outbound", "a.example")])
    for heading in (
        "## Scope",
        "## Checkpoint verification",
        "## Rules",
        "## Timeline",
        "## Affected agents",
        "## Log excerpt hashes",
        "## Cut-off actions",
    ):
        assert heading in md
    for phrase in (
        "letters dated 2026-10-27 (announced 2026-10-28) from three House Democratic ranking "
        "members, Frank Pallone, Jr. (Energy and Commerce), Zoe Lofgren (Science, Space, and "
        "Technology) and Jamie Raskin (Judiciary), to five frontier AI developers",
        "within 48 hours of discovery of an incident, and no later than 24 hours where a "
        "discovered incident appears to involve critical infrastructure",
        "--window 24h",
        "The letters are a request, not law. This report is an aid, not a filing",
    ):
        assert phrase in md
    assert "House Science Committee" not in md


def test_the_default_window_is_48_hours(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, doc, _ = report_dir(tmp_path, capsys, BASELINE)
    assert doc["window"]["hours"] == 48 and doc["window"]["end"] == "2026-12-16T00:00:00Z"


def test_a_24_hour_window_for_critical_infrastructure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc, md = report_dir(tmp_path, capsys, BASELINE, "--window", "24h")
    assert doc["window"] == {
        "start": "2026-12-14T00:00:00Z",
        "end": "2026-12-15T00:00:00Z",
        "hours": 24,
    }
    assert "2026-12-15T00:00:00Z (24 hours)" in md


@pytest.mark.parametrize("window", ["0h", "48", "721h", "-1h", "4٨h", "1.5h"])
def test_a_bad_window_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], window: str
) -> None:
    logdir = write_log(tmp_path / "log", BASELINE)
    trust = write_trust(tmp_path / "trust.json")
    args = ["incident", "report", str(logdir), "--as-of", AS_OF, "--trust", str(trust)]
    code, _, err = run(capsys, [*args, "--out", str(tmp_path / "o"), "--window", window])
    assert code == EXIT_USAGE and "--window" in err


def test_log_strings_are_escaped_in_the_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hostile = "<img src=x onerror=alert(1)>[click](https://evil.example)|`x`"
    exp = write_expect(tmp_path / "expect.yaml", {AGENT: {"tools": []}})
    _, _, md = report_dir(
        tmp_path, capsys, [(at(5), AGENT, "tool_call", hostile)], "--expect", str(exp)
    )
    assert "<img" not in md and "](https://" not in md and "|`x`" not in md
    assert (
        "&lt;img src=x onerror=alert(1)&gt;\\[click\\](https\\[:\\]//evil.example)\\|\\`x\\`" in md
    )
