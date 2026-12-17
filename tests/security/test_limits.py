"""S5: parse limits (BUILD_PROMPT §0.8, ADR-0005). Every limit is tested at and past its value."""

from __future__ import annotations

from pathlib import Path

import pytest

from orthrus.discover.runtime.parsers import read_lines
from orthrus.errors import LimitExceeded, ParseError
from orthrus.safety.limits import (
    ScanBudget,
    check_file_size,
    check_log_line,
    load_json,
    load_yaml,
    split_log_lines,
)
from tests.conftest import small


def _nested_json(depth: int) -> bytes:
    return ("[" * depth + "]" * depth).encode()


# ---- max_json_depth
def test_json_at_depth_limit_parses() -> None:
    assert load_json(_nested_json(4), small(max_json_depth=4)) == [[[[]]]]


def test_json_one_past_depth_limit_is_refused() -> None:
    with pytest.raises(LimitExceeded) as exc:
        load_json(_nested_json(5), small(max_json_depth=4))
    assert exc.value.limit_id == "max_json_depth"


def test_json_brackets_inside_strings_do_not_count() -> None:
    assert load_json(b'["[[[[[[[[\\"]]]]"]', small(max_json_depth=1)) == ['[[[[[[[["]]]]']


def test_deep_json_bomb_refused_before_parsing() -> None:
    with pytest.raises(LimitExceeded):
        load_json(_nested_json(100000), small(max_json_depth=64, max_file_bytes=10**6))


def test_json_duplicate_keys_and_nan_rejected() -> None:
    with pytest.raises(ParseError):
        load_json(b'{"a": 1, "a": 2}', small())
    with pytest.raises(ParseError):
        load_json(b"[NaN]", small())
    with pytest.raises(ParseError):
        load_json(b"{not json", small())


# ---- max_file_bytes
def test_file_size_boundary() -> None:
    check_file_size(1000, small(max_file_bytes=1000))
    with pytest.raises(LimitExceeded) as exc:
        check_file_size(1001, small(max_file_bytes=1000))
    assert exc.value.limit_id == "max_file_bytes"


def test_oversized_json_refused() -> None:
    with pytest.raises(LimitExceeded):
        load_json(b"[" + b"1," * 600 + b"1]", small(max_file_bytes=1000))


# ---- YAML: max_yaml_aliases and max_yaml_expanded_nodes
BILLION_LAUGHS = b"""
a: &a ["lol","lol","lol","lol","lol","lol","lol","lol","lol"]
b: &b [*a,*a,*a,*a,*a,*a,*a,*a,*a]
c: &c [*b,*b,*b,*b,*b,*b,*b,*b,*b]
d: &d [*c,*c,*c,*c,*c,*c,*c,*c,*c]
e: &e [*d,*d,*d,*d,*d,*d,*d,*d,*d]
f: &f [*e,*e,*e,*e,*e,*e,*e,*e,*e]
g: &g [*f,*f,*f,*f,*f,*f,*f,*f,*f]
h: &h [*g,*g,*g,*g,*g,*g,*g,*g,*g]
i: &i [*h,*h,*h,*h,*h,*h,*h,*h,*h]
"""


def test_billion_laughs_refused_even_with_generous_alias_limit() -> None:
    limits = small(max_yaml_aliases=1000, max_yaml_expanded_nodes=100000, max_file_bytes=10**6)
    with pytest.raises(LimitExceeded) as exc:
        load_yaml(BILLION_LAUGHS, limits)
    assert exc.value.limit_id == "max_yaml_expanded_nodes"


def test_yaml_alias_count_boundary() -> None:
    doc = b"x: &x 1\ny: [" + b",".join([b"*x"] * 5) + b"]\n"
    assert load_yaml(doc, small(max_yaml_aliases=5))["y"] == [1, 1, 1, 1, 1]
    with pytest.raises(LimitExceeded) as exc:
        load_yaml(doc, small(max_yaml_aliases=4))
    assert exc.value.limit_id == "max_yaml_aliases"


def test_yaml_expanded_node_boundary() -> None:
    # mapping(1) + key a(1) + seq(1) + 3 items + key b(1) + alias to seq (4) = 11 nodes
    doc = b"a: &s [1, 2, 3]\nb: *s\n"
    assert load_yaml(doc, small(max_yaml_expanded_nodes=11))["b"] == [1, 2, 3]
    with pytest.raises(LimitExceeded):
        load_yaml(doc, small(max_yaml_expanded_nodes=10))


def test_yaml_safe_loader_refuses_python_tags_and_duplicates() -> None:
    with pytest.raises(ParseError):
        load_yaml(b"x: !!python/object/apply:os.system ['true']\n", small())
    with pytest.raises(ParseError):
        load_yaml(b"a: 1\na: 2\n", small())
    with pytest.raises(ParseError):
        load_yaml(b"a: *undefined\n", small())


# ---- max_log_line_bytes
def test_log_line_boundary() -> None:
    check_log_line(b"x" * 20, small(max_log_line_bytes=20))
    with pytest.raises(LimitExceeded) as exc:
        check_log_line(b"x" * 21, small(max_log_line_bytes=20))
    assert exc.value.limit_id == "max_log_line_bytes"


def test_over_long_log_lines_are_skipped_not_truncated() -> None:
    lines, skipped = split_log_lines(b"short\n" + b"y" * 21 + b"\nok\n", small())
    assert lines == [b"short", b"ok"]
    assert skipped == 1


# ---- max_file_count and max_total_bytes
def test_scan_budget_file_count_boundary() -> None:
    budget = ScanBudget(small(max_file_count=2))
    budget.add_file(1)
    budget.add_file(1)
    with pytest.raises(LimitExceeded) as exc:
        budget.add_file(1)
    assert exc.value.limit_id == "max_file_count"


def test_scan_budget_total_bytes_boundary() -> None:
    budget = ScanBudget(small(max_total_bytes=10))
    budget.add_file(10)
    with pytest.raises(LimitExceeded) as exc:
        budget.add_file(1)
    assert exc.value.limit_id == "max_total_bytes"


# ---- max_log_file_bytes and max_log_lines (ADR-0033 O7)
def test_log_file_size_limit_boundary(tmp_path: Path) -> None:
    log = tmp_path / "s.log"
    log.write_bytes(b"a\n" * 100)  # 200 bytes
    assert len(list(read_lines(log, small(max_log_file_bytes=200, max_log_lines=1000)))) == 100
    with pytest.raises(LimitExceeded) as exc:
        list(read_lines(log, small(max_log_file_bytes=199, max_log_lines=1000)))
    assert exc.value.limit_id == "max_log_file_bytes"


def test_log_line_count_limit_boundary(tmp_path: Path) -> None:
    log = tmp_path / "n.log"
    log.write_bytes(b"a\n" * 8)
    assert len(list(read_lines(log, small(max_log_lines=8)))) == 8
    with pytest.raises(LimitExceeded) as exc:
        list(read_lines(log, small(max_log_lines=7)))
    assert exc.value.limit_id == "max_log_lines"
