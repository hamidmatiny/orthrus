"""Runtime outputs are byte-identical: twice in process and once in a fresh process (§0.7).

Covers `runtime ingest`, `reconcile` and `probe wellknown` (ADR-0033 O6, ADR-0034 O2, O4).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from orthrus import cli, clock
from tests.conftest import REPO
from tests.http_fixture import fixture_server
from tests.runtime.test_wellknown import CARD_PATH, card
from tests.sample_inventory import sample_inventory

SQUID = (
    "1797363600.100     12 10.0.0.5 TCP_TUNNEL/200 4100 CONNECT api.openai.com:443 - "
    "HIER_DIRECT/203.0.113.7 -\n"
    "1797363605.200     15 10.0.0.5 TCP_TUNNEL/200 3900 CONNECT api.anthropic.com:443 - "
    "HIER_DIRECT/203.0.113.8 -\n"
    "1797363606.300     11 10.0.0.9 TCP_TUNNEL/200 3900 CONNECT api.openai.com:443 - "
    "HIER_DIRECT/203.0.113.7 -\n"
)


def _fresh(args: list[str]) -> bytes:
    """`orthrus <args>` in a new interpreter with another hash seed; returns its stdout."""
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
    return out.stdout


def _in_process(args: list[str], capsys: pytest.CaptureFixture[str]) -> bytes:
    cli.main(args)
    return capsys.readouterr().out.encode("utf-8")


def _same(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    first, second = _in_process(args, capsys), _in_process(args, capsys)
    fresh = _fresh(args)
    assert json.loads(first)  # a real document, not an empty output
    digests = {hashlib.sha256(x).hexdigest() for x in (first, second, fresh)}
    assert len(digests) == 1


@pytest.fixture
def logs(tmp_path: Path) -> tuple[Path, Path]:
    (tmp_path / "squid").mkdir()
    (tmp_path / "squid" / "access.log").write_text(SQUID)
    allow = tmp_path / "allow.yaml"
    allow.write_text('schema_version: "1"\nfiles:\n  - squid/access.log\n')
    return tmp_path, allow


def test_runtime_ingest_output_is_byte_identical(logs, capsys) -> None:
    root, allow = logs
    _same(
        ["runtime", "ingest", "squid/access.log", "--root", str(root), "--allow", str(allow)],
        capsys,
    )


def test_reconcile_output_is_byte_identical(logs, tmp_path, capsys) -> None:
    root, allow = logs
    run = tmp_path / "runtime.json"
    cli.main(["runtime", "ingest", "squid/access.log", "--root", str(root), "--allow", str(allow),
              "--out", str(run)])  # fmt: skip
    inv = tmp_path / "inventory.json"
    inv.write_bytes(sample_inventory().to_canonical_bytes())
    first_id = json.loads(inv.read_text())["agents"][0]["id"]
    source_map = tmp_path / "sources.yaml"
    source_map.write_text(
        f'schema_version: "1"\nsources:\n  - source: "10.0.0.5"\n    agents: ["{first_id}"]\n'
    )
    _same(["reconcile", str(inv), str(run), "--map", str(source_map)], capsys)


def test_probe_output_is_byte_identical(tmp_path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(clock, "sleep", lambda _s: None)
    with fixture_server() as fx:
        fx.route(CARD_PATH, body=json.dumps(card()).encode())
        allow = tmp_path / "allow.yaml"
        allow.write_text(f'schema_version: "1"\nhosts:\n  - "{fx.origin}"\n')
        _same(["probe", "wellknown", "--allow", str(allow)], capsys)
