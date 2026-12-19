"""Packaging (ADR-0036): the Dockerfile, .dockerignore, the composite Action and the workflows
that build, test and release it. Static checks; the built image is checked by
scripts/check_image.py in the CI `image` job (ADR-0036 O3)."""

from __future__ import annotations

import functools
import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from ruamel.yaml import YAML

from tests.conftest import REPO

WORKFLOWS = REPO / ".github" / "workflows"
ACTION = REPO / "action.yml"


def _yaml(path: Path) -> Any:
    return YAML(typ="safe", pure=True).load(path.read_text("utf-8"))  # YAML 1.2: `on` stays a key


@functools.cache
def check_image() -> ModuleType:
    path = REPO / "scripts" / "check_image.py"
    spec = importlib.util.spec_from_file_location("check_image", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_image"] = module
    spec.loader.exec_module(module)
    return module


def stages(text: str) -> list[list[str]]:
    """Dockerfile instructions grouped by stage, continuation lines joined, comments dropped."""
    joined = re.sub(r"\\\n\s*", " ", text)
    out: list[list[str]] = []
    for line in joined.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper().startswith("FROM "):
            out.append([])
        out[-1].append(line)
    return out


def steps(doc: dict[str, Any]) -> list[dict[str, Any]]:
    if "runs" in doc:
        return list(doc["runs"]["steps"])
    return [s for job in doc["jobs"].values() for s in job.get("steps", [])]


def expressions_in_run(doc: dict[str, Any]) -> list[str]:
    """`run:` scripts that interpolate an expression (script injection, ADR-0036 O4)."""
    return [s["run"] for s in steps(doc) if "run" in s and "${{" in s["run"]]


# ------------------------------------------------------------------ Dockerfile


def test_final_stage_is_non_root_read_only_friendly_and_runs_orthrus() -> None:
    build, final = stages((REPO / "Dockerfile").read_text("utf-8"))
    assert final[0].split()[1] == build[0].split()[1]  # same pinned base in both stages
    users = [i.split()[1] for i in final if i.upper().startswith("USER ")]
    assert users == ["65532:65532"]
    assert 'ENTRYPOINT ["orthrus"]' in final
    env = " ".join(i for i in final if i.upper().startswith("ENV "))
    assert "PYTHONDONTWRITEBYTECODE=1" in env
    assert [i for i in final if i.upper().startswith("COPY ")] == [
        "COPY --from=build /opt/orthrus/.venv /opt/orthrus/.venv"
    ]


def test_build_stage_installs_from_the_lock_file_only() -> None:
    text = (REPO / "Dockerfile").read_text("utf-8")
    runs = [i for stage in stages(text) for i in stage if i.upper().startswith("RUN ")]
    assert runs == [
        "RUN uv sync --locked --no-dev --no-editable --python /usr/local/bin/python3.12"
    ]
    instructions = [i.split()[0].upper() for stage in stages(text) for i in stage]
    assert "ADD" not in instructions


def test_dockerignore_is_an_allowlist() -> None:
    lines = [
        x.strip()
        for x in (REPO / ".dockerignore").read_text("utf-8").splitlines()
        if x.strip() and not x.startswith("#")
    ]
    assert lines[0] == "*"
    allowed = {x[1:].rstrip("/") for x in lines if x.startswith("!")}
    assert allowed == {
        "pyproject.toml", "uv.lock", "README.md", "LICENSE", "src", "policy", "schemas"
    }  # fmt: skip


# ------------------------------------------------------------------ check_image.py


def test_image_config_check_refuses_root_and_wrong_entrypoint() -> None:
    check = check_image().check_config
    assert [ok for _, ok, _ in check({"User": "65532:65532", "Entrypoint": ["orthrus"]})] == [
        True,
        True,
    ]
    for user in ("", "0", "0:0", "root", "nobody"):
        assert check({"User": user, "Entrypoint": ["orthrus"]})[0][1] is False, user
    assert check({"User": "65532", "Entrypoint": ["sh", "-c"]})[1][1] is False


# ------------------------------------------------------------------ Action and workflows


def test_no_expression_is_interpolated_into_a_run_script() -> None:
    files = [ACTION, *sorted(WORKFLOWS.glob("*.yml"))]
    assert {f.name: expressions_in_run(_yaml(f)) for f in files} == {f.name: [] for f in files}


def test_injection_check_flags_an_interpolated_input() -> None:
    doc = {"runs": {"steps": [{"run": 'orthrus scan "${{ inputs.path }}"'}, {"run": "true"}]}}
    assert expressions_in_run(doc) == ['orthrus scan "${{ inputs.path }}"']


def test_action_is_composite_and_runs_the_locked_scan() -> None:
    doc = _yaml(ACTION)
    assert doc["runs"]["using"] == "composite"
    assert all(spec.get("description") for spec in doc["inputs"].values())
    assert set(doc["inputs"]) == {
        "path", "fail-on", "sarif-threshold", "as-of", "repo", "upload-sarif", "artifact-name"
    }  # fmt: skip
    scan = next(s for s in steps(doc) if s.get("id") == "scan")
    assert 'uv run --locked --no-dev --python 3.12 --project "$GITHUB_ACTION_PATH"' in scan["run"]
    assert "--format json,sarif,html,md" in scan["run"]
    assert "|| status=$?" in scan["run"]  # the reports are uploaded before the exit code fails


def test_action_uploads_sarif_unless_disabled_or_from_a_fork_then_fails_with_exit_code() -> None:
    all_steps = steps(_yaml(ACTION))
    sarif = next(s for s in all_steps if "upload-sarif@" in s.get("uses", ""))
    assert sarif["if"] == (
        "inputs.upload-sarif == 'true' && steps.scan.outputs.sarif != '' "
        "&& github.event.pull_request.head.repo.fork != true"
    )
    assert sarif["with"]["sarif_file"] == "${{ steps.scan.outputs.sarif }}"
    artifact = next(s for s in all_steps if "upload-artifact@" in s.get("uses", ""))
    assert artifact["with"]["path"] == "${{ steps.scan.outputs.report-dir }}"
    last = all_steps[-1]
    assert last["env"] == {"ORTHRUS_STATUS": "${{ steps.scan.outputs.exit-code }}"}
    assert 'exit "$ORTHRUS_STATUS"' in last["run"]
    names = [s.get("uses", s.get("id", "run")) for s in all_steps]
    assert names.index(artifact["uses"]) < len(names) - 1


def test_action_test_workflow_runs_the_local_action_on_bench_dev() -> None:
    doc = _yaml(WORKFLOWS / "action-test.yml")
    local = [s for s in steps(doc) if s.get("uses") == "./"]
    assert [s["with"]["path"] for s in local] == ["bench/dev", "bench/dev"]
    assert all(s["with"]["upload-sarif"] == "false" for s in local)
    failing = next(s for s in local if s["with"].get("fail-on"))
    assert failing["continue-on-error"] is True
    assert doc["permissions"] == {"contents": "read"}


def test_release_workflow_is_manual_and_gated() -> None:
    doc = _yaml(WORKFLOWS / "release.yml")
    assert set(doc["on"]) == {"workflow_dispatch"}
    assert doc["permissions"] == {}
    (job,) = doc["jobs"].values()
    assert job["environment"] == "release"
    assert job["permissions"] == {
        "contents": "write",
        "packages": "write",
        "id-token": "write",
        "attestations": "write",
    }


def test_release_workflow_builds_both_architectures_with_sbom_and_provenance() -> None:
    all_steps = steps(_yaml(WORKFLOWS / "release.yml"))
    build = next(s for s in all_steps if "build-push-action@" in s.get("uses", ""))
    assert build["with"]["platforms"] == "linux/amd64,linux/arm64"
    sbom = next(s for s in all_steps if "sbom-action@" in s.get("uses", ""))
    assert sbom["with"]["format"] == "cyclonedx-json"
    assert sbom["with"]["image"] == "${{ env.IMAGE }}@${{ steps.build.outputs.digest }}"
    attest = next(s for s in all_steps if "attest-build-provenance@" in s.get("uses", ""))
    assert attest["with"]["subject-digest"] == "${{ steps.build.outputs.digest }}"
    assert attest["with"]["push-to-registry"] is True


def test_ci_builds_and_checks_the_image() -> None:
    job = _yaml(WORKFLOWS / "ci.yml")["jobs"]["image"]
    runs = [s["run"] for s in job["steps"] if "run" in s]
    assert runs == [
        "docker build -t orthrus:ci .",
        "uv run --locked python scripts/check_image.py orthrus:ci",
    ]
