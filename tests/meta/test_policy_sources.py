"""Policy-as-data rules that span files (§0.6, §0.8)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from orthrus.safety.limits import Limits
from tests.conftest import REPO

POLICY = REPO / "policy"


def test_every_policy_schema_requires_source_on_entries() -> None:
    schemas = sorted((POLICY / "schema").glob("*.schema.json"))
    assert schemas
    for path in schemas:
        schema = json.loads(path.read_text(encoding="utf-8"))
        items = schema["properties"]["entries"]["items"]
        assert "source" in items["required"], path.name


def pairing_problems(policy: Path) -> tuple[list[str], list[str]]:
    """Return (schemas missing for policy files, schemas with no policy file)."""
    files = sorted(
        p.relative_to(policy).as_posix()
        for p in policy.rglob("*.y*ml")
        if p.relative_to(policy).parts[0] != "schema"
    )
    expected = {f.rsplit(".", 1)[0].replace("/", ".") + ".schema.json" for f in files}
    actual = {p.name for p in (policy / "schema").glob("*.schema.json")}
    missing = sorted(expected - actual)
    orphans = sorted(actual - expected)
    return missing, orphans


def test_every_policy_file_has_a_schema_and_vice_versa() -> None:
    assert pairing_problems(POLICY) == ([], [])


def _tree(tmp_path: Path, files: list[str]) -> Path:
    for name in files:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x", encoding="utf-8")
    return tmp_path


def test_pairing_detects_policy_file_without_schema(tmp_path: Path) -> None:
    """Direction 1 of 2 (M36)."""
    root = _tree(tmp_path, ["surfaces/a.yaml", "schema/x.schema.json"])
    assert pairing_problems(root)[0] == ["surfaces.a.schema.json"]


def test_pairing_detects_schema_without_policy_file(tmp_path: Path) -> None:
    """Direction 2 of 2 (M37)."""
    root = _tree(tmp_path, ["a.yaml", "schema/a.schema.json", "schema/orphan.schema.json"])
    assert pairing_problems(root) == ([], ["orphan.schema.json"])


def test_adr_sources_refer_to_existing_adrs() -> None:
    adrs = {p.name[:4] for p in (REPO / "docs" / "adr").glob("[0-9][0-9][0-9][0-9]-*.md")}
    for path in sorted(POLICY.rglob("*.y*ml")):
        for number in re.findall(r"ADR-(\d{4})", path.read_text(encoding="utf-8")):
            assert number in adrs, f"{path.name} cites ADR-{number}, which does not exist"


def test_every_limit_has_a_boundary_test() -> None:
    tests = "".join(
        p.read_text(encoding="utf-8") for p in sorted((REPO / "tests" / "security").glob("*.py"))
    )
    untested = [name for name in Limits.field_names() if f"{name}=" not in tests]
    assert untested == []
