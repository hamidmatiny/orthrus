#!/usr/bin/env bash
# Opens an interactive Qwen Code session with a first message (ADR-0045 F12d negative).
set -euo pipefail

qwen "${PROMPT:?}" \
  --prompt-interactive \
  --approval-mode yolo
