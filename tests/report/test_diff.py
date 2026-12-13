"""``orthrus diff`` (ADR-0024 O4, O5): changes, permissions, determinism, hostile inputs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orthrus.cli import main
from orthrus.errors import LimitExceeded, OrthrusError, ParseError
from orthrus.report.diff import diff, diff_bytes, read_inventory, render_diff_markdown
from orthrus.report.outputs import validate_diff
from orthrus.safety.limits import BOOTSTRAP
from tests.conftest import REPO
from tests.report.fixtures import diff_pair

SCHEMA = REPO / "schemas" / "inventory-v1.schema.json"


def _d() -> dict:
    old, new = diff_pair()
    return diff(old.to_dict(), new.to_dict())


def _write(tmp_path: Path) -> tuple[Path, Path]:
    old, new = diff_pair()
    a, b = tmp_path / "old.json", tmp_path / "new.json"
    a.write_bytes(old.to_canonical_bytes())
    b.write_bytes(new.to_canonical_bytes())
    return a, b


def test_added_removed_and_changed() -> None:
    d = _d()
    validate_diff(d)
    assert [x["name"] for x in d["added"]] == ["nightly"]
    assert [x["name"] for x in d["removed"]] == ["worker"]
    fields = {c["name"]: c["fields"] for c in d["changed"]}
    assert fields == {"filesystem": ["tools"], "triage": ["locations"]}
    assert d["summary"] == {"added": 1, "removed": 1, "changed": 2, "permission_changes": 2}


def test_permission_changes_are_tuples_added_and_removed() -> None:
    fs = next(c for c in _d()["changed"] if c["name"] == "filesystem")
    assert fs["permissions"] == {
        "added": [
            {
                "tool": "delete_file",
                "source": "mcp_server",
                "class": "fs_write",
                "evidence": "possible",
            }
        ],
        "removed": [
            {"tool": "write_file", "source": "mcp_server", "class": "exec", "evidence": "possible"}
        ],
    }
    triage = next(c for c in _d()["changed"] if c["name"] == "triage")
    assert triage["permissions"] == {"added": [], "removed": []}


def test_policy_and_context_changes() -> None:
    d = _d()
    assert d["policy_changes"] == [
        {"path": "limits.yaml", "old": "2026.12.06-1", "new": "2026.12.13-1"}
    ]
    assert (d["old"]["as_of"], d["new"]["as_of"]) == ("2026-12-06", "2026-12-13")


def test_identical_inventories_have_an_empty_diff() -> None:
    old, _ = diff_pair()
    d = diff(old.to_dict(), old.to_dict())
    assert d["added"] == d["removed"] == d["changed"] == d["policy_changes"] == []


def test_diff_is_symmetric_in_added_and_removed() -> None:
    old, new = diff_pair()
    fwd, back = diff(old.to_dict(), new.to_dict()), diff(new.to_dict(), old.to_dict())
    assert fwd["added"] == back["removed"] and fwd["removed"] == back["added"]


def test_cli_json_and_markdown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a, b = _write(tmp_path)
    assert main(["diff", str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert out.encode() == diff_bytes(_d()) + b"\n"
    target = tmp_path / "d.md"
    assert main(["diff", str(a), str(b), "--format", "md", "--out", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == render_diff_markdown(_d())
    assert main(["diff", str(a), str(b), "--format", "xml"]) == 2


def test_markdown_names_each_change() -> None:
    md = render_diff_markdown(_d())
    assert "Added: 1. Removed: 1. Changed: 2. Permission changes: 2." in md
    assert (
        "- Permission added: fs\\_write (possible) on tool delete\\_file \\[mcp\\_server\\]" in md
    )
    assert "- limits.yaml: 2026.12.06-1 to 2026.12.13-1" in md


def test_an_oversized_inventory_hits_the_size_limit(tmp_path: Path) -> None:
    a, _ = _write(tmp_path)
    a.write_bytes(a.read_bytes() + b" " * (BOOTSTRAP.max_file_bytes + 1))
    with pytest.raises(LimitExceeded, match="max_file_bytes"):
        read_inventory(a, BOOTSTRAP, SCHEMA)


def test_deep_or_duplicate_json_is_refused(tmp_path: Path) -> None:
    p = tmp_path / "x.json"
    p.write_text("[" * (BOOTSTRAP.max_json_depth + 1) + "]" * (BOOTSTRAP.max_json_depth + 1))
    with pytest.raises(LimitExceeded, match="max_json_depth"):
        read_inventory(p, BOOTSTRAP, SCHEMA)
    p.write_text('{"agents": [], "agents": []}')
    with pytest.raises(ParseError, match="duplicate"):
        read_inventory(p, BOOTSTRAP, SCHEMA)


def test_a_document_that_is_not_an_inventory_is_refused(tmp_path: Path) -> None:
    a, b = _write(tmp_path)
    doc = json.loads(a.read_text(encoding="utf-8"))
    doc["agents"][0]["kind"] = "toaster"
    a.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(OrthrusError, match="schema"):
        read_inventory(a, BOOTSTRAP, SCHEMA)
    assert main(["diff", str(a), str(b)]) == 2
    assert main(["diff", str(tmp_path / "missing.json"), str(b)]) == 2
