#!/usr/bin/env bash
# Runs Qwen Code headless on one review prompt (ADR-0045 F12c positive).
set -euo pipefail

qwen -p "${PROMPT:?}" \
  --output-format json \
  --approval-mode yolo
