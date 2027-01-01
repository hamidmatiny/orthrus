# ADR-0046: Fix F13, MCP client configs named by an explicit reference (pattern P5)

## Context

- **ADR-0040 P5:** an MCP client config referenced explicitly, not at a default location: `claude -p --mcp-config <path>`, or a plugin manifest that names the file. ADR-0040 O5 predicted dev-2 +3 and dev3 +1 for F13.
- **What K2 detects today** (`src/orthrus/discover/static/mcp.py`, ADR-0010 O4): a file whose path ends in one of the locations in `policy/surfaces/mcp_clients.yaml`. A file at any other path is never read, even when a script or manifest in the same repository names it.
- **The four P5 misses**, read in the fetched corpora on 2026-12-31:

| Label | What the code does | Shape |
|---|---|---|
| tryethernal/ethernal L0015, L0016 (dev-2) | `blog/pipeline/draft.sh`: `SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"`, `MCP_CONFIG="$SCRIPT_DIR/mcp.json"`, then `claude -p "…" --mcp-config "$MCP_CONFIG"` | CLI flag, path through a script-directory variable |
| tryethernal/ethernal L0017 (dev-2) | `tweet-pipeline/draft.sh`: the same, for `tweet-pipeline/mcp.json` | the same |
| kongxiaoan/kdev L0001 (dev3) | `.cursor-plugin/plugin.json` at the repository root holds `"mcpServers": "./mcp.json"` | plugin manifest naming the file |

- **Vendor documentation** (read 2026-12-31):
  - Claude Code CLI reference: `--mcp-config` "Load MCP servers from JSON files or strings (space-separated)", for example `claude --mcp-config ./mcp.json`.
  - GitHub Copilot CLI command reference: `--additional-mcp-config` adds an MCP server for the session. It takes "a JSON string or a file path (prefix with `@`)". A relative `@file` path "resolves against the session working directory".
  - Claude Code plugins reference: the manifest is `.claude-plugin/plugin.json` under the plugin root. `mcpServers` is a "Path, object, or array of either"; a path is "relative to the plugin root and must start with `./`". `.mcp.json` at the plugin root is loaded as well.
  - Cursor plugins reference (served at docs.grok.com, product now named Grok Build): the manifest is `.cursor-plugin/plugin.json`. `mcpServers` is a "Path to MCP config file, inline MCP server config, or an array of either. Overrides default `mcp.json` discovery." Manifest paths are relative, with no `..` and no absolute paths.
  - Gemini CLI and Codex document no flag that takes an MCP config path. They are not covered.

## The rule, in words (written before its code)

A JSON file in the scan is read as an MCP client config when an explicit reference in the same scan names it. Its server entries are then reported exactly as K2 reports a file at a documented location, using the format, server key and framework of the client the reference belongs to.

**F13a, a CLI flag.** A shell-script command (ADR-0016's word stream, with ADR-0045's shell arrays expanded) whose executable has a policy entry with an MCP config flag. The command does not have to be in an agent mode, because the client reads the file either way.
- The flag's value is taken from `--flag=value` or from the next word. For a flag that the vendor documents as taking several paths (`--mcp-config`), every following word up to the next flag is a value.
- Where the vendor gives a file prefix (Copilot's `@`), only values with it are paths. A value starting with `{` is an inline JSON config and is left out.
- `$NAME` or `${NAME}` in the value is replaced by the script's own earlier simple assignment `NAME=…`, read from the top down. A name bound to the script's own directory (`$(dirname "$0")`, `$(dirname "${BASH_SOURCE[0]}")`, either one inside `$(cd … && pwd)`) stands for the script's directory. Any other unresolved name leaves the value out.
- A relative path that does not start from the script's directory is resolved against the scan root first, then against the script's directory. The working directory at run time cannot be known statically, so the first of these that names a file in the scan is used.
- The referenced file must exist in the scan, must resolve inside the scan root (CLAUDE.md §0.8: no `..` escape, no absolute path, no symlink out of the root), and must end in `.json`.

**F13b, a plugin manifest.** A file at `.claude-plugin/plugin.json` or `.cursor-plugin/plugin.json`, at any depth. The plugin root is the directory that holds the manifest's folder.
- Its `mcpServers` value is read when it is a path string, or an array, from which only the path strings are read.
- A path must be relative (Claude Code's `./` form or Cursor's relative form), must end in `.json`, and is resolved against the plugin root. The same inside-root and must-exist checks apply.

**Every reference is policy data**, in a new `policy/surfaces/mcp_references.yaml` with its own schema. Each entry gives:
- a CLI's executable, flag, file prefix and whether several values are allowed; or a manifest path and field;
- the `mcp_clients.yaml` entry whose format, server key and framework the referenced file takes;
- a source.

The entries in this round:
- `claude --mcp-config` (client `claude-code-project`);
- `copilot --additional-mcp-config @…` (client `copilot-cli`);
- the Claude Code plugin manifest (client `claude-code-project`);
- the Cursor plugin manifest (client `cursor`).

A file that is already a documented location is reported once only, as today.

**Not covered, and reported as missed:**
- **Inline configs:** a JSON string passed to the flag, and an inline `mcpServers` object in a plugin manifest. These are not a file named by reference, so they fall outside P5.
- **A plugin's default file** (`.mcp.json` / `mcp.json` at the plugin root) when the manifest names nothing. That is default discovery, not an explicit reference, so it falls outside P5. Claude Code's `.mcp.json` is already a documented location wherever it sits.
- References in Python, TypeScript or other code (`spawn('claude', ['--mcp-config', path])`), and in CI `run:` steps. F13a reads shell scripts only.
- A path built from a variable other than the script's directory or a plain assignment (for example `$TMPDIR`, a function's output, or an environment variable set outside the script).

