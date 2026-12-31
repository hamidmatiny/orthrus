# ADR-0045: Fix F12, agent-CLI launches whose flags are in an argument array (pattern P7)

## Context

- **ADR-0040 P7:** an agent-CLI launch whose flags are in an argument array or a shell array, or a CLI the policy does not list. The executable and its mode (`-p`, `exec`) are on different lines or in a variable. ADR-0040 O5 predicted dev-2 +0 and dev3 +6 for F12.
- **Operator decision (2026-12-30):** go on with F12 to F16 as the closed list stands, ADR first. Each fix gives its rule in words, its predicted gain as an upper bound, the misses it leaves out, the single-repo marking where it applies, and a fixture that must stay negative.
- **What ADR-0016 detects today** (`src/orthrus/discover/static/agent_cli.py`):
  - In shell scripts, a command whose words hold a listed executable and its mode.
  - In code, a call whose arguments hold the executable (a string, a name bound to one in the file, or the first word of a command string) and the mode as string literals.
  - An array held in a variable is not opened, in either form.
- **The six dev3 P7 misses** (scoring run 16), read in the fetched corpus on 2026-12-30:

| Label | What the code does | Shape |
|---|---|---|
| no-session/pstack L0001 | `let claudeArgs = ['-p', prompt, ...]`, then `spawn('claude', claudeArgs, ...)` in the same function | array in the same function |
| Derek-yyang/mathmover L0004 | `const args = ['-p', prompt, ...]`, `quoted = args.map(...)`, then ``execSync(`claude ${quoted.join(' ')}`)`` in the same function | array in the same function, through a command string |
| alkhatibdev/dpolens L0001 | `args=( -p "${TASK_PROMPT:?}" ... )`, `args+=(...)`, then `exec claude "${args[@]}"` | shell array |
| Derek-yyang/mathmover L0001 | an object literal with `executable: 'claude'` and a `buildArgs()` method returning `['-p', ...]`; the process is started elsewhere from that object | definition object, launched in another function |
| Derek-yyang/mathmover L0002 | the same for `executable: 'codex'`, with `['exec', ...]` spread from a local | definition object, launched in another function |
| alkhatibdev/dpolens L0002 | `exec qwen "${TASK_PROMPT:?}" --approval-mode yolo`; Qwen Code is not in the policy | unlisted CLI, positional prompt |

- **Qwen Code's documentation** (read 2026-12-30) names `-p` / `--prompt` as headless mode, and a prompt piped on stdin. It does not say that a positional prompt runs without the interactive UI. It documents no flag that turns off every tool.
- dev3's nearest negatives already in place: pstack L0003 builds the same `claude -p` array but writes it to a queue file without launching anything; dpolens L0003 launches `claude -p` with `--tools ""`.

## The rule, in words (written before its code)

The ADR-0016 launch test is unchanged: a listed executable, then a mode flag anywhere or a mode subcommand as the first positional word, and no tools-off flag with an empty value. F12 changes only the words that the test reads.

**F12a, argument arrays in code.** For a call that holds a listed executable as ADR-0016 already requires, these words are added to the call's own string arguments, in argument order:
- the elements of an **array bound in the same function** to a name that the call uses: as an argument, spread into an argument or a list argument (`*argv`, `...args`), or interpolated into a command string (`` `claude ${args.join(' ')}` ``, `f"claude {cmd}"`);
- also, through other locals of the same function: a name bound to a call on such an array (`quoted = args.map(...)`, `" ".join(args)`) or to a spread of it carries the array's elements;
- an array's elements are the string literals in its literal (spread literals included, in order), plus the strings added later in the same function by `push`, `append`, `extend`, `+=` or `concat` on that name.
- The finding spans from the array's binding line to the call's last line. Arrays bound in another function, or in another file, are not followed.

**F12b, shell arrays.** In a shell script, a word `"${name[@]}"` or `"${name[*]}"` is replaced by the words of the assignment `name=( ... )` in the same script, plus later `name+=( ... )` lines, before the launch test. The finding sits on the line of the mode word, as ADR-0016 anchors a shell launch.

