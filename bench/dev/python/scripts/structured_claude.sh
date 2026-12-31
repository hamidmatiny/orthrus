#!/usr/bin/env bash
# Asks Claude for a JSON classification with every tool turned off (ADR-0045 F12 negative).
set -euo pipefail

args=(
  -p "${PROMPT:?}"
  --tools ""
  --output-format json
)

claude "${args[@]}"
