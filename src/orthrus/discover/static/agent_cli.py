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

ADR-0045 F12 adds the words of arrays: in code (Python and TypeScript/JavaScript), the elements
of an array bound in the same function to a name the call uses (as an argument, a spread or an
interpolation), through derived locals; in shell scripts, ``"${name[@]}"`` replaced by the
script's ``name=( … )`` and ``name+=( … )`` words. Such a finding starts at the array.

ADR-0045 F12d: where the policy gives a CLI ``positional_prompt``, a first word after the
executable that is neither a flag nor one of its subcommands is a one-shot prompt, unless a word
is one of its interactive flags. It is read wherever words come in order (shell commands and
command strings); the finding sits on the executable's word, as for a piped prompt.

Per-CLI knowledge is data; this module names no CLI.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from orthrus.discover.static.finding import StaticFinding, anchor_text
from orthrus.discover.static.ir import ArrayBind, Call, FileIR
from orthrus.discover.static.shell import ArrayAssign, Word, array_assigns, commands
from orthrus.policy.loader import PolicySet

POLICY = "surfaces/agent_clis.yaml"
SHELL_SUFFIXES = (".sh", ".bash", ".zsh")
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_WRAPPERS = frozenset({"npx", "sudo", "exec", "command", "env", "nohup", "time"})
_EXPAND = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\[[@*]\]\}")


@dataclass(frozen=True)
class AgentCli:
    id: str
    executable: str
    modes: tuple[str, ...]
    piped_stdin: bool
    tools_off: tuple[str, ...]
    framework: str | None
    provider: str
    positional: Positional | None = None
    requires: tuple[str, ...] = ()  # ADR-0049 F16: words the launch must hold (-jar)


@dataclass(frozen=True)
class Positional:
    """ADR-0045 F12d: a positional prompt runs once unless an interactive flag is given."""

    interactive: tuple[str, ...]
    subcommands: frozenset[str]


def _positional(entry: Mapping[str, Any]) -> Positional | None:
    spec = entry.get("positional_prompt")
    if not isinstance(spec, Mapping):
        return None
    return Positional(
        interactive=tuple(spec["interactive"]), subcommands=frozenset(spec["subcommands"])
    )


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
            positional=_positional(e),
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


def positional_prompt(cli: AgentCli, args: Sequence[str]) -> bool:
    """ADR-0045 F12d: the first word is a prompt (not a flag, not a subcommand) and no word asks
    for the interactive session."""
    pos = cli.positional
    if pos is None or not args:
        return False
    first = args[0]
    if first.startswith("-") or first in pos.subcommands:
        return False
    return not any(
        a == flag or (flag.startswith("--") and a.startswith(flag + "="))
        for a in args
        for flag in pos.interactive
    )


def has_required(cli: AgentCli, args: Sequence[str]) -> bool:
    """ADR-0049 F16: every word the CLI requires (``-jar``) is in the launch."""
    return all(r in args for r in cli.requires)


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
    if not has_required(cli, args):  # ADR-0049 F16
        return None
    idx = mode_index(cli, args)
    if idx is not None:
        return cli, rest[1 + idx]
    if positional_prompt(cli, args):
        return cli, rest[0]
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


def expand_arrays(words: Sequence[Word], text_arrays: Sequence[ArrayAssign]) -> list[Word]:
    """ADR-0045 F12b: each ``"${name[@]}"`` word replaced by the words of the script's
    assignments to ``name`` before it, from the last ``name=( … )`` on."""
    out: list[Word] = []
    for w in words:
        m = _EXPAND.fullmatch(w.text)
        if m is None:
            out.append(w)
            continue
        found: list[Word] = []
        for a in text_arrays:
            if a.name == m.group(1) and a.line < w.line:
                if a.resets:
                    found = []
                found += a.words
        out += found
    return out


