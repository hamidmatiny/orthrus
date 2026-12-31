#!/usr/bin/env bash
# Runs Gemini CLI headless on one task (ADR-0045 F12 positive).
set -euo pipefail

flags=(
  --prompt "${TASK:?}"
  --yolo
)
if [[ -n "${GEMINI_MODEL:-}" ]]; then
  flags+=(--model "$GEMINI_MODEL")
fi

gemini "${flags[@]}"