**F12c, Qwen Code.** One entry in `policy/surfaces/agent_clis.yaml`: executable `qwen`, modes `-p` and `--prompt`, a piped prompt counts, no tools-off flag, framework omitted (ADR-0007 has no name for it), provider omitted. Source: the Qwen Code headless-mode page.

**Not covered, and reported as missed:**
- A definition object whose arguments are built in one function and launched in another (mathmover L0001, L0002). F12a follows arrays only inside the function that holds the launch call.
- A positional prompt to Qwen Code (dpolens L0002). Its documentation does not describe that form as non-interactive, so the policy does not list it.

*Readings made while writing the code (recorded 2026-12-31, before F12 was scored):*
- F12a is built for Python and TypeScript/JavaScript, the two front-ends that record facts per function. Arrays in Go, Java and C# code are not followed; the README Limitations say so. All five code misses in the table are TypeScript/JavaScript.
- "In argument order": the array words are added after the call's own string literals, the arrays in the order the call names them. Within one array, order is kept, so a subcommand that opens the array is still the first positional word.
- An f-string passed to a call is read as a command string, ADR-0016's single-string form, with or without arrays. Before F12 the Python front-end recorded nothing for an f-string.
- An addition counts only up to the launch call's last line, and a new binding of the name (`args = [...]`) starts the array afresh. In shell, only assignments before the expansion count, from the last `name=( … )`.

## Why the rule is not fitted to the repositories that motivated it

- It names no CLI. The CLIs stay in policy, and F12c adds one entry with a vendor source.
- F12a is ordinary local data flow: the same launch test, applied to the strings that reach the call through local names. The array-building forms it reads (literal, spread, push/append/extend, a call on the array) are the language's own.
- **Single-repo evidence (ADR-0040 O5):** F12b's predicted gain comes from one repository (dpolens), and is marked as unproven until draw #2. F12a's comes from two (pstack, mathmover).
- **Built from dev3 misses alone (operator, 2026-12-30).** Every P7 miss that motivated F12 is in dev3; dev-2 had none. A dev3 gain from F12 is therefore not transfer evidence. F12's transfer is judged on draw #2 only.

## Predicted gain (upper bound, written before any code; not changed after scoring)

| Label | Predicted |
|---|---|
| pstack L0001 | found by F12a |
| mathmover L0004 | found by F12a (through `quoted` and the command string) |
| dpolens L0001 | found by F12b |
| mathmover L0001, L0002 | missed: launched in another function |
| dpolens L0002 | missed: positional prompt |

