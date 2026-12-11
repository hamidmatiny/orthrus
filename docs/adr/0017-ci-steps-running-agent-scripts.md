# ADR-0017: CI steps that run an in-repository agent script (K3, third clause)

## Context

ADR-0002 K3 counts a CI job step as `ci_agent` when it runs an agent. The third clause covers a `run:` step that executes a script which is itself a K1 agent in the same repository, for example `run: python agents/nightly.py` or `run: blog/pipeline/draft.sh`. That script may itself launch an agent CLI (ADR-0016). Up to F02, the CI detector (ADR-0005) matched only known actions and agent-CLI commands in `run:` steps, so this clause was never reported. Two cases are missed this way: one dev positive (`ci`) and one dev-2 positive. This is fix F03 of Phase 5 (operator decision, 2026-12-11: its own fix with its own delta line).

## Options considered

1. **Link after all files are scanned (chosen).** Collect workflows during the scan. When every file has its K1 findings, read each `run:` step's commands with the ADR-0016 shell word splitter. Take the words that name a file the K1 detectors read: `.py`, the shell suffixes, any tree-sitter grammar suffix, and `python -m pkg.mod` as `pkg/mod.py` or `pkg/mod/__main__.py`. Join each path to the step's `working-directory` (or the job's `defaults.run.working-directory`) and normalise it. If the path is a file with a K1 finding, report one `ci_agent` at the `run:` line. This is the same link the k8s detector already makes from a container command to a K1 file (ADR-0005).
2. **Match script names by pattern** (`agent`, `bot`, `llm` in the path). Rejected. It reports scripts that are not agents, misses agents with plain names, and depends on one repository's naming style.
3. **Execute or resolve the workflow** (matrix expansion, `env` substitution, called workflows). Rejected. It needs a model of GitHub Actions far beyond static reading, and it would follow values the repository controls.

## Decision

Option 1.
- **What is reported.** A step is reported once, at its `run:` line. A step that already carries a K3 finding (an action or an agent-CLI command, ADR-0005, ADR-0016) is not reported twice.
- **What the finding carries.** It inherits the K1 finding's framework and tools. Its credentials come from the step's `secrets.*` references, as for other K3 findings. Its notes say which script it runs.
- **Hostile paths (§0.8).** A path that is absolute, contains `$`, or normalises outside the repository (`..`) is ignored, never resolved on disk. The link is a lookup in the scan's own K1 results, so no file outside the scan is read and no symlink is followed.
- **The working directory** is used only when it is a literal string. An expression (`${{ … }}`) leaves the path relative to the repository root.

## Consequences

- dev `ci` and one dev-2 positive are found. No dev or dev-2 stratum loses F1 (see the F03 line in `bench/results/dev_deltas.jsonl`).
- A script found only through an interpreter wrapper the splitter does not read (`bash -c "python x.py"`, a `make` target, an npm script name) is missed. So is a script whose K1 agent the K1 detectors do not see.
- A step that runs a K1 file only as a test or a linter target (`pytest agents/x.py`, `ruff agents/x.py`) would be reported. No dev or dev-2 case does this today. If one appears, F06 (precision) handles it.
- Reusable workflows and composite actions in the repository are not followed.

## Sources

- GitHub Docs, "Workflow syntax for GitHub Actions" (`jobs.<job_id>.steps[*].run`, `working-directory`, `defaults.run`), https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions, accessed 2026-12-11.
- Python documentation, "Command line and environment" (`-m module`), https://docs.python.org/3/using/cmdline.html, accessed 2026-12-11.
- ADR-0002 (K3), ADR-0005 (CI and k8s detectors), ADR-0014 (fix protocol), ADR-0016 (shell word splitter).

## Status

Accepted, 2026-12-11.
