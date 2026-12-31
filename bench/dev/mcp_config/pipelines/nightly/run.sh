#!/usr/bin/env bash
# Nightly triage run with its own MCP servers (ADR-0046 F13a positive).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROMPT="Triage the open issues labelled needs-triage."

claude -p "$PROMPT" \
  --mcp-config "$HERE/servers.json" \
  --max-turns 20