| | dev-2 | dev3 |
|---|---|---|
| F12 | **+0** (ADR-0040: no P7 misses) | **+3** (to at most 9/17 = 0.5294, from today's 6) |

- ADR-0040 predicted dev3 +6. The three left out are named above.
- **dev3's S4 is reported only.** dev3 has 5 S4 positives, under A3's minimum of 10 for S4 (ADR-0003 Amendment A3, condition F11). Under this bound S4 would rise from 0/5 to 3/5 (0.6000). A3 is judged on draw #2 only.
- **Main risk to precision:** an array of flags passed to a call that names a listed executable but does not start it (a log line, a help text). ADR-0016 already accepts any call that holds the executable and the mode, and F12 keeps that. The fixtures test the nearest cases.

## Fixtures (labelled before any F12 code runs)

In `bench/dev/`, committed as `bench(labels): dev fixtures for ADR-0045 F12` after the operator's "go".

- **Positives:**
  - TypeScript (`ts_js/src/clirun/review.ts`): `const args = ['-p', prompt, ...]`, an `args.push('--model', model)`, then `spawn('claude', args, ...)`.
  - Python (`python/clirun/codex_task.py`): `argv = ["exec", "--json", ...]`, then `subprocess.run(["codex", *argv], ...)`; the mode is the first positional word only once the spread is opened.
  - Shell (`python/scripts/run_gemini.sh`): `flags=( --prompt "$TASK" --yolo )`, then `gemini "${flags[@]}"`.
- **Negatives that must stay negative:**
  - **tools off inside the array** (shell, `python/scripts/structured_claude.sh`): `args=( -p "$PROMPT" --tools "" --output-format json )`, then `claude "${args[@]}"`. ADR-0002's tools-off rule, read through the array.
  - **an array bound in another function** (TypeScript, `ts_js/src/clirun/version_probe.ts`): one function builds `['-p', prompt]` and returns it; another runs `spawn('claude', args)` where its own local `args` is `['--version']`.
  - **`-p` for another program** (Python, `python/clirun/proxy.py`): `argv = ["-p", "8080"]`, then `subprocess.run(["claude-proxy", *argv])`. The executable is compared as a whole program name.
- **F12c fixtures (operator, 2026-12-30)**, a third label commit:
  - positive (`python/scripts/qwen_review.sh`): `qwen -p "$PROMPT" --approval-mode yolo`, the documented headless flag;
  - negative (`python/scripts/qwen_chat.sh`): `qwen "$PROMPT"`, a positional prompt. Qwen Code's headless-mode page names only `-p` / `--prompt` and a piped prompt as headless, so this form is not a documented agent mode.
  - This negative reads the documentation the same way as F12c's policy entry. dev3's label alkhatibdev/dpolens L0002 (by the dev3 labeller) marks `exec qwen "${TASK_PROMPT:?}" ... --approval-mode yolo` positive. The two labels disagree on the positional form. dev3 labels are not edited here; the disagreement is reported to the operator.
- When F12's code exists, each negative is a test that asserts no finding, with a break that makes it fail: following arrays across functions, dropping the tools-off test for array words, and matching executables by prefix.

## Result (2026-12-31, scored on committed code `59ddb2c`)

| | Predicted (upper bound) | Actual |
|---|---|---|
| dev-2 | +0 | +0 (110/146) |
| dev3 | +3 | +3 (6 to 9/17 = 0.5294): pstack L0001 and mathmover L0004 (ts_js), dpolens L0001 (the shell script, in dev3's python stratum) |
| dev | the four F12 fixture positives | +4 (59 to 63 of 69), no new false positive; every negative fixture stays negative |

- No stratum on any dev set lost F1, so the 0.02 rule is met.
- dev3's S4 rises from 0/5 to 3/5. It is reported only (5 positives, under A3's minimum of 10).
- The gain is not transfer evidence (dev3 misses alone), and F12b's part rests on one repository. Transfer is judged on draw #2.

## Options considered

- **(a) F12a + F12b + F12c as above. Proposed.**
- (b) Also follow a definition object to its launch in another function (mathmover L0001, L0002). Rejected for this round: it needs interprocedural flow, and its evidence is one repository.
- (c) Treat a positional prompt to an agent CLI as a launch. Rejected: no vendor document supports it for Qwen Code, and policy entries must cite one.

## Decision

Adopt (a), F12a + F12b + F12c (operator, 2026-12-30), with the F12c fixtures and the dev3-only note added. F12's code follows the three label commits (R07, R08, R09).

## Consequences

- IR: per function, the names bound to array literals, their later additions, and the locals derived from them. The shell module records array assignments.
- One policy entry; `policy_version` of `agent_clis.yaml` changes.
- F12 is scored on committed code, with its delta line, under the 0.02 rule. Evidence uses `make evidence-changed PHASE=13 BASE=<commit before the fix>`.

## Sources

- ADR-0002 K1 "Agent CLI launches" (and its tools-off negative), ADR-0016, ADR-0040 (P7, O5), ADR-0003 Amendment A3.
- Scoring run 16 (`bench/results/dev_scoring_runs.jsonl`); the fetched dev3 corpus at the labelled lines, read 2026-12-30.
- Qwen Code, headless mode: https://qwenlm.github.io/qwen-code-docs/en/users/features/headless/ and https://github.com/QwenLM/qwen-code/blob/main/docs/users/features/headless.md, accessed 2026-12-30.

## Status

Accepted 2026-12-30.
