"""CLI exit codes and --version output (docs/cli.md, Phase 1 A9)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from orthrus import __version__
from orthrus.cli import main
from tests.conftest import REPO


def test_version_prints_tool_and_policy_versions(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"orthrus {__version__}",
        "policy endpoints/llm_api.yaml 2026.12.15-1",
        "policy endpoints/mcp_remote.yaml 2026.12.15-1",
        "policy incident/rules.yaml 2026.12.18-1",
        "policy limits.yaml 2026.12.15-1",
        "policy risk/hitl.yaml 2026.12.14-1",
        "policy risk/permission_taxonomy.yaml 2026.12.14-1",
        "policy risk/playbook_actions.yaml 2026.12.14-1",
        "policy risk/weights.yaml 2026.12.14-1",
        "policy runtime/k6.yaml 2026.12.15-1",
        "policy surfaces/agent_clis.yaml 2026.12.31-2",
        "policy surfaces/ci.yaml 2026.12.11-2",
        "policy surfaces/frameworks.yaml 2026.12.30-1",
        "policy surfaces/iac.yaml 2026.12.06-1",
        "policy surfaces/k8s.yaml 2026.12.06-1",
        "policy surfaces/mcp_clients.yaml 2026.12.11-1",
        "policy surfaces/mcp_references.yaml 2026.12.31-2",
        "policy surfaces/raw_sdks.yaml 2026.12.30-1",
        "policy surfaces/scope.yaml 2026.12.11-1",
        "policy wellknown/paths.yaml 2026.12.18-1",
        "policy wellknown/probe.yaml 2026.12.18-1",
    ]


def test_version_with_invalid_policy_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    policy = tmp_path / "policy"
    shutil.copytree(REPO / "policy", policy)
    limits = policy / "limits.yaml"
    limits.write_text(
        limits.read_text(encoding="utf-8").replace("    source: {adr: ADR-0005}\n", "", 1),
        encoding="utf-8",
    )
    assert main(["--version", "--policy", str(policy)]) == 2
    assert "source" in capsys.readouterr().err


def test_missing_policy_dir_is_usage_error(tmp_path: Path) -> None:
    assert main(["--version", "--policy", str(tmp_path / "absent")]) == 2


def test_no_command_and_unknown_option_are_usage_errors() -> None:
    assert main([]) == 2
    assert main(["--no-such-option"]) == 2


def test_console_entry_point_in_a_fresh_process() -> None:
    out = subprocess.run(
        [sys.executable, "-m", "orthrus.cli", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0
    assert out.stdout.splitlines()[0] == f"orthrus {__version__}"
