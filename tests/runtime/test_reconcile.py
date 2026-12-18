"""`orthrus reconcile`: matched, static-only and shadow sets (P10-A3, ADR-0034 O1, O2)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orthrus import cli
from orthrus.errors import EXIT_CLEAN, EXIT_FINDINGS, EXIT_USAGE
from orthrus.identity.manifest import validate
from orthrus.resources import schemas_dir
from tests.sample_inventory import sample_inventory


def _finding(source: str, line: int, cls: str = "llm", provider: str = "OpenAI") -> dict:
    return {
        "file": "squid/access.log",
        "line": line,
        "source": source,
        "endpoint_class": cls,
        "endpoints": ["api.openai.com"] if cls == "llm" else ["mcp.example.net"],
        "providers": [provider],
        "contacts": 2,
    }


def _runtime(findings: list[dict], below: list[dict] | None = None) -> dict:
    return {
        "schema_version": "1",
        "tool_version": "0.10.0",
        "policy_versions": {"runtime/k6.yaml": "2026.12.15-1"},
        "rule": {"min_contacts": 2, "window_seconds": 600},
        "files": [
            {
                "file": "squid/access.log",
                "format": "squid",
                "lines": 9,
                "lines_unparsed": 0,
                "lines_too_long": 0,
                "contacts": 9,
                "timestamps": True,
            }
        ],
        "findings": findings,
        "below_threshold": below or [],
    }


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path, list[str]]:
    inv = tmp_path / "inventory.json"
    inv.write_bytes(sample_inventory().to_canonical_bytes())
    ids = sorted(a["id"] for a in json.loads(inv.read_text())["agents"])
    run = tmp_path / "runtime.json"
    doc = _runtime(
        [
            _finding("10.0.0.5", 7),
            _finding("fd00::1", 3, "mcp", "Example"),
            _finding("10.0.0.9", 1),
        ],
        below=[_finding("10.0.0.77", 4)],
    )
    validate(doc, schemas_dir(), "runtime-v1.schema.json")
    run.write_text(json.dumps(doc))
    return inv, run, ids


def _map(tmp_path: Path, entries: list[tuple[str, list[str]]]) -> Path:
    path = tmp_path / "sources.yaml"
    lines = ['schema_version: "1"', "sources:"]
    for source, agents in entries:
        lines.append(f'  - source: "{source}"')
        lines.append("    agents: [" + ", ".join(f'"{a}"' for a in agents) + "]")
    path.write_text("\n".join(lines) + "\n")
    return path


def _run(args: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, dict | None, str]:
    code = cli.main(args)
    cap = capsys.readouterr()
    doc = json.loads(cap.out) if cap.out.strip() else None
    if doc is not None:
        validate(doc, schemas_dir(), "reconcile-v1.schema.json")
    return code, doc, cap.err


def test_without_a_map_every_source_is_shadow_and_every_agent_static_only(inputs, capsys) -> None:
    inv, run, ids = inputs
    code, doc, _ = _run(["reconcile", str(inv), str(run)], capsys)
    assert code == EXIT_FINDINGS
    assert doc is not None and doc["map_given"] is False and doc["inputs"]["map_sha256"] is None
    assert doc["matched"] == []
    assert [a["agent"] for a in doc["static_only"]] == ids
    assert [s["source"] for s in doc["shadow"]] == ["10.0.0.5", "10.0.0.9", "fd00::1"]


def test_shadow_agents_carry_their_findings_as_evidence(inputs, capsys) -> None:
    inv, run, _ = inputs
    _, doc, _ = _run(["reconcile", str(inv), str(run)], capsys)
    assert doc is not None
    by_source = {s["source"]: s for s in doc["shadow"]}
    assert by_source["fd00::1"]["evidence"] == [_finding("fd00::1", 3, "mcp", "Example")]
    assert by_source["fd00::1"]["endpoint_classes"] == ["mcp"]
    assert by_source["fd00::1"]["providers"] == ["Example"]


def test_below_threshold_groups_take_no_part(inputs, capsys) -> None:
    inv, run, _ = inputs
    _, doc, _ = _run(["reconcile", str(inv), str(run)], capsys)
    assert doc is not None
    assert "10.0.0.77" not in {s["source"] for s in doc["shadow"]}


def test_a_mapped_source_matches_its_agent(inputs, tmp_path, capsys) -> None:
    inv, run, ids = inputs
    path = _map(tmp_path, [("10.0.0.5", [ids[0]])])
    code, doc, _ = _run(["reconcile", str(inv), str(run), "--map", str(path)], capsys)
    assert code == EXIT_FINDINGS  # two sources are still unmapped
    assert doc is not None and doc["map_given"] is True
    assert [(m["agent"], m["sources"]) for m in doc["matched"]] == [(ids[0], ["10.0.0.5"])]
    assert doc["matched"][0]["evidence"] == [_finding("10.0.0.5", 7)]
    assert ids[0] not in {a["agent"] for a in doc["static_only"]}
    assert "10.0.0.5" not in {s["source"] for s in doc["shadow"]}


def test_map_sources_are_normalised_like_runtime_sources(inputs, tmp_path, capsys) -> None:
    inv, run, ids = inputs
    path = _map(
        tmp_path,
        [("[FD00:0::1]:443", [ids[1]]), ("10.0.0.5", [ids[0]]), ("10.0.0.9:8080", [ids[0]])],
    )
    code, doc, _ = _run(["reconcile", str(inv), str(run), "--map", str(path)], capsys)
    assert code == EXIT_CLEAN
    assert doc is not None and doc["shadow"] == []
    assert {m["agent"]: m["sources"] for m in doc["matched"]} == {
        ids[0]: ["10.0.0.5", "10.0.0.9"],
        ids[1]: ["fd00::1"],
    }


def test_a_map_naming_an_unknown_agent_is_refused(inputs, tmp_path, capsys) -> None:
    inv, run, _ = inputs
    path = _map(tmp_path, [("10.0.0.5", ["urn:orthrus:agent:ghost:0123456789abcdef"])])
    code, doc, err = _run(["reconcile", str(inv), str(run), "--map", str(path)], capsys)
    assert (code, doc) == (EXIT_USAGE, None)
    assert "not in the inventory" in err


def test_two_map_entries_for_one_source_are_refused(inputs, tmp_path, capsys) -> None:
    inv, run, ids = inputs
    path = _map(tmp_path, [("fd00::1", [ids[0]]), ("[fd00:0::1]", [ids[1]])])
    code, doc, err = _run(["reconcile", str(inv), str(run), "--map", str(path)], capsys)
    assert (code, doc) == (EXIT_USAGE, None)
    assert "more than once" in err


def test_a_map_that_breaks_the_schema_is_refused(inputs, tmp_path, capsys) -> None:
    inv, run, _ = inputs
    path = tmp_path / "bad.yaml"
    path.write_text('schema_version: "1"\nsources:\n  - source: "10.0.0.5"\n    agents: ["x"]\n')
    code, doc, err = _run(["reconcile", str(inv), str(run), "--map", str(path)], capsys)
    assert (code, doc) == (EXIT_USAGE, None)
    assert "reconcile-map-v1" in err


def test_a_runtime_file_that_breaks_the_schema_is_refused(inputs, tmp_path, capsys) -> None:
    inv, _, _ = inputs
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema_version": "1", "findings": []}))
    code, doc, err = _run(["reconcile", str(inv), str(bad)], capsys)
    assert (code, doc) == (EXIT_USAGE, None)
    assert "runtime-v1" in err


def test_output_is_byte_identical_and_records_input_hashes(inputs, tmp_path, capsys) -> None:
    import hashlib

    inv, run, ids = inputs
    path = _map(tmp_path, [("10.0.0.9", [ids[1], ids[0]])])
    outs = []
    for name in ("a.json", "b.json"):
        cli.main(
            ["reconcile", str(inv), str(run), "--map", str(path), "--out", str(tmp_path / name)]
        )
        outs.append((tmp_path / name).read_bytes())
    assert outs[0] == outs[1]
    doc = json.loads(outs[0])
    assert doc["inputs"]["map_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert doc["inputs"]["runtime_sha256"] == hashlib.sha256(run.read_bytes()).hexdigest()
    assert [m["agent"] for m in doc["matched"]] == sorted([ids[1], ids[0]])
