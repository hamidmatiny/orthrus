# Architect relabel decisions: fresh set, folders 01–15 (R04)

- Date: 2026-12-30
- By: the project architect (Claude, in the chat that reviews labels), on the operator's instruction. The labeller (Grok) was unavailable: its accounts were rate-limited, and five of the chats had been deleted.
- When: after the ADR-0002 rule clarification of 2026-12-29, and before any detector, scanner or scorer ran on any fresh-set repository. The detector and policy were frozen at `detector-frozen-phase13` before the capture.
- Method: every positive label in the 15 answers (29, listed in `positives-for-review.md`) was checked against the repository's code at its pinned commit. Only the labels below change. Every other label stays exactly as the labeller wrote it. Negative labels were not reviewed.

## Changes

| Folder | Label | Action | New `note` | Reason |
|---|---|---|---|---|
| 04 | L0005 | to negative (D2) | MCP config copy at `.agent/mcp_config.json`, a path no client reads; Antigravity's documented workspace path is `.agents/mcp_config.json` | Not at a location the client reads (ADR-0002 K2). Source: antigravity.google/docs/mcp, accessed 2026-12-30. |
| 06 | L0002 | to uncertain (D3) | Framework base-class wiring (`LarAgent::setup`) into the core tool loop labelled at `src/LarAgent.php`; not clearly a separate agent | The same loop is already labelled as 06 L0001; whether the setup site is a second agent can't be settled from the code. |
| 06 | L0003 | to negative (D2) | MCP server entry in the framework's default config template `config/laragent.php`, not an MCP client config at a vendor-documented location | A template shipped with the framework is negative (ADR-0002 K2). |
| 06 | L0004 | to negative (D2) | MCP server entry in the framework's default config template `config/laragent.php`, not an MCP client config at a vendor-documented location | Same as 06 L0003. |
| 10 | L0003 | to uncertain (D3) | Launch of `dsh --stdio` with an MCP patch; dsh is not a documented agent CLI that could be checked, and the code describes it as headless one-shot | Whether this is an agent mode can't be settled from the repository or vendor documentation. |
| 14 | L0001 | to negative (D2) | structured-output retry: one `define_outline` tool, returns as soon as a call succeeds | ADR-0002 D2 clarification of 2026-12-29. |
| 14 | L0002 | to negative (D2) | structured-output retry: one `define_skeleton` tool, returns as soon as a call succeeds | Same. |
| 14 | L0003 | to negative (D2) | structured-output retry: one `define_slide_detail` tool per slide, breaks as soon as a call succeeds | Same. |
| 14 | L0006 | to negative (D2) | structured-output retry: one `define_theme` tool, returns as soon as a call succeeds | Same. |
| 14 | L0007 | to negative (D2) | structured-output retry: one `set_svg` tool, breaks as soon as a call succeeds | Same. |
| 14 | L0008 | to negative (D2) | structured-output retry: one edit tool or `reject_request`, returns as soon as a call succeeds | Same. |
| 14 | L0009 | to negative (D2) | structured-output retry: one edit tool or `reject_request`, returns as soon as a call succeeds | Same. |

How to apply an action:
- **to negative:** set `polarity` to `negative`, `rule` to `D2`, remove `attributes`, and set `note` to the text above.
- **to uncertain:** set `polarity` to `uncertain`, `rule` to `D3`, remove `attributes`, and set `note` to the text above.

## Attribute additions (labels that stay positive)

These fix the check failure "mcp_server_config needs attributes.enabled". None of these entries is disabled in its file.

| Folder | Label | Add |
|---|---|---|
| 01 | L0001 | `"enabled": true` |
| 04 | L0001 | `"enabled": true` |
| 04 | L0002 | `"enabled": true` |
| 04 | L0003 | `"enabled": true` |
| 04 | L0004 | `"enabled": true` |

## Confirmed as labelled (stay positive)

01 L0001; 02 L0001; 04 L0001–L0004; 06 L0001; 07 L0001; 10 L0001, L0002, L0004, L0005, L0006; 11 L0001, L0002; 14 L0004, L0005.

## Result

- Positives: 29 before, 17 after, in 8 repositories.
- Changed to negative: 10. Changed to uncertain: 2.

# R12: plugin MCP configs at vendor-documented plugin locations (dpolens)

- Date: 2026-12-31
- By: the project architect, on the operator's decision of 2026-12-31: a plugin's MCP config at the plugin location the vendor documents is K2 positive, because the client loads it when the plugin is installed. A template that users copy and edit stays D2, as with LarAgent in R04 (folder 06 L0003, L0004).
- When: after F13's delta line (`bench/results/dev_deltas.jsonl`, fix F13), so F13 was scored on the labels it was predicted against. Both labels were misses before this relabel and stay misses after it: they are new misses, not gains.
- Each location was checked against the vendor's documentation first. A location the vendor does not document would have stayed negative.

| Repository | Label | Action | Location | Vendor source |
|---|---|---|---|---|
| alkhatibdev/dpolens | L0006 | to positive (D1.K2), `framework: cursor`, `enabled: true` | `clients/cursor-plugin/mcp.json`, at the root of the plugin whose manifest is `clients/cursor-plugin/.cursor-plugin/plugin.json` | Cursor's own plugin specification repo (accessed 2026-12-31): https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/README.md#repository-structure shows each plugin folder holding `.cursor-plugin/plugin.json` and `mcp.json  # MCP server definitions`; https://github.com/cursor/plugin-template/blob/46216072ac5750f782f95bb325b4d12b7c3ae9c9/docs/add-a-plugin.md#L43 lists "`mcp.json` for MCP server definitions" and, as a common mistake, "Using a filename other than `mcp.json` for MCP server definitions" (L75). (`cursor.com/docs/reference/plugins` 308-redirects to docs.grok.com since the Cursor product became Grok Build, ADR-0001; the operator asked for Cursor's own source.) |
| alkhatibdev/dpolens | L0008 | to positive (D1.K2), `framework: claude-code`, `enabled: true` | inline `mcpServers` in `clients/claude-code/.claude-plugin/plugin.json` | Claude Code plugins reference, https://code.claude.com/docs/en/plugins-reference (accessed 2026-12-31): `mcpServers` is a "Path, object, or array of either", including "inline server configs keyed by name". |

How the action is applied: `polarity` to `positive`, `rule` to `D1.K2`, `attributes` with `framework` and `enabled: true` (neither entry is disabled in its file), and `note` naming the location, R12 and the source. The anchors were already on the server key lines and are unchanged.

Not changed: dpolens L0004, L0005 and L0007 stay negative. They are templates for users to copy into `.cursor/mcp.json`, `.vscode/mcp.json` and `~/.codex/config.toml`, not plugin locations.

