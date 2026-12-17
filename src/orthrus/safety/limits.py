"""Safety limits (ADR-0005) and the guarded parsers that enforce them."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.events import (
    AliasEvent,
    CollectionEndEvent,
    CollectionStartEvent,
    ScalarEvent,
)

from orthrus.errors import LimitExceeded, ParseError


@dataclass(frozen=True)
class Limits:
    """Values from ``policy/limits.yaml``. A value equal to a limit is allowed."""

    max_file_bytes: int
    max_total_bytes: int
    max_file_count: int
    max_dir_depth: int
    max_archive_nesting: int
    max_decompression_ratio: int
    max_yaml_aliases: int
    max_yaml_expanded_nodes: int
    max_json_depth: int
    max_log_line_bytes: int
    max_log_file_bytes: int
    max_log_lines: int

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        return tuple(f.name for f in fields(cls))

    @classmethod
    def from_entries(cls, entries: Sequence[Mapping[str, Any]]) -> Limits:
        """Build from policy entries (``id`` + integer ``value``). Every limit must be present."""
        values: dict[str, int] = {}
        for entry in entries:
            values[str(entry["id"])] = int(entry["value"])
        names = cls.field_names()
        missing = sorted(set(names) - set(values))
        unknown = sorted(set(values) - set(names))
        if missing or unknown:
            raise ValueError(f"limits policy: missing={missing} unknown={unknown}")
        return cls(**{n: values[n] for n in names})


# Bootstrap limits for ORTHRUS's own policy and schema files only (ADR-0005).
BOOTSTRAP = Limits(
    max_file_bytes=1024 * 1024,
    max_total_bytes=64 * 1024 * 1024,
    max_file_count=10000,
    max_dir_depth=8,
    max_archive_nesting=0,
    max_decompression_ratio=1,
    max_yaml_aliases=0,
    max_yaml_expanded_nodes=100000,
    max_json_depth=32,
    max_log_line_bytes=1024,
    max_log_file_bytes=1024 * 1024,
    max_log_lines=10000,
)


def check_file_size(size: int, limits: Limits) -> None:
    if size > limits.max_file_bytes:
        raise LimitExceeded("max_file_bytes", f"{size} > {limits.max_file_bytes}")


def check_log_line(line: bytes, limits: Limits) -> None:
    if len(line) > limits.max_log_line_bytes:
        raise LimitExceeded("max_log_line_bytes", f"{len(line)} > {limits.max_log_line_bytes}")


@dataclass
class ScanBudget:
    """Running totals for one scan: file count and total bytes."""

    limits: Limits
    files: int = 0
    total_bytes: int = 0

    def add_file(self, size: int) -> None:
        self.files += 1
        self.total_bytes += size
        if self.files > self.limits.max_file_count:
            raise LimitExceeded("max_file_count", f"{self.files} > {self.limits.max_file_count}")
        if self.total_bytes > self.limits.max_total_bytes:
            raise LimitExceeded(
                "max_total_bytes", f"{self.total_bytes} > {self.limits.max_total_bytes}"
            )


# ---------------------------------------------------------------- JSON


def json_depth_guard(text: str, limits: Limits) -> None:
    """Reject text whose array/object nesting exceeds ``max_json_depth``, before parsing."""
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > limits.max_json_depth:
                raise LimitExceeded(
                    "max_json_depth", f"nesting deeper than {limits.max_json_depth}"
                )
        elif ch in "]}":
            depth -= 1


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ParseError(f"duplicate JSON key {key!r}")
        out[key] = value
    return out


def _reject_constant(name: str) -> Any:
    raise ParseError(f"JSON constant {name} is not allowed")


def load_json(data: bytes, limits: Limits) -> Any:
    """Parse untrusted JSON with size and depth limits; reject duplicate keys and NaN/Infinity."""
    check_file_size(len(data), limits)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("JSON is not valid UTF-8") from exc
    json_depth_guard(text, limits)
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid JSON: {exc.msg} at line {exc.lineno}") from exc


# ---------------------------------------------------------------- YAML


def _yaml() -> YAML:
    y = YAML(typ="safe", pure=True)
    y.allow_duplicate_keys = False
    return y


def yaml_expansion_guard(text: str, limits: Limits) -> None:
    """Count aliases and the node count after alias expansion, from the event stream.

    Aliases alone do not bound a billion-laughs document (ADR-0005); the expanded size does.
    """
    aliases = 0
    anchor_sizes: dict[str, int] = {}
    stack: list[list[Any]] = []  # [size, anchor]
    document_total = 0

    def add(size: int) -> None:
        nonlocal document_total
        target = stack[-1] if stack else None
        if target is not None:
            target[0] += size
            current = target[0]
        else:
            document_total += size
            current = document_total
        if current > limits.max_yaml_expanded_nodes:
            raise LimitExceeded(
                "max_yaml_expanded_nodes", f"more than {limits.max_yaml_expanded_nodes} nodes"
            )

    try:
        for event in _yaml().parse(io.StringIO(text)):
            if isinstance(event, AliasEvent):
                aliases += 1
                if aliases > limits.max_yaml_aliases:
                    raise LimitExceeded("max_yaml_aliases", f"more than {limits.max_yaml_aliases}")
                if event.anchor not in anchor_sizes:
                    raise ParseError(f"alias *{event.anchor} refers to an unknown anchor")
                add(anchor_sizes[event.anchor])
            elif isinstance(event, ScalarEvent):
                if event.anchor is not None:
                    anchor_sizes[str(event.anchor)] = 1
                add(1)
            elif isinstance(event, CollectionStartEvent):
                stack.append([1, event.anchor])
            elif isinstance(event, CollectionEndEvent):
                size, anchor = stack.pop()
                if anchor is not None:
                    anchor_sizes[str(anchor)] = size
                add(size)
    except YAMLError as exc:
        raise ParseError(f"invalid YAML: {exc}") from exc


def load_yaml(data: bytes, limits: Limits) -> Any:
    """Parse untrusted YAML (safe loader) with size, alias and expansion limits."""
    check_file_size(len(data), limits)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("YAML is not valid UTF-8") from exc
    yaml_expansion_guard(text, limits)
    try:
        return _yaml().load(text)
    except YAMLError as exc:
        raise ParseError(f"invalid YAML: {exc}") from exc


def load_yaml_documents_with_lines(data: bytes, limits: Limits) -> list[Any]:
    """Parse untrusted multi-document YAML keeping line information (ADR-0010 O5).

    Same size, alias and expansion guards as ``load_yaml``. Every explicit tag (``!!python/...``,
    ``!custom``, even ``!!str``) is refused before construction, so the round-trip constructor
    only ever builds plain mappings, sequences and scalars, with ``.lc`` positions.
    """
    check_file_size(len(data), limits)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("YAML is not valid UTF-8") from exc
    yaml_expansion_guard(text, limits)
    try:
        for event in _yaml().parse(io.StringIO(text)):
            tag = getattr(event, "tag", None)
            if tag is not None:
                raise ParseError(f"explicit YAML tags are not allowed here ({tag})")
    except YAMLError as exc:
        raise ParseError(f"invalid YAML: {exc}") from exc
    y = YAML(typ="rt", pure=True)
    y.allow_duplicate_keys = False
    try:
        return [d for d in y.load_all(text) if d is not None]
    except YAMLError as exc:
        raise ParseError(f"invalid YAML: {exc}") from exc


# ---------------------------------------------------------------- logs


def split_log_lines(data: bytes, limits: Limits) -> tuple[list[bytes], int]:
    """Split log bytes into lines. Over-long lines are counted and skipped, never truncated."""
    kept: list[bytes] = []
    skipped = 0
    for line in data.splitlines():
        if len(line) > limits.max_log_line_bytes:
            skipped += 1
            continue
        kept.append(line)
    return kept, skipped
