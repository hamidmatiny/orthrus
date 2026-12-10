"""ADR-0010 O2: every front-end yields the same IR shape for equivalent code."""

from __future__ import annotations

import pytest

from orthrus.discover.static.ir import Call, FileIR
from orthrus.discover.static.python_front import parse_python
from orthrus.discover.static.ts_front import parse_tree_sitter


def _ir(path: str, src: str) -> FileIR:
    ir = parse_python(src, path) if path.endswith(".py") else parse_tree_sitter(src.encode(), path)
    assert ir is not None
    return ir


def _call(ir: FileIR, last: str) -> Call:
    hits = [c for c in ir.calls if c.last == last]
    assert len(hits) == 1, [c.callee for c in ir.calls]
    return hits[0]


EQUIVALENT = {
    "a.py": "from pkg import Maker\nfor x in y:\n    built = Maker(name='n', tools=[t1, t2])\n",
    "a.ts": "import { Maker } from 'pkg';\nfor (;;) {\n  const built = new Maker({ name: 'n', tools: [t1, t2] });\n}\n",
    "a.go": 'package m\nimport "x/pkg"\nfunc f() { for {\n built := pkg.Maker(pkg.Config{Name: "n", Tools: []T{t1, t2}})\n} }\n',
    "a.cs": 'using Pkg;\nwhile (true) {\n var built = client.Maker(name: "n", tools: [t1, t2]);\n}\n',
}


@pytest.mark.parametrize("path", sorted(EQUIVALENT))
def test_equivalent_constructor_ir(path: str) -> None:
    c = _call(_ir(path, EQUIVALENT[path]), "Maker")
    keys = {k.lower(): v for k, v in c.keys.items()}
    assert keys["name"].strings == ("n",)
    assert keys["tools"].identifiers == ("t1", "t2")
    assert c.assigned == "built"
    assert c.in_loop is True
    assert c.line_start == 3 if path != "a.go" else c.line_start == 4


@pytest.mark.parametrize(
    ("path", "src", "qualname"),
    [
        ("a.py", "from agents import Agent as A\nA()\n", "agents.Agent"),
        ("a.py", "import agents as ag\nag.Agent()\n", "agents.Agent"),
        (
            "a.ts",
            "import { Agent as A } from '@openai/agents';\nnew A();\n",
            "@openai/agents.Agent",
        ),
        (
            "a.ts",
            "import * as ag from '@openai/agents';\nnew ag.Agent();\n",
            "@openai/agents.Agent",
        ),
        (
            "a.js",
            "const ag = require('@openai/agents');\nnew ag.Agent();\n",
            "@openai/agents.Agent",
        ),
        (
            "a.go",
            'package m\nimport x "google.golang.org/adk/agent/llmagent"\nfunc f(){ x.New() }\n',
            "google.golang.org/adk/agent/llmagent.New",
        ),
        (
            "a.go",
            'package m\nimport "github.com/acme/agentkit/v2"\nfunc f(){ agentkit.New() }\n',
            "github.com/acme/agentkit/v2.New",
        ),
        (
            "a.go",
            'package m\nimport "github.com/acme/agentkit-go"\nfunc f(){ agentkit.New() }\n',
            "github.com/acme/agentkit-go.New",
        ),
        (
            "a.go",
            'package m\nimport "github.com/acme/go-agentkit"\nfunc f(){ agentkit.New() }\n',
            "github.com/acme/go-agentkit.New",
        ),
        (
            "A.java",
            "import dev.x.AiServices;\nclass C { void f(){ AiServices.builder(); } }\n",
            "dev.x.AiServices.builder",
        ),
    ],
)
def test_imports_resolve_callee(path: str, src: str, qualname: str) -> None:
    ir = _ir(path, src)
    assert [c.qualname for c in ir.calls if c.callee != "require"] == [qualname]


@pytest.mark.parametrize(
    ("path", "src"),
    [
        ("a.py", '# Agent(tools=[x])\ns = \'Agent(tools=[x])\'\n"""Agent(tools=[x])"""\n'),
        (
            "a.ts",
            "// new Agent({tools: [x]})\n/* new Agent({tools: [x]}) */\nconst s = 'new Agent({tools:[x]})';\n",
        ),
        ("a.go", 'package m\n// llmagent.New(cfg)\nvar s = "llmagent.New(cfg)"\n'),
        ("A.java", '// AiServices.builder()\nclass C { String s = "AiServices.builder()"; }\n'),
        ("a.cs", '// client.AsAIAgent(tools: [x])\nvar s = "client.AsAIAgent()";\n'),
    ],
)
def test_comments_and_strings_never_produce_calls(path: str, src: str) -> None:
    assert _ir(path, src).calls == []


def test_java_chain_collapses_to_outermost_call() -> None:
    ir = _ir(
        "A.java",
        "import dev.x.AiServices;\nclass C { Object f(){ return AiServices.builder(A.class)\n"
        "  .chatModel(m)\n  .tools(new T())\n  .build(); } }\n",
    )
    outer = [c for c in ir.calls if c.outermost and c.chain]
    assert len(outer) == 1
    assert outer[0].chain == ("builder", "chatModel", "tools", "build")
    assert outer[0].chain_root == "dev.x.AiServices"
    assert outer[0].chain_args["tools"].identifiers == ("T",)
    assert (outer[0].line_start, outer[0].line_end) == (2, 5)


@pytest.mark.parametrize(
    ("path", "src", "names"),
    [
        (
            "a.py",
            "import os\nos.environ['A_KEY']\nos.getenv('B_TOKEN')\nos.environ.get('C')\n",
            {"A_KEY", "B_TOKEN", "C"},
        ),
        ("a.ts", "const a = process.env.A_KEY;\n", {"A_KEY"}),
        ("a.go", 'package m\nimport "os"\nfunc f(){ os.Getenv("A_KEY") }\n', {"A_KEY"}),
        ("A.java", 'class C { void f(){ System.getenv("A_KEY"); } }\n', {"A_KEY"}),
        ("a.cs", 'var k = Environment.GetEnvironmentVariable("A_KEY");\n', {"A_KEY"}),
    ],
)
def test_env_reads(path: str, src: str, names: set[str]) -> None:
    assert _ir(path, src).env_reads == names


def test_python_decorators_recorded() -> None:
    ir = _ir(
        "a.py",
        "@agent.tool\ndef lookup(): ...\n@function_tool(strict=True)\nasync def other(): ...\n",
    )
    assert [(d.target, d.name) for d in ir.decorators] == [
        ("lookup", "agent.tool"),
        ("other", "function_tool"),
    ]


def test_unsupported_suffix_returns_none() -> None:
    assert parse_tree_sitter(b"x", "a.rb") is None


def test_python_syntax_error_raises() -> None:
    with pytest.raises(SyntaxError):
        parse_python("def (:\n", "a.py")
