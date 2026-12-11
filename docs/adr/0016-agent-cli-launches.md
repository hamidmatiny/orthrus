# ADR-0016: agent-CLI launches in scripts and code

## Context

ADR-0002 K1 ("Agent CLI launches", operator decision 2026-12-10) labels code that launches a packaged agent CLI in an agent mode as a `framework_agent`:
- a non-interactive print or exec mode (`claude -p`, `codex exec`, `gemini -p`);
- an agent-protocol session (ACP);
- a prompt piped on stdin, where the vendor documents that this runs non-interactively.

One label goes on each agent-mode command written in the repository, anchored at the line that names the mode. A launch with every tool turned off is negative. K3 already reads the same CLIs in CI `run:` steps (ADR-0010 O5), from `type: cli` entries in `policy/surfaces/ci.yaml`.

Static discovery v1 never looked at shell scripts and never matched a launch in code. In dev-2's static-v1 score, 17 positive labels are packaged-CLI launches:
- 14 are `claude -p` in shell scripts, many inside `$(…)`;
- 3 are subprocess calls from Python and Go whose executable is a variable bound to the program name elsewhere in the file (an environment default, a struct field).

The operator's Phase 5 plan asks for an agent-CLI launch detector with the CLIs and modes in policy YAML, each citing vendor documentation.

## Options considered

### O1. Policy
- (a) Keep the CLIs in `ci.yaml` and add a second copy for code. Rejected: two lists would drift, and ADR-0002 made the code rule specifically to match K3.
- **(b) One file, `policy/surfaces/agent_clis.yaml`, read by both the K3 CI detector and the new K1 launch detector.** Each entry has:
  - `executable`;
  - `modes`: flags, or subcommands;
  - `piped_stdin`: whether the vendor documents a piped prompt as non-interactive;
  - `tools_off`: flags that turn every tool off when given an empty value;
  - `framework` and `provider`;
  - the vendor page it cites.

  The `type: cli` entries leave `ci.yaml`. The CLIs are claude, codex, gemini, copilot, agy and kimi. Kimi has no ADR-0007 framework name, so its findings carry none. **Chosen.**

### O2. Shell scripts
- (a) Regular expressions over lines. Rejected: prompts span lines inside quotes, and commands sit inside `$(…)` and after `VAR=` prefixes.
- **(b) A small word splitter, `shell.py`.**
  - It splits commands at `; & | ( )`, backticks and newlines, so `$(…)` starts a new command.
  - It keeps quoted text in one word, joins `\`-newline continuations, drops `#` comments, and records each word's line.
  - It never expands or runs anything, and it is a single linear pass over the text, which the scan's file-size limit already caps.
  - Leading `VAR=value` words and the wrappers `npx`, `sudo`, `exec`, `command`, `env`, `nohup` and `time` are skipped before the executable is read.

  Scripts are files ending `.sh`, `.bash` or `.zsh`. Those under test paths are skipped (ADR-0002 D2). **Chosen.**

### O3. What makes a launch
For the words after the executable (compared by program name, so `/usr/bin/claude` and `claude.exe` count), a launch needs one of:
- a mode flag anywhere, written as `--flag=value` or as a separate word;
- a mode subcommand as the **first positional** word, so `codex sandbox -- … exec` is not `codex exec`;
- a piped prompt, for a CLI with `piped_stdin: true`, when the command reads a pipe.

It is not a launch when a `tools_off` flag is given an empty value (`--tools ""`). **Chosen.**

### O4. Code
- (a) Only calls to known process APIs (`subprocess.run`, `exec.Command`, `spawn`, `ProcessBuilder`, …). Rejected: the list differs per language and library, and a call holding both a CLI's executable and one of its modes is already specific.
- **(b) Any call whose positional arguments hold the executable and a mode.**
  - The executable may be a string literal, or a name bound in the same file to a string that names the program. The IR records those bindings: assignments, keyed fields, keyword arguments, and string arguments of a call assigned to the name, such as an environment default `os.environ.get("BIN", "claude")`.
  - A single string argument that is itself such a command (`"claude -p …"`) counts too.
  - The finding spans the call, so the mode's line, which ADR-0002 anchors on, lies inside it.

  **Chosen.**
- (c) Follow values across files or through function parameters. Rejected for now: it needs inter-procedural analysis.

## Decision

Adopt O1(b), O2(b), O3 and O4(b). The detector is general:
- nothing in the code names a CLI or a repository;
- every CLI fact is in policy, with its vendor page;
- the same rule serves shell, Python, TS/JS, Go, Java and C#.

## Consequences

- The K3 CI detector gains gemini and kimi `run:` launches through the shared list. Its matching is unchanged.
- **Known limit: a repository's own agent CLI.** A launch of the repository's own CLI by its own code (`java -jar app.jar --print`) is not found. Its executable is not a packaged CLI, and knowing that a project's binary is an agent needs the K1 evidence in that project's code. Two dev-2 positives are of this kind, in `Zhu1Li/li-code` (`harbor/harbor_licode/agent.py` and `harbor/swebench_live/run_licode.py`). They stay missed. The operator decided on 2026-12-11 to leave them, rather than special-case one project's binary.
- **Files not scanned:** Makefiles, scripts without an extension, and scripts embedded in other files (Dockerfiles, `package.json` scripts) are not read as shell. Launches there are not found.
- Precision depends on a call or command holding both the program and a mode. Help text that shows `claude -p` as an example is not a call argument, so it is not matched in code. In a shell script, an `echo "run claude -p"` keeps the text in one quoted word, which is never read as a command.
- **dev-2 after this fix.** The detector reports two `claude -p` launches in one dev-2 repository that have no label. On reading, they look like launches ADR-0002 counts. They are reported to the operator as possible missing labels and are not relabelled in this fix.

## Sources

- Claude Code CLI reference (`-p`, `--print`, `--tools ""`): https://code.claude.com/docs/en/cli-reference (accessed 2026-12-11).
- Codex non-interactive mode (`codex exec`): https://learn.chatgpt.com/docs/non-interactive-mode (accessed 2026-12-11).
- Gemini CLI headless mode (`-p`, `--prompt`, piped stdin): https://google-gemini.github.io/gemini-cli/docs/cli/headless.html (accessed 2026-12-11).
- GitHub Copilot CLI programmatic reference (`-p`, `--prompt`, piped standard input): https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference (accessed 2026-12-11).
- Antigravity CLI headless mode (`-p`, `--print`, `--prompt`) and ACP (`agy acp`): https://antigravity.google/docs/cli/headless/ (accessed 2026-12-11).
- Kimi CLI command reference (`--print`, `kimi acp`, deprecated `--acp`): https://moonshotai.github.io/kimi-cli/en/reference/kimi-command.html (accessed 2026-12-11).
- ADR-0002 K1 and K3; ADR-0007 O7; ADR-0010 O5; ADR-0014; ADR-0015 O2.

## Status

Accepted, 2026-12-11 (operator instruction for Phase 5 Step 2: agent-CLI launch detector).
