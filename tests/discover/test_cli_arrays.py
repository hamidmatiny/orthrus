"""ADR-0045 F12: agent-CLI launches whose flags are in an argument array, and Qwen Code."""

from __future__ import annotations

from orthrus.discover.static.agent_cli import detect_code, detect_shell, load_clis
from tests.discover.helpers import parse, policy


def shell(src: str) -> list[tuple[str, int]]:
    return [(f.signature, f.line_start) for f in detect_shell("run.sh", src, load_clis(policy()))]


def code(path: str, src: str) -> list[tuple[str, int, int]]:
    found = detect_code(parse(path, src), src.split("\n"), load_clis(policy()))
    return [(f.signature, f.line_start, f.line_end) for f in found]


# ---------------------------------------------------------------- F12a, TypeScript / JavaScript
TS_SPAWN = """\
import { spawn } from "node:child_process";

export function review(prompt: string, model?: string) {
  const args = ["-p", prompt, "--output-format", "json"];
  if (model) args.push("--model", model);
  return new Promise((resolve) => {
    const child = spawn("claude", args, { stdio: "pipe" });
    child.on("close", resolve);
  });
}
"""


def test_an_array_in_the_same_function_reaches_the_launch() -> None:
    """The finding starts at the array, so a label anchored on the mode word matches it."""
    assert code("src/review.ts", TS_SPAWN) == [("claude-cli-print", 4, 7)]


def test_a_pushed_mode_counts() -> None:
    src = TS_SPAWN.replace('["-p", prompt, "--output-format", "json"]', '["--output-format"]')
    src = src.replace('args.push("--model", model)', 'args.push("--print", prompt)')
    assert code("src/review.ts", src) == [("claude-cli-print", 4, 7)]


def test_an_array_bound_in_another_function_is_not_followed() -> None:
    src = """\
import { spawnSync } from "node:child_process";

export function headless(prompt: string) {
  const args = ["-p", prompt];
  return args;
}

export function version() {
  return spawnSync("claude", args);
}
"""
    assert code("src/probe.ts", src) == []


def test_tools_off_inside_the_array_is_a_negative() -> None:
    src = TS_SPAWN.replace('"--output-format", "json"', '"--tools", ""')
    assert code("src/review.ts", src) == []


def test_a_derived_local_in_a_command_string_carries_the_array() -> None:
    src = """\
import { execSync } from "node:child_process";

function runClaude(prompt) {
  const args = [
    "-p", prompt,
    "--output-format", "json",
  ];
  const quoted = args.map((a) => (a.startsWith("-") ? a : `"${a}"`));
  return execSync(`claude ${quoted.join(" ")}`, { encoding: "utf-8" });
}
"""
    assert code("scripts/e2e.mjs", src) == [("claude-cli-print", 4, 9)]


def test_an_addition_after_the_launch_does_not_count() -> None:
    src = """\
import { spawn } from "node:child_process";

export function run(prompt: string) {
  const args = ["--version"];
  const child = spawn("claude", args);
  args.push("-p", prompt);
  return child;
}
"""
    assert code("src/run.ts", src) == []


# ---------------------------------------------------------------- F12a, Python
PY_CODEX = """\
import subprocess


def run_codex(task):
    argv = ["exec", "--json", task]
    return subprocess.run(["codex", *argv], check=True)
"""


def test_a_spread_list_makes_the_subcommand_the_first_positional_word() -> None:
    assert code("tasks.py", PY_CODEX) == [("codex-exec", 5, 6)]


def test_another_program_with_the_same_flag_is_not_a_launch() -> None:
    src = """\
import subprocess


def start_proxy(port):
    argv = ["-p", port]
    return subprocess.Popen(["claude-proxy", *argv])
"""
    assert code("proxy.py", src) == []


