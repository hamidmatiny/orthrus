#!/usr/bin/env bash
# Reviews a pull request with Copilot CLI and one extra MCP server (ADR-0046 F13a positive).
set -euo pipefail

copilot -p "${PROMPT:?}" \
  --additional-mcp-config @config/review-mcp.json \
  --allow-all-tools
