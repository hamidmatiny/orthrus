#!/usr/bin/env python3
"""Named-mutation harness (BUILD_PROMPT §0.3, ADR-0004 O4).

For each mutation in scripts/mutations.yaml, in natural order (M01, M02, ... M10, M11):
  1. run its targeted tests on unmutated code; they must pass (otherwise "caught" is meaningless);
  2. apply the exact find/replace (the find text must occur exactly once);
  3. run the targeted tests; the mutant is caught if they fail;
  4. restore the file byte-for-byte and verify the restore by SHA-256.

Runs use PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider, and delete __pycache__ first, so
a stale .pyc cannot let a mutant survive. Exit status is non-zero if any mutant survives or
any step errors. Last line: ``mutations: <caught>/<total> caught``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[1]
MUTATIONS = REPO / "scripts" / "mutations.yaml"
PYCACHE_ROOTS = ("src", "tests", "scripts")


class HarnessError(Exception):
    pass


@dataclass(frozen=True)
class Mutation:
    id: str
    check: str
    description: str
    file: str
    find: str
    replace: str
    tests: tuple[str, ...]


def natural_key(mutation_id: str) -> tuple[str, int]:
    m = re.match(r"^([A-Za-z]+)(\d+)$", mutation_id)
    if not m:
        raise HarnessError(f"bad id {mutation_id!r}")
    return (m.group(1), int(m.group(2)))


def load(path: Path) -> list[Mutation]:
    raw = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
    items = [
        Mutation(
            id=str(r["id"]),
            check=str(r.get("check", "")),
            description=str(r["description"]),
            file=str(r["file"]),
            find=str(r["find"]),
            replace=str(r["replace"]),
            tests=tuple(str(t) for t in r["tests"]),
        )
        for r in raw
    ]
    ids = [m.id for m in items]
    if len(ids) != len(set(ids)):
        raise HarnessError(f"duplicate ids in {path.name}")
    return sorted(items, key=lambda m: natural_key(m.id))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_pycache() -> None:
    for root in PYCACHE_ROOTS:
        for d in sorted((REPO / root).rglob("__pycache__"), reverse=True):
            shutil.rmtree(d, ignore_errors=True)


def pytest_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_pytest(
    selection: tuple[str, ...], extra: tuple[str, ...] = ()
) -> subprocess.CompletedProcess[str]:
    clean_pycache()
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *extra, *selection]
    return subprocess.run(
        cmd, cwd=REPO, env=pytest_env(), capture_output=True, text=True, check=False
    )


@contextmanager
def applied(m: Mutation) -> Iterator[None]:
    """Apply a mutation; always restore byte-for-byte and verify by SHA-256."""
    path = REPO / m.file
    original = path.read_bytes()
    before = hashlib.sha256(original).hexdigest()
    text = original.decode("utf-8")
    count = text.count(m.find)
    if count != 1:
        raise HarnessError(f"{m.id}: find text occurs {count} times in {m.file} (need exactly 1)")
    mutant = text.replace(m.find, m.replace)
    if path.suffix == ".py":
        # A mutant that does not parse would be "caught" by a collection error, not by the test
        # meant to catch it (a single-quoted YAML "\n" once did exactly that).
        try:
            compile(mutant, m.file, "exec", dont_inherit=True)
        except SyntaxError as exc:
            raise HarnessError(f"{m.id}: mutant of {m.file} is not valid Python: {exc}") from None
    try:
        path.write_bytes(mutant.encode("utf-8"))
        yield
    finally:
        path.write_bytes(original)
        clean_pycache()
        after = sha256(path)
        if after != before:
            raise HarnessError(f"{m.id}: RESTORE FAILED for {m.file}: {after} != {before}")


def first_failure_line(output: str) -> str:
    for line in output.splitlines():
        if line.startswith(("FAILED ", "ERROR ")):
            return line.strip()
    lines = [ln for ln in output.splitlines() if ln.strip()]
    return lines[-1].strip() if lines else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="comma-separated mutation ids to run")
    parser.add_argument("--list", action="store_true", help="list mutations and exit")
    args = parser.parse_args(argv)

    mutations = load(MUTATIONS)
    if args.only:
        wanted = set(args.only.split(","))
        unknown = wanted - {m.id for m in mutations}
        if unknown:
            print(f"unknown mutation ids: {sorted(unknown)}", file=sys.stderr)
            return 2
        mutations = [m for m in mutations if m.id in wanted]
    if args.list:
        for m in mutations:
            print(f"{m.id} {m.check:4} {m.file}: {m.description}")
        return 0

    caught = 0
    failed = False
    for m in mutations:
        try:
            baseline = run_pytest(m.tests)
            if baseline.returncode != 0:
                why = first_failure_line(baseline.stdout)
                print(f"{m.id} ERROR    baseline tests fail before mutating: {why}")
                failed = True
                continue
            with applied(m):
                result = run_pytest(m.tests, extra=("-x",))
            if result.returncode != 0:
                caught += 1
                why = first_failure_line(result.stdout)
                print(f"{m.id} caught   {m.check:4} {m.description} | {why}")
            else:
                failed = True
                print(f"{m.id} SURVIVED {m.check:4} {m.description}")
        except HarnessError as exc:
            failed = True
            print(f"{m.id} ERROR    {exc}")
    print(f"mutations: {caught}/{len(mutations)} caught")
    return 1 if failed or caught != len(mutations) else 0


if __name__ == "__main__":
    raise SystemExit(main())