def test_an_f_string_command_with_an_array_is_a_launch() -> None:
    src = """\
import subprocess


def ask(prompt):
    flags = ["-p", prompt]
    joined = " ".join(flags)
    return subprocess.run(f"claude {joined}", shell=False)
"""
    assert code("ask.py", src) == [("claude-cli-print", 5, 7)]


def test_a_rebinding_starts_the_array_afresh() -> None:
    src = """\
import subprocess


def probe(prompt):
    argv = ["-p", prompt]
    argv = ["--version"]
    return subprocess.run(["claude", *argv])
"""
    assert code("probe.py", src) == []


# ---------------------------------------------------------------- F12b, shell arrays
GEMINI = """\
#!/usr/bin/env bash
flags=(
  --output-format json
)
flags+=(--prompt "$TASK")
gemini "${flags[@]}"
"""


def test_a_shell_array_is_expanded_and_the_finding_sits_on_the_mode_line() -> None:
    assert shell(GEMINI) == [("gemini-cli-prompt", 5)]


def test_tools_off_in_a_shell_array_is_a_negative() -> None:
    src = 'args=(\n  -p "$PROMPT"\n  --tools ""\n)\nexec claude "${args[@]}"\n'
    assert shell(src) == []


def test_a_shell_array_reset_before_the_launch_drops_the_old_words() -> None:
    src = 'args=(-p "$PROMPT")\nargs=(--version)\nclaude "${args[@]}"\n'
    assert shell(src) == []


def test_a_shell_array_assigned_after_the_launch_does_not_count() -> None:
    src = 'claude "${args[@]}"\nargs=(-p "$PROMPT")\n'
    assert shell(src) == []


# ---------------------------------------------------------------- F12c, Qwen Code
def test_qwen_with_its_headless_flag_is_a_launch() -> None:
    assert shell('qwen -p "$PROMPT" --approval-mode yolo\n') == [("qwen-code-prompt", 1)]


# ---------------------------------------------------------------- F12d, Qwen Code positional
def test_qwen_with_a_positional_prompt_runs_once_and_is_a_launch() -> None:
    """Qwen Code routes a positional prompt without -i to its one-shot path (ADR-0045 F12d)."""
    assert shell('exec qwen "$PROMPT" --approval-mode yolo\n') == [("qwen-code-prompt", 1)]


def test_the_positional_finding_sits_on_the_executable_line() -> None:
    src = 'qwen \\\n  "$PROMPT" \\\n  --approval-mode yolo\n'
    assert shell(src) == [("qwen-code-prompt", 1)]


def test_a_positional_prompt_with_prompt_interactive_stays_interactive() -> None:
    assert shell('qwen "$PROMPT" --prompt-interactive --approval-mode yolo\n') == []


def test_a_positional_prompt_with_the_short_interactive_flag_stays_interactive() -> None:
    assert shell('qwen "$PROMPT" -i\n') == []


def test_prompt_interactive_with_a_value_stays_interactive() -> None:
    assert shell('qwen "$PROMPT" --prompt-interactive="go on"\n') == []


def test_a_qwen_subcommand_is_not_a_prompt() -> None:
    assert shell("qwen mcp list\n") == []


def test_a_prompt_after_leading_flags_is_left_out() -> None:
    """Telling a flag's value from the prompt needs each flag's arity, so this form is left out."""
    assert shell('qwen --model m "$P"\n') == []


def test_a_positional_prompt_in_a_command_string_is_a_launch() -> None:
    src = "import subprocess\n\nsubprocess.run(\"qwen 'fix the tests' --approval-mode yolo\")\n"
    assert code("run.py", src) == [("qwen-code-prompt", 3, 3)]


def test_a_positional_prompt_in_an_argument_list_is_left_out() -> None:
    src = 'import subprocess\n\ndef go(prompt):\n    subprocess.run(["qwen", prompt])\n'
    assert code("run.py", src) == []


def test_a_cli_without_a_positional_entry_keeps_its_listed_modes_only() -> None:
    assert shell('claude "$PROMPT"\n') == []
