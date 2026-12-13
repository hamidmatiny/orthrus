"""K3 third clause: CI steps that run an in-repository K1 agent script (ADR-0017)."""

from __future__ import annotations

from pathlib import Path

import pytest

from orthrus.discover.static.ci import script_paths
from orthrus.discover.static.scan import _is_code, scan
from tests.discover.helpers import cred, policy, write_tree

AGENT = """from agents import Agent, function_tool

@function_tool
def lookup(q: str) -> str:
    return q

bot = Agent(name="bot", tools=[lookup])
"""
PLAIN = "print('hello')\n"
SH_AGENT = 'claude -p "fix the build"\n'


def _wf(steps: str, job_extra: str = "") -> str:
    return (
        f"on: push\njobs:\n  nightly:\n    runs-on: ubuntu-latest\n{job_extra}    steps:\n{steps}"
    )


def _ci(tmp_path: Path, files: dict[str, str]) -> list[tuple[str, int, str | None]]:
    root = write_tree(tmp_path / "repo", files)
    res = scan(root, policy())
    return sorted(
        (f.signature, f.line_start, f.framework)
        for f in res.findings
        if f.kind == "ci_agent" and f.file.startswith(".github/")
    )


def test_run_step_executing_a_k1_script_is_a_ci_agent(tmp_path: Path) -> None:
    wf = _wf(
        "      - uses: actions/checkout@v4\n"
        "      - name: report\n"
        "        run: python agents/nightly.py\n"
        "        env:\n          KEY: ${{ secrets.NIGHTLY_KEY }}\n"
    )
    root = write_tree(
        tmp_path / "repo",
        {".github/workflows/n.yml": wf, "agents/nightly.py": AGENT},
    )
    (f,) = [x for x in scan(root, policy()).findings if x.kind == "ci_agent"]
    assert (f.file, f.line_start, f.signature) == (
        ".github/workflows/n.yml",
        8,
        "ci-runs-k1-script",
    )
    assert f.anchor == "run:"  # S1: nothing after the token
    assert f.framework == "openai-agents"
    assert f.declared_name == "nightly/report"
    assert [(c.ref, c.ref_kind) for c in f.credentials] == [("NIGHTLY_KEY", "ci_secret")]
    assert "runs agents/nightly.py" in f.notes


def test_a_script_without_a_k1_agent_is_not_reported(tmp_path: Path) -> None:
    wf = _wf("      - run: python tools/lint.py\n")
    files = {".github/workflows/n.yml": wf, "tools/lint.py": PLAIN, "agents/nightly.py": AGENT}
    assert _ci(tmp_path, files) == []


def test_a_shell_script_that_launches_an_agent_cli_counts(tmp_path: Path) -> None:
    wf = _wf("      - run: |\n          set -e\n          ./blog/draft.sh --today\n")
    files = {".github/workflows/n.yml": wf, "blog/draft.sh": SH_AGENT}
    assert _ci(tmp_path, files) == [("ci-runs-k1-script", 6, "claude-code")]


def test_working_directory_of_step_and_job_defaults(tmp_path: Path) -> None:
    step = _wf("      - run: python nightly.py\n        working-directory: agents\n")
    assert _ci(tmp_path, {".github/workflows/n.yml": step, "agents/nightly.py": AGENT}) == [
        ("ci-runs-k1-script", 6, "openai-agents")
    ]
    job = _wf(
        "      - run: python nightly.py\n",
        "    defaults:\n      run:\n        working-directory: agents\n",
    )
    assert _ci(tmp_path / "j", {".github/workflows/n.yml": job, "agents/nightly.py": AGENT}) == [
        ("ci-runs-k1-script", 9, "openai-agents")
    ]


def test_python_dash_m_resolves_a_module(tmp_path: Path) -> None:
    wf = _wf("      - run: python -m agents.nightly\n")
    files = {".github/workflows/n.yml": wf, "agents/nightly.py": AGENT}
    assert _ci(tmp_path, files) == [("ci-runs-k1-script", 6, "openai-agents")]


def test_a_step_already_reported_as_k3_is_not_reported_twice(tmp_path: Path) -> None:
    wf = _wf('      - run: claude -p "review" && python agents/nightly.py\n')
    files = {".github/workflows/n.yml": wf, "agents/nightly.py": AGENT}
    (only,) = _ci(tmp_path, files)
    assert only[0] != "ci-runs-k1-script"


@pytest.mark.parametrize(
    ("run", "workdir", "expected"),
    [
        ("python agents/x.py", "", ["agents/x.py"]),
        ("python ./x.py", "sub", ["sub/x.py"]),
        ("python ../x.py", "sub", ["x.py"]),
        ("python ../../etc/x.py", "sub", []),
        ("python /opt/x.py", "", []),
        ("python $DIR/x.py", "", []),
        ("python -m pkg.mod", "", ["pkg/mod.py", "pkg/mod/__main__.py"]),
        ("echo done; node bin/run.ts", "", ["bin/run.ts"]),
        ("pip install x", "", []),
    ],
)
def test_script_paths(run: str, workdir: str, expected: list[str]) -> None:
    assert script_paths(run, workdir, _is_code) == expected


def test_a_path_that_leaves_the_repository_is_never_linked(tmp_path: Path) -> None:
    """``../agents/nightly.py`` is outside the repository even though the repository has an
    ``agents/nightly.py`` of its own: it must not be linked to that file."""
    wf = _wf("      - run: python ../agents/nightly.py\n")
    root = write_tree(
        tmp_path / "repo", {".github/workflows/n.yml": wf, "agents/nightly.py": AGENT}
    )
    write_tree(tmp_path, {"agents/nightly.py": AGENT})
    assert [f for f in scan(root, policy()).findings if f.kind == "ci_agent"] == []


def test_detect_ci_scripts_refuses_a_non_workflow_path() -> None:
    from orthrus.discover.static.ci import detect_ci_scripts
    from orthrus.safety.limits import BOOTSTRAP
    from tests.discover.helpers import k1

    (agent,) = k1("agents/nightly.py", AGENT)
    wf = _wf("      - run: python agents/nightly.py\n").encode()
    links = {"agents/nightly.py": agent}
    assert detect_ci_scripts("ci/n.yml", wf, links, _is_code, BOOTSTRAP, set(), cred=cred) == []
    assert (
        len(
            detect_ci_scripts(
                ".github/workflows/n.yml", wf, links, _is_code, BOOTSTRAP, set(), cred=cred
            )
        )
        == 1
    )
