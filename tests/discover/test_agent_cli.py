"""K1 agent-CLI launches in shell scripts and code (ADR-0002 K1, ADR-0016)."""

from __future__ import annotations

import pytest

from orthrus.discover.static.agent_cli import (
    detect_code,
    detect_shell,
    load_clis,
    mode_index,
    program,
)
from orthrus.discover.static.ci import load_ci
from orthrus.discover.static.shell import commands
from tests.discover.helpers import parse, policy


def clis():  # type: ignore[no-untyped-def]
    return load_clis(policy())


def shell(src: str) -> list[tuple[str | None, int]]:
    return [(f.framework, f.line_start) for f in detect_shell("run.sh", src, clis())]


def code(path: str, src: str) -> list[tuple[str | None, int, int]]:
    found = detect_code(parse(path, src), src.split("\n"), clis())
    return [(f.framework, f.line_start, f.line_end) for f in found]


# ---------------------------------------------------------------- the shell word splitter
def test_commands_split_on_substitution_pipes_and_lists() -> None:
    cmds = commands('OUT=$(claude -p "a b" \\\n  --max-turns 2) || true; echo x | gemini\n')
    texts = [[w.text for w in c.words] for c in cmds]
    assert texts == [
        ["OUT="],
        ["claude", "-p", "a b", "--max-turns", "2"],
        ["true"],
        ["echo", "x"],
        ["gemini"],
    ]
    assert [c.piped for c in cmds] == [False, False, False, False, True]
    assert [w.line for w in cmds[1].words] == [1, 1, 1, 2, 2]


def test_quoted_newlines_keep_one_word_and_count_lines() -> None:
    (cmd, nxt) = commands('claude -p "line one\nline two"\ncodex exec x\n')
    assert cmd.words[2].text == "line one\nline two"
    assert nxt.words[0].line == 3


def test_comments_and_empty_quotes() -> None:
    cmds = commands("# claude -p hidden\nclaude --tools '' -p x  # trailing\n")
    assert [[w.text for w in c.words] for c in cmds] == [["claude", "--tools", "", "-p", "x"]]


# ---------------------------------------------------------------- shell scripts
SHELL_POSITIVES = {
    "substitution": (
        'R=$(claude -p "do it" \\\n  --dangerously-skip-permissions)\n',
        [("claude-code", 1)],
    ),
    "plain": ('set -e\nclaude --print "$PROMPT"\n', [("claude-code", 2)]),
    "long flag with value": ('gemini --prompt="x"\n', [("gemini-cli", 1)]),
    "subcommand": ("codex exec 'fix it'\n", [("codex", 1)]),
    "piped prompt": ('echo "review" | copilot\n', [("copilot-cli", 1)]),
    "path and wrapper": ("sudo /usr/local/bin/claude -p x\n", [("claude-code", 1)]),
    "env prefix": ("FOO=1 npx gemini -p x\n", [("gemini-cli", 1)]),
    "flag on a continuation line": ("claude \\\n  -p x\n", [("claude-code", 2)]),
    "acp subcommand": ("kimi acp\n", [(None, 1)]),
}


@pytest.mark.parametrize("name", sorted(SHELL_POSITIVES))
def test_shell_positive(name: str) -> None:
    src, expected = SHELL_POSITIVES[name]
    assert shell(src) == expected


SHELL_NEGATIVES = {
    "interactive session": "claude\n",
    "not a mode": "claude --version\ncodex login\n",
    "subcommand not first": "codex sandbox -- run exec\n",
    "tools turned off": 'claude --tools "" -p x\nclaude -p x --tools=\n',
    "piped to a CLI without documented stdin mode": "echo x | claude\n",
    "in a comment": "echo hi  # ; claude -p x\n",
    "quoted in an echo": 'echo "x; claude -p y"\n',
    "another program": "claudette -p x\n",
}


@pytest.mark.parametrize("name", sorted(SHELL_NEGATIVES))
def test_shell_negative(name: str) -> None:
    assert shell(SHELL_NEGATIVES[name]) == []


def test_one_finding_per_command_line() -> None:
    assert shell("claude -p a\nclaude -p b\n") == [("claude-code", 1), ("claude-code", 2)]
    assert shell("claude -p a; claude -p b\n") == [("claude-code", 1)]


