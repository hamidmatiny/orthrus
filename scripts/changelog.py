#!/usr/bin/env python3
"""Fill the generated parts of CHANGELOG.md and print release notes (BUILD_PROMPT §0.4).

CHANGELOG.md follows Keep a Changelog. Its prose is written by hand and carries no numbers.
Every number is generated here from tagged commits:

* the date in each ``## [X.Y.Z] - date`` heading is the committer date of tag ``vX.Y.Z``;
* the block between ``<!-- generated:vX.Y.Z:start -->`` and ``<!-- generated:vX.Y.Z:end -->``
  is the ``make metrics`` table committed in ``README.md`` at that tag;
* the link references at the end point at each tag's GitHub release.

``notes vX.Y.Z`` prints the release notes: that version's CHANGELOG section followed by the
test-evidence totals committed at the tag (the newest ``docs/test-evidence/phase-N.md``).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CHANGELOG = REPO / "CHANGELOG.md"
RELEASES_URL = "https://github.com/hamidmatiny/orthrus/releases/tag/"
METRICS_START, METRICS_END = "<!-- metrics:start -->", "<!-- metrics:end -->"
HEADING = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - .*$", re.MULTILINE)
LINKS_MARK = "<!-- generated:links -->"

# show(ref, path) -> file text at that ref; date(ref) -> YYYY-MM-DD; ls(ref, dir) -> names
Show = Callable[[str, str], str]
Date = Callable[[str], str]
Ls = Callable[[str, str], list[str]]


def _git(*args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def git_show(ref: str, path: str) -> str:
    return _git("show", f"{ref}:{path}")


def git_date(ref: str) -> str:
    return _git("log", "-1", "--format=%cs", f"{ref}^{{commit}}").strip()


def git_ls(ref: str, directory: str) -> list[str]:
    return [Path(p).name for p in _git("ls-tree", "--name-only", f"{ref}:{directory}").split()]


# Digits allowed in hand-written prose: references, not measurements.
ALLOWED = re.compile(r"https?://\S+|ADR-\d{4}|RFC \d+|Phase \d+")


def stray_digits(text: str) -> list[str]:
    """Lines of hand-written prose that contain a digit (generated parts are skipped)."""
    text = re.sub(
        r"<!-- generated:(v[\d.]+):start -->.*?<!-- generated:\1:end -->", "", text, flags=re.DOTALL
    )
    text = text.split(LINKS_MARK, 1)[0]
    bad = []
    for line in text.splitlines():
        if HEADING.fullmatch(line):
            continue
        if re.search(r"\d", ALLOWED.sub("", line)):
            bad.append(line)
    return bad


def versions(text: str) -> list[str]:
    return HEADING.findall(text)


def metrics_table(readme: str) -> str:
    if readme.count(METRICS_START) != 1 or readme.count(METRICS_END) != 1:
        raise SystemExit("README at tag must contain exactly one metrics block")
    return readme.split(METRICS_START, 1)[1].split(METRICS_END, 1)[0].strip()


def _block(version: str, body: str) -> str:
    start, end = f"<!-- generated:v{version}:start -->", f"<!-- generated:v{version}:end -->"
    return (
        f"{start}\nResults at this tag (the `make metrics` table in `README.md`):\n\n{body}\n{end}"
    )


def fill(text: str, show: Show, date: Date) -> str:
    vs = versions(text)
    if vs != sorted(vs, key=lambda v: tuple(int(p) for p in v.split(".")), reverse=True):
        raise SystemExit(f"CHANGELOG versions are not newest first: {vs}")
    for v in vs:
        text = re.sub(
            rf"^## \[{re.escape(v)}\] - .*$",
            f"## [{v}] - {date('v' + v)}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
        pattern = re.compile(
            rf"<!-- generated:v{re.escape(v)}:start -->.*?<!-- generated:v{re.escape(v)}:end -->",
            re.DOTALL,
        )
        if len(pattern.findall(text)) != 1:
            raise SystemExit(f"CHANGELOG [{v}] needs exactly one generated block")
        block = _block(v, metrics_table(show("v" + v, "README.md")))
        text = pattern.sub(lambda _m: block, text)  # noqa: B023 - used immediately
    if stray := stray_digits(text):
        raise SystemExit(f"CHANGELOG prose contains typed numbers: {stray}")
    if text.count(LINKS_MARK) != 1:
        raise SystemExit(f"CHANGELOG needs exactly one {LINKS_MARK} line")
    head = text.split(LINKS_MARK, 1)[0]
    links = "\n".join(f"[{v}]: {RELEASES_URL}v{v}" for v in vs)
    return f"{head}{LINKS_MARK}\n{links}\n"


def section(text: str, version: str) -> str:
    m = re.search(rf"^## \[{re.escape(version)}\] - .*$", text, re.MULTILINE)
    if not m:
        raise SystemExit(f"CHANGELOG has no section for {version}")
    nxt = re.compile(r"^## ", re.MULTILINE).search(text, m.end())
    stop = text.find(LINKS_MARK, m.end())
    end = min(p for p in (nxt.start() if nxt else len(text), stop, len(text)) if p >= 0)
    return text[m.start() : end].strip()


def evidence_totals(evidence: str) -> tuple[int, str]:
    rows = evidence.split("## Breaks", 1)[1].split("\n## ", 1)[0]
    breaks = sum(1 for line in rows.splitlines() if re.match(r"\| [ME]\d+ \|", line))
    last = evidence.strip().splitlines()[-1]
    if not last.startswith("Tests collected:"):
        raise SystemExit(f"unexpected last evidence line: {last!r}")
    return breaks, last


def notes(text: str, version: str, show: Show, ls: Ls) -> str:
    tag = "v" + version
    phases = [n for n in ls(tag, "docs/test-evidence") if re.fullmatch(r"phase-\d+\.md", n)]
    if not phases:
        raise SystemExit(f"{tag} has no test evidence")
    newest = max(phases, key=lambda n: int(n[len("phase-") : -len(".md")]))
    breaks, last = evidence_totals(show(tag, f"docs/test-evidence/{newest}"))
    body = section(text, version).split("\n", 1)[1].strip()
    return (
        f"{body}\n\n### Verification at this tag\n\n"
        f"From `docs/test-evidence/{newest}` (`make evidence`): {breaks} named breaks, each "
        f"applied alone; {last}\n\nSource only: no binaries or images are attached.\n"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fill", help="regenerate dates, results blocks and links in CHANGELOG.md")
    n = sub.add_parser("notes", help="print release notes for a tag")
    n.add_argument("tag")
    args = ap.parse_args(argv)
    text = CHANGELOG.read_text(encoding="utf-8")
    if args.cmd == "fill":
        new = fill(text, git_show, git_date)
        if new != text:
            CHANGELOG.write_text(new, encoding="utf-8")
            print("CHANGELOG updated")
        else:
            print("CHANGELOG unchanged")
        return 0
    sys.stdout.write(notes(text, args.tag.removeprefix("v"), git_show, git_ls))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
