"""Shared helpers for static-discovery tests: the bundled policy and a tiny repo writer."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from orthrus.discover.static.bound_loop import detect_bound_loops, load_bound
from orthrus.discover.static.finding import StaticFinding
from orthrus.discover.static.frameworks import detect_frameworks, load_signatures
from orthrus.discover.static.ir import FileIR
from orthrus.discover.static.python_front import parse_python
from orthrus.discover.static.raw_sdk import detect_indirect_loops, detect_raw_loops, load_raw
from orthrus.discover.static.scope import Scope
from orthrus.discover.static.ts_front import parse_tree_sitter
from orthrus.policy.loader import PolicySet, load_policy
from tests.conftest import REPO


@cache
def policy() -> PolicySet:
    return load_policy(REPO / "policy")


def cred(name: str) -> bool:
    """The scan's credential-key predicate (ADR-0025 O4), for calling a detector directly."""
    return Scope.from_policy(policy()).is_credential_key(name)


def parse(path: str, source: str) -> FileIR:
    ir = (
        parse_python(source, path)
        if path.endswith(".py")
        else parse_tree_sitter(source.encode(), path)
    )
    assert ir is not None
    return ir


def raw(path: str, source: str) -> list[StaticFinding]:
    """Run the raw SDK tool-loop matcher (ADR-0015) on one in-memory file."""
    return detect_raw_loops(
        parse(path, source), source.split("\n"), load_raw(policy()), Scope.from_policy(policy())
    )


def bound(path: str, source: str) -> list[StaticFinding]:
    """Run the bound-model tool-loop matcher (ADR-0027) on one in-memory file."""
    return detect_bound_loops(
        parse(path, source), source.split("\n"), load_bound(policy()), Scope.from_policy(policy())
    )


def indirect(
    path: str, source: str, claimed: tuple[tuple[int, int], ...] = ()
) -> list[StaticFinding]:
    """Run the indirect tool-loop matcher (ADR-0042, F10) on one in-memory file."""
    return detect_indirect_loops(
        parse(path, source),
        source.split("\n"),
        load_raw(policy()),
        Scope.from_policy(policy()),
        claimed,
    )


def k1(path: str, source: str) -> list[StaticFinding]:
    """Run the K1 matcher on one in-memory file."""
    ir = (
        parse_python(source, path)
        if path.endswith(".py")
        else parse_tree_sitter(source.encode(), path)
    )
    assert ir is not None
    return detect_frameworks(
        ir, source.split("\n"), load_signatures(policy()), Scope.from_policy(policy())
    )


def write_tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root
