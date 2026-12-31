#!/usr/bin/env python3
"""Show that every test fails when the code under test is broken (BUILD_PROMPT §0.3, ADR-0009).

Applies every mutation in scripts/mutations.yaml and every break in scripts/evidence_breaks.yaml
(same format; a break may also invert an assertion in a test file or edit a repo file), each on its
own in an isolated copy of the repository, runs the test selection declared in its YAML entry
(ADR-0009 A1; --whole-suite runs the whole suite instead), and records which tests failed. Breaks
run in parallel (--jobs, default CPU cores); results are ordered by natural ID.

Full pass (make evidence): writes docs/test-evidence/phase-<N>.md and exits non-zero if the unbroken
suite fails or any collected test never failed under any break.

--changed (make evidence-changed [BASE=<ref>]): runs only the breaks selected by ADR-0009 O5 for
the changes since BASE (default HEAD), checks that every
test in a changed test file fails under at least one of them, and writes nothing.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET  # parsing our own pytest junit output, not untrusted input
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from mutation import (
    REPO,
    HarnessError,
    Mutation,
    Pool,
    applied,
    default_jobs,
    load,
    natural_key,
    parse,
    run_pytest,
)

BREAK_FILES = ("scripts/mutations.yaml", "scripts/evidence_breaks.yaml")
WHOLE_SUITE = "tests"
EVIDENCE_ROW = re.compile(r"^\| `(?P<test>[^`]+)` \| (?P<breaks>.*) \|$")


TEMP_DIR = re.compile(
    r"(?:/private)?/var/folders/[^\s'\"/]+/[^\s'\"/]+/T/|/tmp/"
    r"|pytest-of-[^/\s'\"]+/pytest-\d+/"
)
# A digest-like hex run. Breaks that inject nondeterminism make tests quote fresh hashes on
# every run, so the message keeps only the fact that a hash was there (ADR-0009 O3).
HEX_RUN = re.compile(r"\b[0-9a-f]{12,}\b")
# An object address in a repr ("<function f at 0x1066b0540>"): different in every process.
ADDRESS = re.compile(r"\b0x[0-9a-f]{6,}\b")


def normalise(message: str, roots: Iterable[Path] = ()) -> str:
    """ADR-0009 O3: strip run-specific absolute paths so the evidence file is byte-identical.

    The copy's root (and the working tree) become <repo>; temp and pytest tmp dirs become <tmp>/;
    hex runs of 12 or more characters (digests, IDs) become <hex>; object addresses (0x plus six
    or more hex digits) become 0x<addr>.
    """
    for root in roots:
        for form in sorted({str(root), str(root.resolve())}, key=len, reverse=True):
            message = message.replace(form, "<repo>")
    message = TEMP_DIR.sub("<tmp>/", message)
    message = ADDRESS.sub("0x<addr>", message)
    message = HEX_RUN.sub("<hex>", message)
    return re.sub(r"(?:<tmp>/)+", "<tmp>/", message)


def junit_results(xml_path: Path, roots: Iterable[Path] = ()) -> tuple[list[str], dict[str, str]]:
    """Return (all test ids, {failed id: first message line, paths normalised})."""
    roots = tuple(roots)
    root = ET.parse(xml_path).getroot()  # noqa: S314 - file written by pytest in this run
    ids: list[str] = []
    failed: dict[str, str] = {}
    for case in root.iter("testcase"):
        classname = case.get("classname", "")
        module = classname.replace(".", "/")
        test_id = f"{module}.py::{case.get('name')}"
        ids.append(test_id)
        for tag in ("failure", "error"):
            node = case.find(tag)
            if node is not None:
                msg = (node.get("message") or "").splitlines()
                failed[test_id] = normalise(msg[0] if msg else tag, roots)[:160]
    return ids, failed


def run_suite(
    root: Path | None = None, selection: tuple[str, ...] = (WHOLE_SUITE,)
) -> tuple[int, list[str], dict[str, str]]:
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "junit.xml"
        proc = run_pytest(
            selection, extra=(f"--junitxml={xml}", "-o", "junit_family=xunit1"), root=root
        )
        if not xml.exists():
            raise HarnessError(f"pytest produced no junit file:\n{proc.stdout[-2000:]}")
        ids, failed = junit_results(xml, (root or REPO, REPO))
        return proc.returncode, ids, failed


def md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


Result = tuple[Mutation, dict[str, str]]


def run_break(b: Mutation, copy: Path) -> Result:
    """ADR-0009 A1: run the selection declared in the break's YAML entry, never a guessed one."""
    with applied(b, copy):
        _, _, failed = run_suite(copy, b.tests)
    return b, failed


