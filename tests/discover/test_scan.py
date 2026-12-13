"""orthrus scan end to end (P3-A4): routing, scope, schema-valid inventory, S7 determinism."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from orthrus.cli import main
from orthrus.discover.static.scan import build_inventory, scan, validate_inventory
from orthrus.errors import OrthrusError
from tests.conftest import REPO
from tests.discover.helpers import policy, write_tree

AGENT_PY = "from agents import Agent\nsupport = Agent(name='support', tools=[lookup])\n"
SECRET = "ghp_S1CANARYdoNotEmit0123456789"
TREE = {
    "app/agent.py": AGENT_PY,
    "tests/test_agent.py": AGENT_PY,
    "app/agent_test.py": AGENT_PY,
    "node_modules/pkg/agent.py": AGENT_PY,
    "vendor/x/agent.py": AGENT_PY,
    "app/broken.py": "def (:\n",
    "svc/a.ts": "import { Agent } from '@openai/agents';\nconst t = new Agent({ name: 't', tools: [s] });\n",
    ".cursor/mcp.json": '{"mcpServers": {"gh": {"command": "npx", "env": {"GITHUB_TOKEN": "'
    + SECRET
    + '"}}}}',
    ".github/workflows/r.yml": "on: push\njobs:\n  r:\n    steps:\n      - uses: anthropics/claude-code-action@v1\n",
    "k8s/d.yaml": "kind: Deployment\nmetadata:\n  name: support\nspec:\n  template:\n    spec:\n      containers: [{name: a, image: i, command: [python, app/agent.py]}]\n",
    "k8s/bad.yaml": "a: [\n",
    "infra/main.tf": 'resource "aws_bedrockagent_agent" "h" {\n  agent_name = "h"\n}\n',
}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    return write_tree(tmp_path / "repo", TREE)


def test_scan_routes_every_surface_and_applies_scope(tree: Path) -> None:
    result = scan(tree, policy())
    assert [(f.kind, f.file, f.declared_name) for f in result.findings] == [
        ("mcp_server_config", ".cursor/mcp.json", "gh"),
        ("ci_agent", ".github/workflows/r.yml", "r/0"),
        ("framework_agent", "app/agent.py", "support"),
        ("managed_cloud_agent", "infra/main.tf", "aws_bedrockagent_agent.h"),
        ("k8s_workload", "k8s/d.yaml", "support"),
        ("framework_agent", "svc/a.ts", "t"),
    ]
    assert [r for r, _ in result.skipped] == ["app/broken.py", "k8s/bad.yaml"]


def test_inventory_is_schema_valid_and_secret_free(tree: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert (
        main(
            [
                "scan",
                str(tree),
                "--out",
                str(out),
                "--as-of",
                "2026-12-06",
                "--policy",
                str(REPO / "policy"),
            ]
        )
        == 0
    )
    raw = (out / "inventory.json").read_bytes()
    doc = json.loads(raw)
    validate_inventory(doc, REPO / "schemas" / "inventory-v1.schema.json")
    assert SECRET.encode() not in raw
    assert doc["as_of"] == "2026-12-06"
    assert set(doc["policy_versions"]) >= {"limits.yaml", "surfaces/frameworks.yaml"}
    assert len(doc["agents"]) == 6


def test_ids_independent_of_checkout_location(tmp_path: Path) -> None:
    a = write_tree(tmp_path / "one", {"app/agent.py": AGENT_PY})
    b = write_tree(tmp_path / "two" / "deeper", {"app/agent.py": AGENT_PY})
    ids = [
        build_inventory(scan(r, policy()), policy(), "local", "2026-12-06").agents[0].id
        for r in (a, b)
    ]
    assert ids[0] == ids[1]
    other = build_inventory(scan(a, policy()), policy(), "org/repo", "2026-12-06").agents[0].id
    assert other != ids[0]


def test_same_id_records_merge_locations(tmp_path: Path) -> None:
    root = write_tree(
        tmp_path / "r", {"app/agent.py": AGENT_PY + "support = Agent(name='support', tools=[x])\n"}
    )
    (agent,) = build_inventory(scan(root, policy()), policy(), "local", "2026-12-06").agents
    assert [loc.line_start for loc in agent.locations] == [2, 3]


def test_bad_as_of_is_usage_error(tree: Path, tmp_path: Path) -> None:
    assert main(["scan", str(tree), "--out", str(tmp_path / "o"), "--as-of", "2026-13-01"]) == 2


def test_missing_root_is_usage_error(tmp_path: Path) -> None:
    assert (
        main(
            ["scan", str(tmp_path / "nope"), "--out", str(tmp_path / "o"), "--as-of", "2026-12-06"]
        )
        == 2
    )


def test_schema_violation_refused() -> None:
    with pytest.raises(OrthrusError, match="fails its schema"):
        validate_inventory({"agents": "x"}, REPO / "schemas" / "inventory-v1.schema.json")


def _digest(tree: Path, out: Path) -> str:
    assert (
        main(
            [
                "scan",
                str(tree),
                "--out",
                str(out),
                "--as-of",
                "2026-12-06",
                "--policy",
                str(REPO / "policy"),
            ]
        )
        == 0
    )
    return hashlib.sha256((out / "inventory.json").read_bytes()).hexdigest()


def test_s7_determinism_twice_and_fresh_process(tree: Path, tmp_path: Path) -> None:
    first = _digest(tree, tmp_path / "o1")
    second = _digest(tree, tmp_path / "o2")
    code = (
        "import sys; from orthrus.cli import main; "
        f"sys.exit(main(['scan', {str(tree)!r}, '--out', {str(tmp_path / 'o3')!r}, "
        f"'--as-of', '2026-12-06', '--policy', {str(REPO / 'policy')!r}]))"
    )
    subprocess.run(
        [sys.executable, "-c", code], check=True, env={"PYTHONHASHSEED": "123", "PATH": ""}
    )
    third = hashlib.sha256((tmp_path / "o3" / "inventory.json").read_bytes()).hexdigest()
    assert first == second == third


def test_s1_parse_errors_skip_with_fixed_reasons(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = write_tree(
        tmp_path / "r",
        {
            ".github/workflows/bad.yml": f"on: push\njobs:\n  a: [{SECRET}\n",
            ".cursor/mcp.json": '{"mcpServers": {"a": {"env": {"K": "' + SECRET + '"}}',
            "k8s/bad.yaml": f"a: [{SECRET}\n",
            "infra/bad.tf": f'resource "x" "{SECRET}" {{\n',
            "app/x.py": f"KEY = '{SECRET}'\ndef (:\n",
            "app/agent.py": AGENT_PY,
        },
    )
    out = tmp_path / "out"
    assert main(["scan", str(root), "--out", str(out), "--as-of", "2026-12-06"]) == 0
    result = scan(root, policy())
    assert result.skipped == [
        (".cursor/mcp.json", "unparseable: ParseError"),
        (".github/workflows/bad.yml", "unparseable: ParseError"),
        ("app/x.py", "unparseable: SyntaxError"),
        ("infra/bad.tf", "unparseable: ParseError"),
        ("k8s/bad.yaml", "unparseable: ParseError"),
    ]
    captured = capsys.readouterr()
    assert SECRET not in repr(result) + captured.out + captured.err
    assert SECRET.encode() not in (out / "inventory.json").read_bytes()


BOMB = "a: &a [x, x, x, x, x, x, x, x, x, x]\n" + "".join(
    f"{c}: &{c} [{', '.join(['*' + p] * 10)}]\n" for p, c in zip("abcdef", "bcdefg", strict=True)
)


@pytest.mark.parametrize(
    ("rel", "text", "limit"),
    [
        ("k8s/bomb.yaml", BOMB, "max_yaml_expanded_nodes"),
        (".github/workflows/bomb.yml", BOMB, "max_yaml_expanded_nodes"),
        (
            ".kiro/settings/mcp.json",
            '{"mcpServers": {"a": ' + "[" * 80 + "]" * 80 + "}}",
            "max_json_depth",
        ),
    ],
)
def test_s5_parse_limit_stops_scan_with_exit_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], rel: str, text: str, limit: str
) -> None:
    root = write_tree(tmp_path / "r", {rel: text, "app/agent.py": AGENT_PY})
    out = tmp_path / "out"
    assert main(["scan", str(root), "--out", str(out), "--as-of", "2026-12-06"]) == 3
    err = capsys.readouterr().err
    assert f"safety limit {limit} exceeded: in {rel}" in err
    assert not (out / "inventory.json").exists()


@pytest.mark.parametrize(
    ("rel", "text", "limit"),
    [
        ("k8s/bomb.yaml", BOMB, "max_yaml_expanded_nodes"),
        (
            ".kiro/settings/mcp.json",
            '{"mcpServers": {"a": ' + "[" * 80 + "]" * 80 + "}}",
            "max_json_depth",
        ),
    ],
)
def test_s5_continue_on_limit_skips_file_writes_inventory_and_still_exits_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], rel: str, text: str, limit: str
) -> None:
    """ADR-0011: opt-in; the file is listed with a fixed reason, the rest is scanned, exit 3."""
    root = write_tree(tmp_path / "r", {rel: text, "app/agent.py": AGENT_PY})
    out = tmp_path / "out"
    argv = ["scan", str(root), "--out", str(out), "--as-of", "2026-12-06", "--continue-on-limit"]
    assert main(argv) == 3
    captured = capsys.readouterr()
    assert "1 file(s) skipped by safety limits" in captured.err
    assert captured.out.strip() == "agents: 1; files skipped: 1"
    doc = json.loads((out / "inventory.json").read_bytes())
    validate_inventory(doc, REPO / "schemas" / "inventory-v1.schema.json")
    assert doc["skipped"] == [{"path": rel, "reason": f"safety limit exceeded: {limit}"}]
    assert [a["locations"][0]["file"] for a in doc["agents"]] == ["app/agent.py"]


def test_continue_on_limit_is_a_clean_exit_when_nothing_hits_a_limit(
    tree: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    argv = ["scan", str(tree), "--out", str(out), "--as-of", "2026-12-06", "--continue-on-limit"]
    assert main(argv) == 0
    skipped = json.loads((out / "inventory.json").read_bytes())["skipped"]
    assert [s["reason"].split(":")[0] for s in skipped] == ["unparseable", "unparseable"]


def test_cli_refuses_a_schema_invalid_inventory(
    tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import orthrus.discover.static.scan as scan_module

    real = scan_module.build_inventory

    def broken(*args: object, **kwargs: object) -> object:
        inv = real(*args, **kwargs)  # type: ignore[arg-type]
        return replace(inv, as_of="not-a-date")

    monkeypatch.setattr(scan_module, "build_inventory", broken)
    out = tmp_path / "out"
    assert main(["scan", str(tree), "--out", str(out), "--as-of", "2026-12-06"]) != 0
    assert "fails its schema" in capsys.readouterr().err
    assert not (out / "inventory.json").exists()


ALL_FORMATS = "json,cdx,sarif,html,md"
OUTPUT_FILES = ["inventory.cdx.json", "inventory.json", "orthrus.sarif", "report.html", "report.md"]


def _scan_all(tree: Path, out: Path, *extra: str) -> int:
    return main(
        [
            "scan",
            str(tree),
            "--out",
            str(out),
            "--as-of",
            "2026-12-06",
            "--policy",
            str(REPO / "policy"),
            "--format",
            ALL_FORMATS,
            *extra,
        ]
    )


def test_s1_every_output_format_is_secret_free(tree: Path, tmp_path: Path) -> None:
    import base64

    out = tmp_path / "out"
    assert _scan_all(tree, out) == 0
    assert sorted(p.name for p in out.iterdir()) == OUTPUT_FILES
    forms = [
        SECRET.encode(),
        SECRET[:12].encode(),  # a truncated form
        SECRET[-12:].encode(),
        hashlib.sha256(SECRET.encode()).hexdigest().encode(),
        hashlib.sha1(SECRET.encode()).hexdigest().encode(),  # noqa: S324 - looking for leaks
        base64.b64encode(SECRET.encode())[:16],
    ]
    for name in OUTPUT_FILES:
        data = (out / name).read_bytes()
        for form in forms:
            assert form not in data, (name, form)


def test_every_format_is_written_valid_and_reports_every_agent(tree: Path, tmp_path: Path) -> None:
    from orthrus.report.schemas import validate_cyclonedx, validate_sarif

    out = tmp_path / "out"
    assert _scan_all(tree, out) == 0
    inv = json.loads((out / "inventory.json").read_bytes())
    bom = json.loads((out / "inventory.cdx.json").read_bytes())
    log = json.loads((out / "orthrus.sarif").read_bytes())
    validate_cyclonedx(bom)
    validate_sarif(log)
    ids = sorted(a["id"] for a in inv["agents"])
    assert [s["bom-ref"] for s in bom["services"]] == ids
    assert [r["partialFingerprints"]["orthrusAgentId/v1"] for r in log["runs"][0]["results"]] == ids
    html = (out / "report.html").read_text(encoding="utf-8")
    md = (out / "report.md").read_text(encoding="utf-8")
    for a in inv["agents"]:
        assert a["id"] in html and a["id"] in md


def test_default_format_is_the_inventory_only(tree: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert main(["scan", str(tree), "--out", str(out), "--as-of", "2026-12-06"]) == 0
    assert [p.name for p in out.iterdir()] == ["inventory.json"]


@pytest.mark.parametrize(
    "extra",
    [["--format", "json,pdf"], ["--format", ""], ["--format", "md", "--sarif-threshold", "severe"]],
)
def test_bad_format_or_threshold_is_a_usage_error_and_writes_nothing(
    tree: Path, tmp_path: Path, extra: list[str]
) -> None:
    out = tmp_path / "out"
    args = ["scan", str(tree), "--out", str(out), "--as-of", "2026-12-06", *extra]
    assert main(args) == 2
    assert not out.exists()


def test_all_formats_are_byte_identical_across_runs(tree: Path, tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    assert _scan_all(tree, a) == 0 and _scan_all(tree, b) == 0
    for name in OUTPUT_FILES:
        assert (a / name).read_bytes() == (b / name).read_bytes(), name
