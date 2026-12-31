#!/usr/bin/env bash
# Starts the local MCP proxy in front of the upstream servers (ADR-0046 F13 negative).
set -euo pipefail

mcp-proxy --mcp-config ./proxy/servers.json --port 8080