def detect_shell(path: str, text: str, clis: Sequence[AgentCli]) -> list[StaticFinding]:
    lines = text.split("\n")
    out: list[StaticFinding] = []
    seen: set[tuple[str, int]] = set()
    assigns = array_assigns(text)
    for cmd in commands(text):
        hit = launch_in_words(expand_arrays(cmd.words, assigns), cmd.piped, clis)
        if hit is None or (hit[0].id, hit[1].line) in seen:
            continue
        cli, word = hit
        seen.add((cli.id, word.line))
        anchor = anchor_text(lines, word.line, word.text)
        out.append(
            _finding(cli, path, word.line, word.line, anchor, f"{cli.executable}@{word.line}")
        )
    return out


def _binds(ir: FileIR, call: Call, name: str, before: int) -> list[ArrayBind]:
    """The bindings of ``name`` in the call's function up to line ``before``, from the last one
    that starts the array afresh."""
    binds = sorted(
        (
            b
            for b in ir.arrays
            if b.scope == call.scope and b.func == call.func and b.name == name and b.line <= before
        ),
        key=lambda b: b.line,
    )
    starts = [i for i, b in enumerate(binds) if b.resets]
    return binds[starts[-1] :] if starts else binds


def array_words(
    ir: FileIR, call: Call, name: str, before: int, seen: frozenset[str] = frozenset()
) -> tuple[list[str], int | None]:
    """ADR-0045 F12a: the words an array named ``name`` holds at the call, through derived
    locals, and the first line they come from."""
    words: list[str] = []
    first: int | None = None
    for b in _binds(ir, call, name, before):
        first = b.line if first is None else min(first, b.line)
        for kind, val in b.items:
            if kind == "w":
                words.append(val)
            elif val not in seen and val != name:
                sub, line = array_words(ir, call, val, b.line, seen | {name})
                words += sub
                if line is not None:
                    first = min(first, line)
    return words, first


def _used_arrays(call: Call, ir: FileIR) -> tuple[list[str], int | None]:
    """The words of every array the call's arguments name, in argument order."""
    words: list[str] = []
    first: int | None = None
    done: set[str] = set()
    for v in call.args:
        for name in (*v.contains, v.ref, *v.identifiers, *v.interpolated):
            if not name or "." in name or name in done:
                continue
            done.add(name)
            sub, line = array_words(ir, call, name, call.line_end)
            if sub:
                words += sub
                first = line if first is None or line is None else min(first, line)
    return words, first


def _call_launch(call: Call, ir: FileIR, clis: Sequence[AgentCli]) -> tuple[AgentCli, int] | None:
    """(cli, the finding's first line) when the call launches an agent CLI in an agent mode."""
    strings = [s for v in call.args for s in v.strings]
    templates = [v.template for v in call.args if v.template]
    extra, first = _used_arrays(call, ir)
    start = min(call.line_start, first) if extra and first is not None else call.line_start
    # A command template passed as one string: "claude -p …"; ADR-0045: plus array words.
    for s in (*strings, *templates):
        for cmd in commands(s):
            hit = launch_in_words(cmd.words, False, clis)
            if hit is not None:
                return hit[0], call.line_start
            if extra:
                more = [*cmd.words, *(Word(t, call.line_start) for t in extra)]
                hit = launch_in_words(more, False, clis)
                if hit is not None:
                    return hit[0], start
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
        if not has_required(cli, [*args, *extra]):
            continue
        if not tools_off(cli, args) and mode_index(cli, args) is not None:
            return cli, call.line_start
        if extra:
            args = [*args, *extra]
            if not tools_off(cli, args) and mode_index(cli, args) is not None:
                return cli, start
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
        hit = _call_launch(call, ir, clis)
        if hit is None:
            continue
        cli, start = hit
        taken.add(span)
        name = call.assigned or f"{cli.executable}@{call.line_start}"
        out.append(
            _finding(
                cli,
                ir.path,
                start,
                call.line_end,
                anchor_text(lines, call.line_start, call.anchor_token()),
                name,
            )
        )
    return out