*Readings made while writing the code (recorded 2026-12-31, before F13 was scored):*
- **Test paths.** A shell script or plugin manifest under a test path (ADR-0002 D2) is not read for references, as shell scripts there are not read for launches. A referenced file is read wherever it sits, as a documented-location file is today. The Predicted-gain section's sentence on test paths means this.
- **Duplicates.** Each referenced file is read once. When several references name it, the first in sorted order gives the finding's signature. A file that already matches a documented location is left to that detector.
- **Signatures.** A finding from a reference carries the reference's policy id (for example `claude-cli-mcp-config`), with the named client's framework.
- **An assignment whose value cannot be resolved** clears any earlier value of that name, so a later `$NAME` is not read from a stale assignment.

## Why the rule is not fitted to the repositories that motivated it

- It names no repository's file. The flags and manifests are the vendors' documented ones, held in policy with sources, and include two that no dev set uses (Copilot's flag and the Claude Code manifest).
- The path handling is ordinary shell reading: simple assignments, and the script-directory idiom that the shell manual's `$0` and `BASH_SOURCE` give.
- **Single-repo evidence (ADR-0040 O5):** F13a's predicted gain comes from one repository (ethernal), and F13b's from one (kdev). Both are marked unproven until draw #2.
- F13 was built from one dev-2 and one dev3 repository, so a gain on either is not transfer evidence. Transfer is judged on draw #2.

## Predicted gain (upper bound, written before any code; not changed after scoring)

| Label | Predicted |
|---|---|
| ethernal L0015, L0016 | found by F13a (`$SCRIPT_DIR/mcp.json` from `blog/pipeline/draft.sh`) |
| ethernal L0017 | found by F13a (`tweet-pipeline/draft.sh`) |
| kdev L0001 | found by F13b |

| | dev-2 | dev3 |
|---|---|---|
| F13 | **+3** (to at most 113/146 = 0.7740, from today's 110) | **+1** (to at most 11/17 = 0.6471, from today's 10) |

- ADR-0040's bound was dev-2 +3 and dev3 +1. F13 leaves none of those four out.
- **dev:** the six fixture positives are L0025 to L0030 in `bench/dev/mcp_config`. Two of them, the K1 launches L0025 and L0027, are found by today's code, so R11 counts them. F13 adds at most the four K2 entries, L0026 and L0028 to L0030. The four negatives, L0031 to L0034, stay negative.
- **The four labels are surface S1b** ("MCP config by reference", ADR-0003 Amendment A3), which A3 always reports only. F13 moves no judged surface; it moves total recall only.
- **Other references in the dev sets** (searched 2026-12-31). These are the cases where the rule could add findings beyond the four labels:
  - ResearchPilot-Skills (dev3): `.claude-plugin/plugin.json` names `./.mcp.json`, which is already a documented location, so it is reported once, as today.
  - dpolens (dev3): its Claude Code plugin manifest has an inline `mcpServers` object, and its Cursor plugin names no file. F13 reads neither, so dpolens L0006 and L0008 are unaffected.
  - mathmover (dev3): `--mcp-config` appears only in TypeScript code and comments, which F13a does not read.
  - ethernal's `.claude/references/MARKETING.md`: documentation, not read.
- **Main risk to precision:** config copies named only in documentation, and example files named by a script that is itself an example. F13 reads shell scripts and manifests only, never Markdown. Test paths stay negative under ADR-0002's test rule, as for any K2 file.

## Fixtures (labelled before any F13 code runs)

These go in `bench/dev/mcp_config/`, committed as `bench(labels): dev fixtures for ADR-0046 F13` after the operator's "go".

- **Positives:**
  - F13a, `claude`: `pipelines/nightly/run.sh` binds `HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"`, then runs `claude -p "$PROMPT" --mcp-config "$HERE/servers.json"`. Its server entry in `pipelines/nightly/servers.json` is K2 positive, and the launch itself is K1 positive.
  - F13a, `copilot`: `scripts/copilot_review.sh` runs `copilot -p "$PROMPT" --additional-mcp-config @config/review-mcp.json`, a path relative to the scan root. Its entry in `config/review-mcp.json` is K2 positive, and the launch is K1 positive.
  - F13b, Cursor: `plugins/linter/.cursor-plugin/plugin.json` holds `"mcpServers": "./servers/lint.json"`. The entry in `plugins/linter/servers/lint.json` is K2 positive.
  - F13b, Claude Code: `plugins/notes/.claude-plugin/plugin.json` holds `"mcpServers": ["./mcp/notes.json"]`. The entry in `plugins/notes/mcp/notes.json` is K2 positive.
- **Negatives that must stay negative:**
  - **named only in documentation:** `docs/agents.md` says to run `claude -p --mcp-config docs/examples/agent-mcp.json`. The entry in `docs/examples/agent-mcp.json` is negative.
  - **the flag for a program that is not a listed client:** `scripts/proxy.sh` runs `mcp-proxy --mcp-config ./proxy/servers.json`. The entry in `proxy/servers.json` is negative.
  - **a manifest outside the documented folder:** `extensions/legacy/plugin.json` holds `"mcpServers": "./legacy-mcp.json"`. The entry in `extensions/legacy/legacy-mcp.json` is negative.
  - **a commented-out launch:** `scripts/old_run.sh` has `# claude -p --mcp-config ./old/mcp.json`. The entry in `old/mcp.json` is negative.
- In code, each negative is a test asserting no finding, with a break that makes it fail:
  - reading Markdown;
  - comparing the executable by prefix, or dropping the executable check;
  - accepting `plugin.json` in any folder;
  - reading comments.
- Unit tests, also with breaks, cover:
  - a path escaping the scan root (`../`);
  - an absolute path;
  - an inline JSON value;
  - a missing file;
  - an unresolved variable;
  - Copilot's `@` prefix;
  - a documented-location file named by reference, reported once.

## Result (2026-12-31, scored on committed code `aea4e61`, scoring runs 33 and 34)

| | Predicted (upper bound) | Actual |
|---|---|---|
| dev-2 | +3 | +3 (110 to 113/146 = 0.7740): ethernal L0015, L0016, L0017 |
| dev3 | +1 | +1 (10 to 11/17 = 0.6471): kdev L0001 |
| dev | the four K2 fixture entries | +4 (66 to 70 of 76), no new false positive; every negative fixture stays negative |

- No stratum on any dev set lost F1, so the 0.02 rule is met.
- Both halves are single-repo evidence and not transfer evidence; the labels are S1b, reported only. Transfer is judged on draw #2.

## Options considered

- **(a) F13a + F13b as above, explicit references only. Adopted.**
- (b) Also read a plugin's default file and inline manifest entries. Rejected for this round. They are default discovery, not P5's explicit reference, so they are not in ADR-0040's closed list. They would also change the result on dev3 labels that the dev3 labeller marked negative (dpolens L0006, L0008), which this ADR reports to the operator as a label question instead.
- (c) Read every `mcp.json`-like file anywhere. Rejected: it reports templates and copies, the D2 negatives, and ADR-0010 O4 chose documented locations for that reason.

## Decision

Adopt (a) (operator, 2026-12-31). F13's code follows its label commit and relabel line (R11).

## Consequences

- A second pass in the static scan: references are gathered from shell scripts and plugin manifests, then each referenced file is parsed with the named client's spec.
- One new policy file with its schema, and the K2 path-safety checks applied to every referenced path.
- F13 is scored on committed code, with its own delta line, under the 0.02 rule. Evidence uses `make evidence-changed PHASE=13 BASE=<commit before the fix>`.

## Sources

- ADR-0002 K2 and D2, ADR-0010 O4, ADR-0016, ADR-0045 (shell arrays), ADR-0040 (P5, O5), ADR-0003 Amendment A3.
- The fetched dev-2 and dev3 corpora at the labelled lines and the references listed above, read 2026-12-31.
- Claude Code CLI reference, https://code.claude.com/docs/en/cli-reference, accessed 2026-12-31.
- Claude Code plugins reference, https://code.claude.com/docs/en/plugins-reference, accessed 2026-12-31.
- Cursor (Grok Build) plugins reference, https://docs.grok.com/build/agents-window/reference/plugins, accessed 2026-12-31.
- Cursor plugin specification (Cursor's own repo, pinned at 6806285): manifest schema https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/schemas/plugin.schema.json (`"$id": "https://cursor.com/schemas/cursor-plugin/plugin.json"`, "Schema for .cursor-plugin/plugin.json"; `mcpServers`: "a path, an inline config object, or an array of either"), and https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/README.md#repository-structure; accessed 2026-12-31. The policy entry `cursor-plugin-manifest` cites the schema (policy 2026.12.31-2), because the docs page above is served from docs.grok.com: `cursor.com/docs/reference/plugins` 308-redirects there (ADR-0001, Cursor → Grok Build).
- GitHub Copilot CLI command reference, https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference, accessed 2026-12-31.
- Gemini CLI configuration, https://google-gemini.github.io/gemini-cli/docs/get-started/configuration.html; Codex MCP, https://learn.chatgpt.com/codex/extend/mcp; both accessed 2026-12-31.

## Status

Accepted 2026-12-31.
