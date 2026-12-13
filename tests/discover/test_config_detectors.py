"""K3 CI, K4 Kubernetes and K5 IaC detectors (ADR-0010 O5), and the line-aware YAML loader."""

from __future__ import annotations

import json
from dataclasses import asdict

import pytest

from orthrus.discover.static.ci import cli_match, detect_ci, load_ci
from orthrus.discover.static.finding import StaticFinding, anchor_text
from orthrus.discover.static.iac import detect_iac, load_iac
from orthrus.discover.static.k8s import detect_k8s, load_k8s
from orthrus.errors import LimitExceeded, ParseError
from orthrus.safety.limits import BOOTSTRAP, load_yaml_documents_with_lines
from tests.conftest import small
from tests.discover.helpers import cred, policy

WF = """on: [pull_request]
permissions:
  contents: read
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - id: claude
        uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
      - run: |
          echo start
          OPENAI_API_KEY=sk-inline codex exec "fix it"
      - run: echo "claude -p is mentioned, not run" # claude -p
"""


def _ci(path: str, text: str) -> list[StaticFinding]:
    return detect_ci(path, text.encode(), load_ci(policy()), BOOTSTRAP, cred=cred)


def test_ci_action_and_cli_steps() -> None:
    found = _ci(".github/workflows/review.yml", WF)
    assert [(f.framework, f.declared_name, f.line_start, f.anchor) for f in found] == [
        ("claude-code-action", "review/claude", 10, "uses: anthropics/claude-code-action@v1"),
        ("codex", "review/2", 13, "- run:"),
    ]
    assert [c.ref for c in found[0].credentials] == ["ANTHROPIC_API_KEY"]
    assert found[0].notes == ("permissions: contents=read",)
    assert all(f.autonomy == "triggered" for f in found)
    assert "sk-inline" not in json.dumps([asdict(f) for f in found])


def test_ci_only_under_github_workflows() -> None:
    assert _ci("ci/workflows/review.yml", WF) == []


def test_copilot_setup_steps_job() -> None:
    text = "on: workflow_dispatch\njobs:\n  copilot-setup-steps:\n    runs-on: x\n    steps: []\n"
    (f,) = _ci(".github/workflows/copilot-setup-steps.yml", text)
    assert (f.framework, f.line_start) == ("copilot-coding-agent", 3)


@pytest.mark.parametrize(
    ("run", "hit"),
    [
        ('claude -p "x"', True),
        ("npx claude --print x", True),
        ("A=1 claude -p x", True),
        ("echo hi && /usr/local/bin/claude -p x", True),
        ("claude --help", False),
        ("claude-p -p x", False),
        ("echo claude -p x", False),
    ],
)
def test_cli_match(run: str, hit: bool) -> None:
    spec = next(s for s in load_ci(policy()) if s.type == "cli" and s.executable == "claude")
    assert cli_match(run, spec) is hit


K8S = """apiVersion: apps/v1
kind: Deployment
metadata:
  name: support-agent
spec:
  template:
    spec:
      serviceAccountName: agent-sa
      containers:
        - name: a
          image: python:3.12
          command: ["python", "app/agent.py"]
          env:
            - name: OPENAI_API_KEY
              valueFrom: {secretKeyRef: {name: llm, key: k}}
            - name: PLAIN
              value: sk-not-a-ref
---
kind: Deployment
metadata:
  name: holds-key-only
spec:
  template:
    spec:
      containers:
        - name: b
          image: python:3.12
          command: ["python", "other.py"]
          env: [{name: OPENAI_API_KEY, valueFrom: {secretKeyRef: {name: llm, key: k}}}]
"""


def _k1_at(path: str) -> StaticFinding:
    return StaticFinding("framework_agent", path, 3, 3, "a = Agent", "a", framework="openai-agents")


def test_k8s_links_command_to_k1_file() -> None:
    kinds, images, links = load_k8s(policy())
    found = detect_k8s(
        "k8s/d.yaml",
        K8S.encode(),
        kinds,
        images,
        links,
        {"app/agent.py": _k1_at("app/agent.py")},
        BOOTSTRAP,
        cred=cred,
    )
    assert [(f.declared_name, f.line_start, f.anchor, f.framework) for f in found] == [
        ("support-agent", 4, "name: support-agent", "openai-agents")
    ]
    assert [(c.ref, c.ref_kind) for c in found[0].credentials] == [("OPENAI_API_KEY", "k8s_secret")]
    assert found[0].notes == ("service account: agent-sa", "runs app/agent.py")