def run_break_whole(b: Mutation, copy: Path) -> Result:
    """ADR-0009 A1 release cross-check: the whole suite under every break."""
    with applied(b, copy):
        _, _, failed = run_suite(copy)
    return b, failed


def missing_selections(breaks: Iterable[Mutation], root: Path = REPO) -> list[str]:
    """Declared selections that name no existing path (they would error, not test)."""
    return sorted(
        f"{b.id}: {t}" for b in breaks for t in b.tests if not (root / t.split("::")[0]).exists()
    )


BASELINE = Mutation("B0", "", "unbroken suite", "", "", "", (WHOLE_SUITE,))


def run_baseline(_b: Mutation, copy: Path) -> tuple[int, list[str], dict[str, str]]:
    return run_suite(copy)


# ---------------------------------------------------------------- changed selection (O5)
def git_lines(*args: str, repo: Path = REPO) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return [ln for ln in out.stdout.splitlines() if ln]


def changed_files(base: str = "HEAD", repo: Path = REPO) -> set[str]:
    """Files changed since ``base`` (committed or not), plus untracked files. ``BASE=<ref>``
    selects the breaks of changes already committed, e.g. a fix and its later delta line."""
    return set(git_lines("diff", "--name-only", base, repo=repo)) | set(
        git_lines("ls-files", "--others", "--exclude-standard", repo=repo)
    )


