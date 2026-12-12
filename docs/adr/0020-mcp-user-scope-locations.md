# ADR-0020: user- and system-scope MCP configs only at their documented directories (F06)

## Context

F06 of Phase 5 is a precision fix (operator decision, 2026-12-11). It may target only the false-alarm categories that ADR-0002 D2 and K2 already describe:

1. MCP templates outside client-read locations;
2. commented-out entries;
3. sample or example configs;
4. single-inference CI steps such as `actions/ai-inference`.

Dev fixtures for all four categories were written from the rule text and committed first (`bench(labels)`, relabel line `R02`). The detectors then ran on them. The results, before this fix:

| Category | dev false alarms | dev-2 false alarms |
|---|---|---|
| 1. Templates outside client-read locations | 3 (L0013, L0017, L0018 in `mcp_config`) | 0 |
| 2. Commented-out entries (JSONC `//`, TOML `#`, YAML `#`) | 0 | 0 |
| 3. Sample or example configs (`.mcp.json.example`, `mcp.sample.json`, `.github/workflow-templates/`) | 0, apart from the copies already counted under category 1 | 0 |
| 4. Single-inference CI steps (`actions/ai-inference`, a one-call script, `curl` to a model API) | 0 | 0 |

So only category 1 fires. All three cases are a user-scope client file copied into a repository: `claude_desktop_config.json` or `cline_mcp_settings.json`, in `docs/examples/`, `templates/` or `config/`. The MCP detector (ADR-0010 O4) matches a policy `path` as a path suffix, and these entries' paths were bare file names. As a result, any copy anywhere matched.

K2 counts an entry only "at a location listed in ADR-0001 Appendix A.1 (or a location documented by the client vendor)". The clients document their read locations in two scopes:

- **Project scope.** Examples are `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`, `.codex/config.toml`, `.gemini/settings.json`, `.agents/mcp_config.json` and `.kiro/settings/mcp.json`. The client reads these at the root of whatever folder is opened as the workspace. Any directory in a repository can be that root, so a nested copy is a real config.
- **User or system scope.** The client reads these only from a fixed directory:

| Client | Documented locations | Shared directory suffix |
|---|---|---|
| Claude Desktop | macOS `~/Library/Application Support/Claude/`, Windows `%APPDATA%\Claude\`, Linux `~/.config/Claude/` | `Claude/` |
| Claude Code managed config | macOS and Windows `…/ClaudeCode/`, Linux `/etc/claude-code/` | `ClaudeCode/` or `claude-code/` |
| Cline CLI | `~/.cline/data/settings/` | `.cline/data/settings/` |

The remaining user-scope entries already carry their directory in the policy `path`: `.copilot/mcp-config.json` and `.gemini/config/mcp_config.json`.

## Options considered

1. **Qualify every user- and system-scope policy path with its documented directory (chosen).** Each of these entries gets the directory suffix shared by the documented locations, for example `Claude/claude_desktop_config.json`. Claude Code's managed file has two suffixes, so it becomes two entries. The detector's code does not change: a policy path is still a suffix. A dotfiles repository that keeps the file at its real location (`.config/Claude/claude_desktop_config.json`) still matches; a template in `docs/examples/` does not. The rule comes from the vendors' documented read locations, not from how any repository names its folders.
2. **Skip MCP files under documentation-like directories** (`docs/`, `examples/`, `samples/`, `templates/`). Rejected. Folder names are a repository's own style, and ADR-0002 D2 keeps `examples/` and `samples/` in scope because they are runnable. A project-scope config in `examples/app/.cursor/mcp.json` is read when that example is opened, so it is a real config.
3. **Suppress by file-name markers** (`example`, `sample`, `template` in the name). Rejected as unnecessary. Suffix matching already ignores `.mcp.json.example` and `mcp.sample.json` (category 3 has no false alarm), and a marker list would be tuning with no failure to fix.

## Decision

Option 1, in `policy/surfaces/mcp_clients.yaml` (policy version `2026.12.11-1`):

- `claude-desktop`: `Claude/claude_desktop_config.json`.
- `claude-code-managed`: `ClaudeCode/managed-mcp.json`. New entry `claude-code-managed-linux`: `claude-code/managed-mcp.json`.
- `cline`: `.cline/data/settings/cline_mcp_settings.json`.

Project-scope entries are unchanged. Categories 2, 3 and 4 get no change: dev and dev-2 show no false alarm there, so there is nothing to tune. Their fixtures stay as regression guards.

## Consequences

- The three dev false alarms in category 1 are removed. The two positive guards (L0016, a dotfiles copy at the documented Linux path, and L0021/L0023, nested project configs) stay found. See the F06 line in `bench/results/dev_deltas.jsonl`.
- A user-scope file kept in a repository under a different directory is no longer reported. Examples are a provisioning role's `files/claude_desktop_config.json`, or a Cline settings file moved with `CLINE_MCP_SETTINGS_PATH`. That file may be deployed to the real location. Under K2 it is not at a client-read location, so this matches the labelling rule. It is still a recall cost for inventory; README Limitations names it.
- The Cline VS Code extension's settings path is not documented (ADR-0001 A.1, "IDE path not given"), so it is not matched.
- The one remaining dev false positive, a second finding on the `query()` call of a Claude Agent SDK agent already reported at its options, is not one of the four D2 categories. F06 does not touch it.

## Sources

- Model Context Protocol, "Connect to local MCP servers" (Claude Desktop config locations), https://modelcontextprotocol.io/docs/develop/connect-local-servers, accessed 2026-12-05 (ADR-0001 A.1).
- Claude Code, "Managed MCP configuration", https://code.claude.com/docs/en/managed-mcp, accessed 2026-12-05 (ADR-0001 A.1).
- Cline, "Configuring MCP servers", https://docs.cline.bot/mcp/configuring-mcp-servers, accessed 2026-12-05 (ADR-0001 A.1).
- ADR-0002 K2 and D2; ADR-0010 O4 (MCP detector); ADR-0014 (fix protocol).

## Status

Accepted, 2026-12-11.