def test_anchor_ends_at_the_mode_word() -> None:
    (f,) = detect_shell("run.sh", 'X=$(claude -p "secret prompt")\n', clis())
    assert f.anchor == "X=$(claude -p"
    assert (f.kind, f.provider, f.autonomy) == ("framework_agent", "anthropic", "triggered")


# ---------------------------------------------------------------- code
PY_BOUND = """import os, subprocess
CC_BIN = os.environ.get("CC_BIN",
                        "/opt/bin/claude")
def run(problem):
    return subprocess.run(
        [CC_BIN, "-p", problem, "--dangerously-skip-permissions"],
        capture_output=True)
"""

GO_BOUND = """package agent
import "os/exec"
func New() *A { return &A{Binary: "codex"} }
func (a *A) Run(ctx context.Context) {
	cmd := exec.CommandContext(ctx, a.Binary, "exec",
		"--sandbox", "read-only")
	_ = cmd
}
"""

CODE_POSITIVES = [
    ("a.py", PY_BOUND, [("claude-code", 5, 7)]),
    ("a.go", GO_BOUND, [("codex", 5, 6)]),
    ("a.py", 'import subprocess\nsubprocess.run(["gemini", "-p", q])\n', [("gemini-cli", 2, 2)]),
    ("a.py", 'import os\nos.system("claude -p hello")\n', [("claude-code", 2, 2)]),
    (
        "a.ts",
        'import { spawn } from "child_process";\nspawn("codex", ["exec", task]);\n',
        [("codex", 2, 2)],
    ),
    (
        "A.java",
        'class A { void f() { new ProcessBuilder("claude", "--print", p).start(); } }\n',
        [("claude-code", 1, 1)],
    ),
]


@pytest.mark.parametrize(("path", "src", "expected"), CODE_POSITIVES)
def test_code_positive(path: str, src: str, expected: list[tuple[str, int, int]]) -> None:
    assert code(path, src) == expected


CODE_NEGATIVES = [
    # a subcommand that is not an agent mode
    ("a.go", GO_BOUND.replace('"exec",', '"sandbox", "--", "exec",')),
    # an executable never bound to an agent CLI
    ("a.py", PY_BOUND.replace("/opt/bin/claude", "/opt/bin/other") + 'HELP = "claude"\n'),
    # tools turned off
    ("a.py", 'import subprocess\nsubprocess.run(["claude", "--tools", "", "-p", q])\n'),
    # the mode without the program
    ("a.py", 'import subprocess\nsubprocess.run(["-p", q])\n'),
    # the program named only in a keyword value, never as an argument
    ("a.py", 'import subprocess\nsubprocess.run(["-p", q], executable="claude")\n'),
]


@pytest.mark.parametrize(("path", "src"), CODE_NEGATIVES)
def test_code_negative(path: str, src: str) -> None:
    assert code(path, src) == []


def test_a_claimed_span_is_skipped() -> None:
    ir = parse("a.py", PY_BOUND)
    assert detect_code(ir, PY_BOUND.split("\n"), clis(), [(5, 7)]) == []


def test_bindings_record_env_defaults_and_keyed_fields() -> None:
    assert "/opt/bin/claude" in parse("a.py", PY_BOUND).bindings["CC_BIN"]
    assert parse("a.go", GO_BOUND).bindings["Binary"] == {"codex"}
    ts = parse("a.ts", 'const opts = { bin: "gemini" };\nlet b = "kimi";\n')
    assert ts.bindings == {"bin": {"gemini"}, "b": {"kimi"}}


def test_program_names_drop_paths_and_exe() -> None:
    assert program("/usr/local/bin/claude") == program("C:\\tools\\claude.exe") == "claude"


def test_mode_index_takes_subcommands_only_in_first_position() -> None:
    codex = next(c for c in clis() if c.executable == "codex")
    assert mode_index(codex, ["exec", "x"]) == 0
    assert mode_index(codex, ["--json", "exec"]) == 1
    assert mode_index(codex, ["sandbox", "exec"]) is None


def test_ci_reads_its_clis_from_the_shared_policy() -> None:
    specs = {s.executable: s for s in load_ci(policy()) if s.type == "cli"}
    assert sorted(specs) == ["agy", "claude", "codex", "copilot", "gemini", "kimi", "qwen"]
    assert specs["kimi"].framework == ""
