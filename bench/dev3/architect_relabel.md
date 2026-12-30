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
