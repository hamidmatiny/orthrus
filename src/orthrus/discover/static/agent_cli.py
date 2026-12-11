"""K1 agent-CLI launches in scripts and code (ADR-0002 K1 "Agent CLI launches", ADR-0016).

A launch is a packaged agent CLI (``policy/surfaces/agent_clis.yaml``) run in one of its agent
modes: a mode flag anywhere in the command, a mode subcommand as its first positional word, or,
where the vendor documents it, a prompt piped on stdin. A launch whose tools are all turned off
(``--tools ""``) is a D2 negative and is not reported.

- Shell scripts: every command, found by ``shell.commands``. The finding sits on the line that
  names the mode (the executable's line for a piped prompt), as ADR-0002 anchors it.
- Code: a call whose positional arguments hold the executable (a string literal, or a name bound
  to one in the same file) and the mode, or a single string that is itself such a command. The
  finding spans the call.

Per-CLI knowledge is data; this module names no CLI.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

from orthrus.discover.static.finding import StaticFinding, anchor_text
from orthrus.discover.static.ir import Call, FileIR
from orthrus.discover.static.shell import Word, commands
from orthrus.policy.loader import PolicySet

POLICY = "surfaces/agent_clis.yaml"
SHELL_SUFFIXES = (".sh", ".bash", ".zsh")
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_WRAPPERS = frozenset({"npx", "sudo", "exec", "command", "env", "nohup", "time"})


@dataclass(frozen=True)
class AgentCli:
    id: str
    executable: str
    modes: tuple[str, ...]
    piped_stdin: bool
    tools_off: tuple[str, ...]
    framework: str | None
    provider: str


def load_clis(policy: PolicySet) -> tuple[AgentCli, ...]:
    return tuple(
        AgentCli(
            id=e["id"],
            executable=e["executable"],
            modes=tuple(e["modes"]),
            piped_stdin=bool(e["piped_stdin"]),
            tools_off=tuple(e.get("tools_off", ())),
            framework=e.get("framework"),
            provider=e.get("provider", "unknown"),
        )
        for e in policy.get(POLICY).entries
    )


def program(token: str) -> str:
    """The program a path names: ``/usr/local/bin/claude`` and ``C:\\bin\\claude.exe`` -> claude."""
    name = PureWindowsPath(PurePosixPath(token).name).name
    return name[:-4] if name.lower().endswith(".exe") else name


def cli_for(token: str, clis: Sequence[AgentCli]) -> AgentCli | None:
    name = program(token)
    return next((c for c in clis if c.executable == name), None)


def _is_flag_mode(cli: AgentCli, word: str) -> bool:
    return any(
        word == m or (m.startswith("--") and word.startswith(m + "="))
        for m in cli.modes
        if m.startswith("-")
    )


def mode_index(cli: AgentCli, args: Sequence[str]) -> int | None:
    """Index of the word in ``args`` (the words after the executable) that selects an agent mode."""
    first_positional = next((i for i, a in enumerate(args) if not a.startswith("-")), None)
    for i, a in enumerate(args):
        if _is_flag_mode(cli, a):
            return i
        if i == first_positional and a in cli.modes and not a.startswith("-"):
            return i
    return None


def tools_off(cli: AgentCli, args: Sequence[str]) -> bool:
    for i, a in enumerate(args):
        for flag in cli.tools_off:
            if a == flag + "=" or (a == flag and i + 1 < len(args) and args[i + 1] == ""):
                return True
    return False


def _strip_prefix(words: Sequence[Word]) -> list[Word]:
    out = list(words)
    while out and (_ASSIGNMENT.match(out[0].text) or out[0].text in _WRAPPERS):
        out = out[1:]
    return out


def launch_in_words(
    words: Sequence[Word], piped: bool, clis: Sequence[AgentCli]
) -> tuple[AgentCli, Word] | None:
    """(cli, the mode word) when the command launches an agent CLI in an agent mode; for a piped
    prompt, the executable's word."""
    rest = _strip_prefix(words)
    if not rest:
        return None
    cli = cli_for(rest[0].text, clis)
    if cli is None:
        return None
    args = [w.text for w in rest[1:]]
    if tools_off(cli, args):
        return None
    idx = mode_index(cli, args)
    if idx is not None:
        return cli, rest[1 + idx]
    if piped and cli.piped_stdin:
        return cli, rest[0]
    return None


def _finding(
    cli: AgentCli, path: str, start: int, end: int, anchor: str, name: str
) -> StaticFinding:
    return StaticFinding(
        kind="framework_agent",
        file=path,
        line_start=start,
        line_end=end,
        anchor=anchor,
        declared_name=name,
        framework=cli.framework,
        provider=cli.provider,
        autonomy="triggered",
        signature=cli.id,
        notes=("agent CLI launch",),
    )


def detect_shell(path: str, text: str, clis: Sequence[AgentCli]) -> list[StaticFinding]:
    lines = text.split("\n")
    out: list[StaticFinding] = []
    seen: set[tuple[str, int]] = set()
    for cmd in commands(text):
        hit = launch_in_words(cmd.words, cmd.piped, clis)
        if hit is None or (hit[0].id, hit[1].line) in seen:
            continue
        cli, word = hit
        seen.add((cli.id, word.line))
        anchor = anchor_text(lines, word.line, word.text)
        out.append(
            _finding(cli, path, word.line, word.line, anchor, f"{cli.executable}@{word.line}")
        )
    return out


def _call_launch(call: Call, ir: FileIR, clis: Sequence[AgentCli]) -> AgentCli | None:
    strings = [s for v in call.args for s in v.strings]
    # A command template passed as one string: "claude -p …".
    for s in strings:
        for cmd in commands(s):
            hit = launch_in_words(cmd.words, False, clis)
            if hit is not None:
                return hit[0]
    exes: list[tuple[AgentCli, str | None]] = []
    for s in strings:
        cli = cli_for(s, clis)
        if cli is not None:
            exes.append((cli, s))
    for v in call.args:
        for ident in v.identifiers:
            for bound in sorted(ir.bindings.get(ident.rsplit(".", 1)[-1], ())):
                cli = cli_for(bound, clis)
                if cli is not None:
                    exes.append((cli, None))
    for cli, literal in exes:
        args = [s for s in strings if s != literal]
        if not tools_off(cli, args) and mode_index(cli, args) is not None:
            return cli
    return None


def detect_code(
    ir: FileIR,
    lines: list[str],
    clis: Sequence[AgentCli],
    claimed: Sequence[tuple[int, int]] = (),
) -> list[StaticFinding]:
    out: list[StaticFinding] = []
    taken = set(claimed)
    for call in ir.calls:
        span = (call.line_start, call.line_end)
        if span in taken or not call.args:
            continue
        cli = _call_launch(call, ir, clis)
        if cli is None:
            continue
        taken.add(span)
        name = call.assigned or f"{cli.executable}@{call.line_start}"
        out.append(
            _finding(
                cli,
                ir.path,
                call.line_start,
                call.line_end,
                anchor_text(lines, call.line_start, call.anchor_token()),
                name,
            )
        )
    return out