def head_breaks(base: str = "HEAD") -> dict[str, Mutation]:
    out: dict[str, Mutation] = {}
    for name in BREAK_FILES:
        proc = subprocess.run(
            ["git", "-C", str(REPO), "show", f"{base}:{name}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            out.update({m.id: m for m in parse(proc.stdout, name)})
    return out


def previous_kills(evidence: Path) -> dict[str, list[str]]:
    """test id -> break ids, from the last full pass's 'Every test' table."""
    kills: dict[str, list[str]] = {}
    if not evidence.exists():
        return kills
    for line in evidence.read_text(encoding="utf-8").splitlines():
        m = EVIDENCE_ROW.match(line)
        if m:
            breaks = [
                b.strip() for b in m["breaks"].split(",") if b.strip() and b.strip() != "**none**"
            ]
            kills[m["test"].replace("\\|", "|")] = breaks
    return kills


def covers(selection: str, path: str) -> bool:
    """True if a pytest selection (a file, a directory or file::test) includes path."""
    target = selection.split("::")[0].rstrip("/")
    return path == target or path.startswith(target + "/")


def select_changed(
    breaks: Sequence[Mutation],
    changed: set[str],
    head: Mapping[str, Mutation],
    kills: Mapping[str, list[str]],
) -> list[Mutation]:
    changed_tests = {f for f in changed if f.startswith("tests/") and f.endswith(".py")}
    from_kills = {
        bid for test, bids in kills.items() if test.split("::")[0] in changed_tests for bid in bids
    }
    chosen = []
    for b in breaks:
        narrow = [t for t in b.tests if t.rstrip("/") != WHOLE_SUITE]
        if (
            b.file in changed
            or head.get(b.id) != b
            or b.id in from_kills
            or any(covers(t, c) for t in narrow for c in changed)
        ):
            chosen.append(b)
    return sorted(chosen, key=lambda m: natural_key(m.id))


# ---------------------------------------------------------------- reporting
def report_rows(results: Iterable[Result]) -> list[str]:
    rows = []
    for b, failed in results:
        first = next(iter(sorted(failed.items())), ("(none)", ""))
        rows.append(
            f"| {b.id} | `{b.file}` | {md_escape(b.description)} | {len(failed)} | "
            f"`{md_escape(first[0])}`: {md_escape(first[1])} |"
        )
    return rows


def write_evidence(
    phase: str, rows: list[str], killed_by: Mapping[str, list[str]], whole: bool = False
) -> Path:
    uncovered = sorted(t for t, ks in killed_by.items() if not ks)
    name = f"phase-{phase}-whole-suite.md" if whole else f"phase-{phase}.md"
    out = REPO / "docs" / "test-evidence" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    how = (
        [
            "Generated by `make evidence-full` (`scripts/test_evidence.py --whole-suite`), the",
            "release cross-check (ADR-0009 A1). Each break below was applied on its own in an",
            "isolated copy of the repository, the whole suite was run, and the file was restored",
            "and verified by SHA-256.",
        ]
        if whole
        else [
            "Generated by `make evidence` (`scripts/test_evidence.py`). Each break below was",
            "applied on its own in an isolated copy of the repository (ADR-0009), the test",
            "selection declared in its YAML entry was run (ADR-0009 A1), and the file was restored",
            "and verified by SHA-256. Every test the whole suite collects must fail under some",
            "break.",
        ]
    )
    lines = [
        f"# Test evidence: phase {phase}",
        "",
        *how,
        "Breaks come from `scripts/mutations.yaml` (M) and `scripts/evidence_breaks.yaml` (E).",
        "",
        "## Breaks",
        "",
        "| Break | File | What was broken | Tests failed | First failure |",
        "|---|---|---|---|---|",
        *rows,
        "",
        "## Every test and the breaks that made it fail",
        "",
        "| Test | Failed under |",
        "|---|---|",
        *[
            f"| `{md_escape(t)}` | {', '.join(killed_by[t]) or '**none**'} |"
            for t in sorted(killed_by)
        ],
        "",
        f"Tests collected: {len(killed_by)}. Tests never failed: {len(uncovered)}.",
        "",
    ]
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--phase", required=True, help="phase number for the output file name")
    parser.add_argument("--jobs", type=int, default=default_jobs(), help="parallel workers")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--changed", action="store_true", help="only breaks selected by ADR-0009 O5")
    mode.add_argument(
        "--whole-suite",
        action="store_true",
        help="release cross-check: every break runs the whole suite (ADR-0009 A1)",
    )
    parser.add_argument(
        "--base", default="HEAD", help="--changed: compare with this git ref (default HEAD)"
    )
    args = parser.parse_args(argv)

    start = time.perf_counter()
    breaks = sorted(
        load(REPO / BREAK_FILES[0]) + load(REPO / BREAK_FILES[1]), key=lambda b: natural_key(b.id)
    )
    evidence = REPO / "docs" / "test-evidence" / f"phase-{args.phase}.md"
    missing = missing_selections(breaks)
    if missing:
        print(f"declared test selections name missing paths: {missing[:5]}", file=sys.stderr)
        return 2
    changed: set[str] = set()
    if args.changed:
        changed = changed_files(args.base)
        breaks = select_changed(breaks, changed, head_breaks(args.base), previous_kills(evidence))

    def progress(done: int, total: int) -> None:
        """A line every PROGRESS_EVERY breaks, so a long run can be checked from its log."""
        elapsed = time.perf_counter() - start
        print(f"progress: {done}/{total} breaks, {elapsed:.0f} s elapsed", flush=True)

    try:
        [(code, all_ids, failed)] = Pool(args.jobs).map(run_baseline, [BASELINE])
        if code != 0 or failed:
            print(f"unbroken suite does not pass: {sorted(failed)[:5]}", file=sys.stderr)
            return 1
        pool = Pool(args.jobs, progress=progress)
        results = pool.map(run_break_whole if args.whole_suite else run_break, breaks)
    except HarnessError as exc:
        print(f"harness error: {exc}", file=sys.stderr)
        return 2

    killed_by: dict[str, list[str]] = {t: [] for t in all_ids}
    for b, failed in results:
        for test_id in failed:
            killed_by.setdefault(test_id, []).append(b.id)
        print(f"{b.id}: {len(failed)} tests failed")

    if args.changed:
        scope = {t: ks for t, ks in killed_by.items() if t.split("::")[0] in changed}
        uncovered = sorted(t for t, ks in scope.items() if not ks)
        for t in uncovered:
            print(f"  never failed: {t}")
        print(f"wall-clock: {time.perf_counter() - start:.1f} s (jobs={args.jobs})")
        print(
            f"evidence-changed: {len(breaks)} breaks run; "
            f"{len(scope) - len(uncovered)}/{len(scope)} tests in changed test files shown to fail"
        )
        return 1 if uncovered else 0

    write_evidence(args.phase, report_rows(results), killed_by, args.whole_suite)
    uncovered = sorted(t for t, ks in killed_by.items() if not ks)
    for t in uncovered:
        print(f"  never failed: {t}")
    print(f"wall-clock: {time.perf_counter() - start:.1f} s (jobs={args.jobs})")
    print(f"evidence: {len(killed_by) - len(uncovered)}/{len(killed_by)} tests shown to fail")
    return 1 if uncovered else 0


if __name__ == "__main__":
    raise SystemExit(main())
