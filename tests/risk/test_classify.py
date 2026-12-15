"""Permission evidence and approval gates at scan time (ADR-0029 O4, O5)."""

from __future__ import annotations

from functools import cache

import pytest

from orthrus.discover.static.finding import StaticFinding, ToolRef
from orthrus.discover.static.python_front import parse_python
from orthrus.discover.static.ts_front import parse_tree_sitter
from orthrus.risk.classify import (
    Taxonomy,
    builtin_tools,
    by_name,
    classify,
    gates_in,
    package_names,
    words_of,
)
from tests.risk.helpers import policy


@cache
def tax() -> Taxonomy:
    return Taxonomy.from_policy(policy())


def finding(
    *tools: ToolRef, kind: str = "framework_agent", framework: str | None = None
) -> StaticFinding:
    return StaticFinding(kind, "a.py", 1, 1, "x", "agent", framework=framework, tools=tools)


def perms_of(f: StaticFinding, name: str) -> tuple[tuple[str, str], ...]:
    return next(t.permissions for t in f.tools if t.name == name)


PY = """
import subprocess, requests, smtplib, boto3, stripe, hvac
from agents import function_tool
from langgraph.types import interrupt

@function_tool
def run(cmd):
    return subprocess.run(cmd)

def save(path, text):
    with open(path, "w") as fh:
        fh.write(text)

def read(path):
    with open(path) as fh:
        return fh.read()

def notify(x):
    smtplib.SMTP("h").send_message(x)

def deploy(x):
    boto3.client("ec2")

def charge(x):
    stripe.Charge.create(amount=1)

def get_secret(x):
    hvac.Client().read("k")

def look(u):
    return requests.get(u)

@function_tool(needs_approval=True)
def refund(x):
    return x

@function_tool(needs_approval=decide)
def maybe(x):
    return x

def ask(x):
    interrupt({"q": x})
    return subprocess.run(x)
"""


@pytest.mark.parametrize(
    ("tool", "expected"),
    [
        ("run", (("exec", "confirmed"),)),
        ("save", (("fs_write", "confirmed"),)),
        ("read", ()),
        ("notify", (("msg", "confirmed"),)),
        ("deploy", (("cloud", "confirmed"),)),
        ("charge", (("pay", "confirmed"),)),
        ("get_secret", (("secrets", "confirmed"),)),
        ("look", (("net", "confirmed"),)),
    ],
)
def test_python_tool_bodies(tool: str, expected: tuple[tuple[str, str], ...]) -> None:
    ir = parse_python(PY, "a.py")
    f = classify(finding(ToolRef(tool, "function")), tax(), ir)
    assert perms_of(f, tool) == expected


def test_python_gates_need_a_literal_true_or_an_interrupt_in_the_body() -> None:
    ir = parse_python(PY, "a.py")
    names = ["run", "refund", "maybe", "ask"]
    assert gates_in(ir, names, tax()) == (
        "langgraph-interrupt:ask",
        "openai-agents-needs-approval:refund",
    )


def test_python_interrupt_before_is_an_agent_wide_gate() -> None:
    src = "g = builder.compile(checkpointer=m, interrupt_before=['tools'])\n"
    assert gates_in(parse_python(src, "a.py"), [], tax()) == ("langgraph-interrupt-before:*",)
    empty = "g = builder.compile(checkpointer=m, interrupt_before=[])\n"
    assert gates_in(parse_python(empty, "a.py"), [], tax()) == ()


TS = b"""
import { exec } from "node:child_process";
import * as fs from "fs";
import { tool } from "@openai/agents";
const shellTool = tool({
  name: "shell_run", needsApproval: true, execute: async (x) => { exec(x); },
});
const writer = tool({
  name: "writer",
  execute: async (x) => { fs.writeFileSync("a", x); await fetch("u"); },
});
"""


def test_ts_inline_tool_bodies_and_gates() -> None:
    ir = parse_tree_sitter(TS, "a.ts")
    assert ir is not None
    f = classify(
        finding(ToolRef("writer", "function"), ToolRef("shell_run", "function")), tax(), ir
    )
    assert perms_of(f, "writer") == (("fs_write", "confirmed"), ("net", "confirmed"))
    assert perms_of(f, "shell_run") == (("exec", "confirmed"),)  # body call beats the name
    assert f.gates == ("openai-agents-js-needs-approval:shell_run",)


def test_mcp_packages_remote_servers_and_version_suffixes() -> None:
    args = ["npx", "-y", "@modelcontextprotocol/server-filesystem@1.2.0", "/srv/data", "--k=v"]
    # Flags and key=value args are dropped; a path is reduced to its last part.
    assert package_names(args) == ("@modelcontextprotocol/server-filesystem", "data", "npx")
    pk = package_names(["uvx", "mcp-server-fetch@2024.1", "--allow-private-ips"])
    assert pk == ("mcp-server-fetch", "uvx")
    fs = ToolRef(
        "files",
        "mcp_server",
        packages=package_names(["npx", "@modelcontextprotocol/server-filesystem@1"]),
    )
    svc = ToolRef("svc", "mcp_server", remote=True)
    other = ToolRef("notes", "mcp_server", packages=("my-notes-server",))
    f = classify(finding(fs, svc, other, kind="mcp_server_config"), tax())
    assert perms_of(f, "files") == (("fs_write", "confirmed"),)
    assert perms_of(f, "svc") == (("net", "possible"),)  # from `remote`, not the name
    assert perms_of(f, "notes") == ()


@pytest.mark.parametrize(
    ("name", "words", "classes"),
    [
        ("send_email", ("send", "email"), {"msg"}),
        ("sendEmail", ("send", "email"), {"msg"}),
        ("refund-order", ("refund", "order"), {"pay"}),
        ("runShellCommand", ("run", "shell", "command"), {"exec"}),
        ("HTTPFetcher", ("http", "fetcher"), {"net"}),
        ("lookup_order", ("lookup", "order"), set()),
    ],
)
def test_tool_names_give_possible_evidence(
    name: str, words: tuple[str, ...], classes: set[str]
) -> None:
    assert words_of(name) == words
    perms = by_name(name, tax())
    assert {c for c, _ in perms} == classes
    assert {e for _, e in perms} <= {"possible"}


def test_cli_builtins_go_to_agents_not_mcp_entries() -> None:
    tools = builtin_tools("ci_agent", "claude-code-action", tax())
    assert {(t.name, t.permissions) for t in tools} == {
        ("edit", (("fs_write", "possible"),)),
        ("shell", (("exec", "possible"),)),
        ("web_fetch", (("net", "possible"),)),
    }
    assert builtin_tools("mcp_server_config", "claude-code", tax()) == ()
    assert builtin_tools("framework_agent", "langgraph", tax()) == ()


def test_classify_keeps_evidence_already_found_and_existing_gates() -> None:
    first = classify(finding(ToolRef("run", "function")), tax(), parse_python(PY, "a.py"))
    again = classify(replace_gates(first, ("x:*",)), tax())  # no IR: e.g. a k8s copy of the tools
    assert perms_of(again, "run") == (("exec", "confirmed"),)
    assert again.gates == ("x:*",)


def replace_gates(f: StaticFinding, gates: tuple[str, ...]) -> StaticFinding:
    from dataclasses import replace

    return replace(f, gates=gates)
