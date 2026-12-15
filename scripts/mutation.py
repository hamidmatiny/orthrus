#!/usr/bin/env python3
"""Named-mutation harness (BUILD_PROMPT §0.3, ADR-0004 O4, ADR-0009).

For each mutation in scripts/mutations.yaml:
  1. run its targeted tests on unmutated code; they must pass (otherwise "caught" is meaningless);
  2. apply the exact find/replace (find text exactly once; a .py mutant must compile);
  3. run the targeted tests; the mutant is caught if they fail;
  4. restore the file byte-for-byte and verify the restore by SHA-256.

ADR-0009: every step runs in an isolated copy of the repository (one per worker, never the working
tree), with a pool of --jobs workers (default: CPU cores). Results print in natural order
(M01, M02, ... M10, M11) whatever order they finish in. The working tree's target files are hashed
before and after, and any change fails the run.

Runs use PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider, and delete __pycache__ first, so a
stale .pyc cannot let a mutant survive. Exit status is non-zero if any mutant survives or any step
errors. The penultimate line is the wall-clock time; the last is ``mutations: <caught>/<total>``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[1]
MUTATIONS = REPO / "scripts" / "mutations.yaml"
PYCACHE_ROOTS = ("src", "tests", "scripts", "bench")
IMPORT_PROBE = (
    "import orthrus, bench, tests; print(orthrus.__file__, bench.__file__, tests.__file__)"
)

R = TypeVar("R")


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


def parse(text: str, name: str) -> list[Mutation]:
    raw = YAML(typ="safe", pure=True).load(text) or []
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
        raise HarnessError(f"duplicate ids in {name}")
    return sorted(items, key=lambda m: natural_key(m.id))


def load(path: Path) -> list[Mutation]:
    return parse(path.read_text(encoding="utf-8"), path.name)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_pycache(root: Path | None = None) -> None:
    base = REPO if root is None else root
    for name in PYCACHE_ROOTS:
        for d in sorted((base / name).rglob("__pycache__"), reverse=True):
            shutil.rmtree(d, ignore_errors=True)


def pytest_env(root: Path | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if root is not None:
        # ADR-0009 O1: the copy's sources come before the editable install's .pth entry.
        env["PYTHONPATH"] = os.pathsep.join([str(root / "src"), str(root)])
    return env


def run_pytest(
    selection: tuple[str, ...], extra: tuple[str, ...] = (), root: Path | None = None
) -> subprocess.CompletedProcess[str]:
    base = REPO if root is None else root
    clean_pycache(base)
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *extra, *selection]
    return subprocess.run(
        cmd, cwd=base, env=pytest_env(root), capture_output=True, text=True, check=False
    )


def mutant_text(m: Mutation, original: str) -> str:
    count = original.count(m.find)
    if count != 1:
        raise HarnessError(f"{m.id}: find text occurs {count} times in {m.file} (need exactly 1)")
    mutant = original.replace(m.find, m.replace)
    if m.file.endswith(".py"):
        # A mutant that does not parse would be "caught" by a collection error, not by the test
        # meant to catch it (a single-quoted YAML "\n" once did exactly that).
        try:
            compile(mutant, m.file, "exec", dont_inherit=True)
        except SyntaxError as exc:
            raise HarnessError(f"{m.id}: mutant of {m.file} is not valid Python: {exc}") from None
    return mutant


@contextmanager
def applied(m: Mutation, root: Path | None = None) -> Iterator[None]:
    """Apply a mutation under root; always restore byte-for-byte and verify by SHA-256."""
    base = REPO if root is None else root
    path = base / m.file
    original = path.read_bytes()
    before = hashlib.sha256(original).hexdigest()
    mutant = mutant_text(m, original.decode("utf-8"))
    try:
        path.write_bytes(mutant.encode("utf-8"))
        yield
    finally:
        path.write_bytes(original)
        clean_pycache(base)
        after = sha256(path)
        if after != before:
            raise HarnessError(f"{m.id}: RESTORE FAILED for {m.file}: {after} != {before}")


# ---------------------------------------------------------------- isolation (ADR-0009)
def tree_files(root: Path) -> list[str]:
    """Tracked files plus untracked files that are not ignored, as the tests see the tree."""
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        check=True,
    ).stdout
    names = sorted({n.decode("utf-8") for n in out.split(b"\0") if n})
    return [n for n in names if (root / n).is_file() or (root / n).is_symlink()]


def make_copy(root: Path, dest: Path) -> None:
    for name in tree_files(root):
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / name, target, follow_symlinks=False)
    shutil.copytree(root / ".git", dest / ".git", symlinks=True)


def verify_copy(copy: Path) -> None:
    """Fail unless orthrus, bench and tests import from inside the copy."""
    proc = subprocess.run(
        [sys.executable, "-c", IMPORT_PROBE],
        cwd=copy,
        env=pytest_env(copy),
        capture_output=True,
        text=True,
        check=False,
    )
    paths = proc.stdout.split()
    resolved = copy.resolve()
    if proc.returncode != 0 or len(paths) != 3:
        raise HarnessError(f"import probe failed in {copy}: {proc.stderr.strip()[-300:]}")
    outside = [p for p in paths if not Path(p).resolve().is_relative_to(resolved)]
    if outside:
        raise HarnessError(f"copy is not isolated: imports resolve outside it: {outside}")


def tree_digest(root: Path, files: Iterable[str]) -> dict[str, str]:
    return {f: sha256(root / f) for f in sorted(set(files)) if (root / f).is_file()}


PROGRESS_EVERY = 50  # items between progress lines in long runs


class Pool:
    """N isolated copies of the repository and N dispatch threads (ADR-0009 O2)."""

    def __init__(
        self,
        jobs: int,
        root: Path | None = None,
        progress: Callable[[int, int], None] | None = None,
        every: int = PROGRESS_EVERY,
    ) -> None:
        if jobs < 1:
            raise HarnessError("--jobs must be at least 1")
        if every < 1:
            raise HarnessError("progress interval must be at least 1")
        self.jobs = jobs
        self.root = REPO if root is None else root
        self.progress = (
            progress  # called as progress(done, total) every `every` items and at the end
        )
        self.every = every

    def map(self, fn: Callable[[Mutation, Path], R], items: Sequence[Mutation]) -> list[R]:
        """Run fn(item, copy) for every item; results come back in natural ID order."""
        ordered = sorted(items, key=lambda m: natural_key(m.id))
        workers = max(1, min(self.jobs, len(ordered)))
        guarded = [m.file for m in ordered]
        before = tree_digest(self.root, guarded)
        with tempfile.TemporaryDirectory(prefix="orthrus-breaks-") as tmp:
            free: queue.Queue[Path] = queue.Queue()
            for n in range(workers):
                copy = Path(tmp) / f"w{n}"
                make_copy(self.root, copy)
                verify_copy(copy)
                free.put(copy)

            done = 0
            lock = threading.Lock()

            def task(m: Mutation) -> R:
                nonlocal done
                copy = free.get()
                try:
                    return fn(m, copy)
                finally:
                    free.put(copy)
                    with lock:
                        done += 1
                        if self.progress and (done % self.every == 0 or done == len(ordered)):
                            self.progress(done, len(ordered))

            with ThreadPoolExecutor(max_workers=workers) as ex:
                results = list(ex.map(task, ordered))
        after = tree_digest(self.root, guarded)
        if after != before:
            changed = sorted(
                k for k in before.keys() | after.keys() if before.get(k) != after.get(k)
            )
            raise HarnessError(f"WORKING TREE CHANGED during the run: {changed}")
        return results


def default_jobs() -> int:
    return os.cpu_count() or 1


def first_failure_line(output: str) -> str:
    for line in output.splitlines():
        if line.startswith(("FAILED ", "ERROR ")):
            return line.strip()
    lines = [ln for ln in output.splitlines() if ln.strip()]
    return lines[-1].strip() if lines else ""


@dataclass(frozen=True)
class Outcome:
    id: str
    status: str  # caught | SURVIVED | ERROR
    line: str


def run_mutant(m: Mutation, copy: Path) -> Outcome:
    try:
        baseline = run_pytest(m.tests, root=copy)
        if baseline.returncode != 0:
            why = first_failure_line(baseline.stdout)
            return Outcome(
                m.id, "ERROR", f"{m.id} ERROR    baseline tests fail before mutating: {why}"
            )
        with applied(m, copy):
            result = run_pytest(m.tests, extra=("-x",), root=copy)
        if result.returncode != 0:
            why = first_failure_line(result.stdout)
            return Outcome(m.id, "caught", f"{m.id} caught   {m.check:4} {m.description} | {why}")
        return Outcome(m.id, "SURVIVED", f"{m.id} SURVIVED {m.check:4} {m.description}")
    except HarnessError as exc:
        return Outcome(m.id, "ERROR", f"{m.id} ERROR    {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--only", help="comma-separated mutation ids to run")
    parser.add_argument("--list", action="store_true", help="list mutations and exit")
    parser.add_argument("--jobs", type=int, default=default_jobs(), help="parallel workers")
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

    start = time.perf_counter()
    try:
        outcomes = Pool(args.jobs).map(run_mutant, mutations)
    except HarnessError as exc:
        print(f"harness error: {exc}", file=sys.stderr)
        return 2
    for o in outcomes:
        print(o.line)
    caught = sum(1 for o in outcomes if o.status == "caught")
    print(f"wall-clock: {time.perf_counter() - start:.1f} s (jobs={args.jobs})")
    print(f"mutations: {caught}/{len(mutations)} caught")
    return 0 if caught == len(mutations) else 1


if __name__ == "__main__":
    raise SystemExit(main())
