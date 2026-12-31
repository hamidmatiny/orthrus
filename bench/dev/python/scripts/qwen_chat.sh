#!/usr/bin/env bash
# Opens Qwen Code with a first message (ADR-0045 F12c negative).
set -euo pipefail

qwen "${PROMPT:?}"
