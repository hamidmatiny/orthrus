from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from orthrus.safety.limits import Limits

REPO = Path(__file__).resolve().parents[1]

SMALL = Limits(
    max_file_bytes=1000,
    max_total_bytes=5000,
    max_file_count=10,
    max_dir_depth=3,
    max_archive_nesting=2,
    max_decompression_ratio=100,
    max_yaml_aliases=5,
    max_yaml_expanded_nodes=50,
    max_json_depth=4,
    max_log_line_bytes=20,
    max_log_file_bytes=200,
    max_log_lines=8,
)


def small(**overrides: int) -> Limits:
    """Small limits for boundary tests; override single fields by name."""
    return replace(SMALL, **overrides)


@pytest.fixture
def repo() -> Path:
    return REPO