def test_k8s_llm_key_alone_is_not_an_agent() -> None:
    kinds, images, links = load_k8s(policy())
    assert (
        detect_k8s("k8s/d.yaml", K8S.encode(), kinds, images, links, {}, BOOTSTRAP, cred=cred) == []
    )


def test_k8s_cronjob_pod_spec() -> None:
    text = (
        "kind: CronJob\nmetadata: {name: nightly}\nspec:\n  jobTemplate:\n    spec:\n      template:\n"
        "        spec:\n          containers: [{name: c, image: i, args: ['python -m app.agent']}]\n"
    )
    kinds, images, links = load_k8s(policy())
    (f,) = detect_k8s(
        "cj.yaml",
        text.encode(),
        kinds,
        images,
        links,
        {"app/agent.py": _k1_at("app/agent.py")},
        BOOTSTRAP,
        cred=cred,
    )
    assert (f.declared_name, f.autonomy) == ("nightly", "continuous")


TF = """# resource "aws_bedrockagent_agent" "ghost" {}
/* resource "aws_bedrockagent_agent" "ghost2" {} */
resource "aws_bedrockagent_agent" "helper" {
  agent_name       = "helper"
  foundation_model = "anthropic.claude-3-haiku"
}

resource "aws_bedrockagent_agent_action_group" "lookup" {
  action_group_name = "lookup"
  agent_id          = aws_bedrockagent_agent.helper.id
}

resource "google_vertex_ai_reasoning_engine" "eng" {
  display_name = "eng"
}
"""


def test_iac_agents_tools_and_comment_masking() -> None:
    found = detect_iac("infra/main.tf", TF.encode(), load_iac(policy()), BOOTSTRAP, cred=cred)
    assert [(f.declared_name, f.line_start, f.framework, f.provider) for f in found] == [
        ("aws_bedrockagent_agent.helper", 3, "bedrock-agents", "aws"),
        ("google_vertex_ai_reasoning_engine.eng", 13, "vertex-agent-engine", "google"),
    ]
    assert found[0].anchor == 'resource "aws_bedrockagent_agent" "helper"'
    assert [t.name for t in found[0].tools] == ["lookup"]
    assert found[0].model_id == "anthropic.claude-3-haiku"


def test_iac_invalid_hcl_is_parse_error() -> None:
    with pytest.raises(ParseError):
        detect_iac("x.tf", b'resource "a" {', load_iac(policy()), BOOTSTRAP, cred=cred)


@pytest.mark.parametrize(
    "src",
    [
        b'!!python/object/apply:os.system ["x"]',
        b"x: !!python/name:os.system",
        b"x: !custom 1",
        b"x: !!str 1",
    ],
)
def test_line_yaml_refuses_every_explicit_tag(src: bytes) -> None:
    with pytest.raises(ParseError, match="explicit YAML tags"):
        load_yaml_documents_with_lines(src, BOOTSTRAP)


def test_line_yaml_alias_guard() -> None:
    bomb = b"a: &a [1, 1, 1]\nb: &b [*a, *a, *a]\nc: &c [*b, *b, *b]\nd: [*c, *c, *c]\n"
    with pytest.raises(LimitExceeded):
        load_yaml_documents_with_lines(
            bomb, small(max_yaml_aliases=100, max_yaml_expanded_nodes=50)
        )


def test_line_yaml_refuses_duplicate_keys() -> None:
    with pytest.raises(ParseError, match="invalid YAML"):
        load_yaml_documents_with_lines(b"jobs: 1\njobs: 2\n", BOOTSTRAP)


def test_line_yaml_keeps_positions_across_documents() -> None:
    docs = load_yaml_documents_with_lines(
        b"a: 1\n---\nkind: Job\nmetadata:\n  name: x\n", BOOTSTRAP
    )
    assert docs[1]["metadata"].lc.value("name") == (4, 8)


@pytest.mark.parametrize(
    ("line", "token", "anchor"),
    [
        ("a = Agent(key='sk-1')", "Agent", "a = Agent"),
        ("x = 'sk-1'; a = Agent(", "Agent", "Agent"),
        ('  "github": {"env": {"T": "sk-1"}}', '"github"', '"github"'),
        ("no token here", "Agent", "Agent"),
    ],
)
def test_anchor_never_extends_past_token(line: str, token: str, anchor: str) -> None:
    assert anchor_text([line], 1, token) == anchor
