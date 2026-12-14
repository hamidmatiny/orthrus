"""`orthrus log init | append | checkpoint | verify | export` (ADR-0028 O3)."""

from __future__ import annotations

import datetime as dt
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from orthrus import cli, clock
from orthrus.errors import EXIT_CLEAN, EXIT_FINDINGS, EXIT_USAGE
from tests.conftest import REPO

RECORDS = (
    b'{"agent_id":"a1","action":"tool_call","target":"search","attrs":{"q":"x"}}\n'
    b'{"agent_id":"a1","action":"outbound","target":"https://api.example.com"}\n'
    b"\n"
    b'{"agent_id":"a1","action":"credential_read","target":"env:OPENAI_API_KEY"}\n'
)


class _Stdin:
    def __init__(self, data: bytes) -> None:
        self.buffer = io.BytesIO(data)


@pytest.fixture
def setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Path:
    monkeypatch.setattr(clock, "now_utc", lambda: dt.datetime(2026, 12, 14, 9, tzinfo=dt.UTC))
    keys = tmp_path / "keys"
    keys.mkdir()
    keygen = ["manifest", "keygen", "--private", str(keys / "k.pem"),
              "--trust-out", str(keys / "trust.json"), "--not-after", "2027-12-31"]  # fmt: skip
    assert cli.main(keygen) == EXIT_CLEAN
    assert cli.main(["log", "init", str(tmp_path / "log"), "--log-id", "example.org/a"]) == 0
    monkeypatch.setattr(sys, "stdin", _Stdin(RECORDS))
    code = cli.main(["log", "append", str(tmp_path / "log"), "--key", str(keys / "k.pem"),
                     "--every", "2"])  # fmt: skip
    assert code == EXIT_CLEAN
    assert "appended 3; checkpoints 1" in capsys.readouterr().err
    return tmp_path


def test_append_from_stdin_then_verify(setup: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert len((setup / "log" / "checkpoints.jsonl").read_text().splitlines()) == 1
    assert cli.main(["log", "checkpoint", str(setup / "log"), "--key",
                     str(setup / "keys" / "k.pem")]) == 0  # fmt: skip
    trust = str(setup / "keys" / "trust.json")
    assert cli.main(["log", "verify", str(setup / "log"), "--trust", trust]) == EXIT_CLEAN
    out = capsys.readouterr()
    result = json.loads(out.out)
    assert (result["entries"], result["checkpoints"], result["verified_through"]) == (3, 2, 3)
    assert "ok (verified through 3)" in out.err
    entries = (setup / "log" / "entries.jsonl").read_text().splitlines()
    assert json.loads(entries[0])["ts"] == "2026-12-14T09:00:00Z"


def test_verify_exits_one_on_tampering(setup: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = setup / "log" / "entries.jsonl"
    path.write_text(path.read_text().replace('"search"', '"swapped"'))
    trust = str(setup / "keys" / "trust.json")
    assert cli.main(["log", "verify", str(setup / "log"), "--trust", trust]) == EXIT_FINDINGS
    assert "tampered: edit at 1" in capsys.readouterr().err


def test_a_bad_record_is_a_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["log", "init", str(tmp_path / "log"), "--log-id", "x"])
    monkeypatch.setattr(sys, "stdin", _Stdin(b'{"agent_id":"a","action":"nope","target":"t"}\n'))
    assert cli.main(["log", "append", str(tmp_path / "log")]) == EXIT_USAGE
    assert "record 1" in capsys.readouterr().err
    assert cli.main(["log", "append", str(tmp_path / "log"), "--every", "-1"]) == EXIT_USAGE


# ---------------------------------------------------------------- docs/tlog-format.md (P8-A4)
def standalone_verifier() -> str:
    text = (REPO / "docs" / "tlog-format.md").read_text(encoding="utf-8")
    block = text.split("<!-- standalone-verifier -->\n```python\n", 1)[1]
    return block.split("```", 1)[0]


def test_the_documented_verifier_uses_only_stdlib_and_cryptography() -> None:
    imports = [
        x.split()[1]
        for x in standalone_verifier().splitlines()
        if x.startswith(("import ", "from "))
    ]
    assert {i.split(".")[0] for i in imports} <= {
        "base64",
        "hashlib",
        "json",
        "sys",
        "pathlib",
        "cryptography",
    }


def test_the_documented_verifier_checks_an_export(setup: Path) -> None:
    script = setup / "verify_tlog.py"
    script.write_text(standalone_verifier(), encoding="utf-8")
    assert cli.main(["log", "export", str(setup / "log"), "--out", str(setup / "exp"),
                     "--trust", str(setup / "keys" / "trust.json")]) == 0  # fmt: skip

    def run() -> tuple[int, str]:
        proc = subprocess.run(
            [sys.executable, "-I", str(script), str(setup / "exp")],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        return proc.returncode, proc.stdout.strip()

    assert run() == (0, "ok")
    path = setup / "exp" / "entries.jsonl"
    original = path.read_text()
    path.write_text(original.replace('"search"', '"swapped"'))
    assert run() == (1, "prev mismatch at 2")
    path.write_text(original)
    cps = setup / "exp" / "checkpoints.jsonl"
    cp = json.loads(cps.read_text())
    cp["head"] = "0" * 64
    cps.write_text(json.dumps(cp) + "\n")
    assert run() == (1, "bad signature at 2")
