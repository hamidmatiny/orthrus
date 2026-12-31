"""Policy loading is fail-closed (BUILD_PROMPT §0.6, ADR-0006)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from orthrus.errors import PolicyError
from orthrus.policy.loader import _validate_schema, check_envelope, load_policy, schema_path_for
from orthrus.safety.limits import BOOTSTRAP, load_yaml
from tests.conftest import REPO

LIMITS = "limits.yaml"


@pytest.fixture
def policy_dir(tmp_path: Path) -> Path:
    dest = tmp_path / "policy"
    shutil.copytree(REPO / "policy", dest)
    return dest


def _edit(policy_dir: Path, old: str, new: str, count: int = 1) -> None:
    path = policy_dir / LIMITS
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def test_bundled_policy_loads_and_yields_limits(policy_dir: Path) -> None:
    policy = load_policy(policy_dir)
    surfaces = {
        f"surfaces/{n}.yaml"
        for n in (
            "agent_clis",
            "ci",
            "frameworks",
            "iac",
            "k8s",
            "mcp_clients",
            "mcp_references",
            "raw_sdks",
            "scope",
        )
    }
    names = ("hitl", "permission_taxonomy", "playbook_actions", "weights")
    risk = {f"risk/{n}.yaml" for n in names}
    runtime = {"endpoints/llm_api.yaml", "endpoints/mcp_remote.yaml", "runtime/k6.yaml"}
    runtime |= {"wellknown/paths.yaml", "wellknown/probe.yaml"}
    incident = {"incident/rules.yaml"}
    assert set(policy.versions()) == {LIMITS} | surfaces | risk | runtime | incident
    assert policy.limits().max_json_depth == 64


def test_entry_without_source_is_rejected(policy_dir: Path) -> None:
    _edit(policy_dir, "    unit: bytes\n    source: {adr: ADR-0005}\n", "    unit: bytes\n")
    with pytest.raises(PolicyError, match="source"):
        load_policy(policy_dir)


def test_schema_alone_rejects_entry_without_source() -> None:
    """Guard 1 of 2 (M23): the per-file JSON Schema, without the envelope check."""
    data = load_yaml((REPO / "policy" / LIMITS).read_bytes(), BOOTSTRAP)
    del data["entries"][0]["source"]
    with pytest.raises(PolicyError, match="schema violation at entries/0: 'source' is a required"):
        _validate_schema(data, schema_path_for(REPO / "policy", LIMITS), LIMITS)


def test_entry_without_source_rejected_even_if_schema_allows_it() -> None:
    """Guard 2 of 2 (M22): the generic envelope check, with no schema involved."""
    data = {"policy_version": "2026.12.06-1", "entries": [{"id": "x", "value": 1}]}
    with pytest.raises(PolicyError, match="has no source"):
        check_envelope(data, "custom.yaml")


@pytest.mark.parametrize(
    "source",
    [
        {"url": "http://insecure.example", "accessed": "2026-12-06"},
        {"url": "https://example.org"},
        {"url": "https://example.org", "accessed": "06/12/2026"},
        {"adr": "0005"},
        {"adr": "ADR-0005", "url": "https://example.org"},
        "ADR-0005",
    ],
)
def test_malformed_sources_rejected(source: object) -> None:
    data = {"policy_version": "2026.12.06-1", "entries": [{"id": "x", "source": source}]}
    with pytest.raises(PolicyError):
        check_envelope(data, "custom.yaml")


def test_value_with_wrong_type_rejected_by_schema(policy_dir: Path) -> None:
    _edit(policy_dir, "value: 64\n", 'value: "64"\n')
    with pytest.raises(PolicyError, match="schema violation"):
        load_policy(policy_dir)


def test_missing_limit_entry_rejected(policy_dir: Path) -> None:
    text = (policy_dir / LIMITS).read_text(encoding="utf-8")
    start = text.index("  - id: max_log_line_bytes")
    (policy_dir / LIMITS).write_text(text[:start], encoding="utf-8")
    with pytest.raises(PolicyError, match="missing"):
        load_policy(policy_dir)


def test_duplicate_entry_id_rejected(policy_dir: Path) -> None:
    _edit(policy_dir, "id: max_file_count", "id: max_file_bytes")
    with pytest.raises(PolicyError, match="duplicate"):
        load_policy(policy_dir)


def test_policy_file_without_schema_rejected(policy_dir: Path) -> None:
    (policy_dir / "surfaces").mkdir(exist_ok=True)
    (policy_dir / "surfaces" / "extra.yaml").write_text(
        'policy_version: "2026.12.06-1"\nentries:\n  - id: a\n    source: {adr: ADR-0005}\n',
        encoding="utf-8",
    )
    with pytest.raises(PolicyError, match="no schema"):
        load_policy(policy_dir)


def test_yaml_aliases_not_allowed_in_policy(policy_dir: Path) -> None:
    _edit(policy_dir, "source: {adr: ADR-0005}", "source: &s {adr: ADR-0005}")
    _edit(policy_dir, "    source: {adr: ADR-0005}\n", "    source: *s\n")
    with pytest.raises(PolicyError, match="max_yaml_aliases"):
        load_policy(policy_dir)


def test_bad_version_rejected_by_envelope_check() -> None:
    data = {"policy_version": "latest", "entries": [{"id": "x", "source": {"adr": "ADR-0005"}}]}
    with pytest.raises(PolicyError, match="policy_version"):
        check_envelope(data, "custom.yaml")


def test_missing_policy_dir_rejected(tmp_path: Path) -> None:
    with pytest.raises(PolicyError, match="not found"):
        load_policy(tmp_path / "nope")


def test_invalid_schema_document_rejected(policy_dir: Path) -> None:
    (policy_dir / "schema" / "limits.schema.json").write_text('{"type": 5}', encoding="utf-8")
    with pytest.raises(PolicyError, match="not a valid JSON Schema"):
        load_policy(policy_dir)


def test_schema_path_convention(tmp_path: Path) -> None:
    assert schema_path_for(tmp_path, "surfaces/mcp_clients.yaml") == (
        tmp_path / "schema" / "surfaces.mcp_clients.schema.json"
    )
    assert schema_path_for(tmp_path, "limits.yaml") == tmp_path / "schema" / "limits.schema.json"
