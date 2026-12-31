#!/usr/bin/env bash
# Runs Qwen Code once on a positional prompt, then exits (ADR-0045 F12d positive).
set -euo pipefail

qwen "${PROMPT:?}" \
  --output-format json \
  --approval-mode yolo
