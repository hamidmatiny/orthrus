"""Labels-before-results, checked against git history (§0.11, ADR-0007 O8).

For every corpus named in a result file under bench/results/:
- its labels.yaml is tracked, and the first commit that added it is a `bench(labels):` commit;
- if the corpus is named in a committed version of the result file, that label commit is a strict
  ancestor of the first commit whose version of the file names the corpus. A file that grows,
  such as the delta ledger, can gain a corpus after its labels (ADR-0026 O5).
Every `bench(labels):` commit touches paths inside one corpus set directory, bench/<set>/, only.
A shallow clone is an error, not a skip.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

LABEL_PREFIX = "bench(labels):"
RESULTS_DIR = Path("bench") / "results"


class HistoryError(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise HistoryError(f"git {' '.join(args)}: {proc.stderr.strip()}")
    return proc.stdout


# dev2: ADR-0013; author_dev, author_holdout: ADR-0026; dev3: ADR-0039; fresh: ADR-0037 O5
REMOTE_SETS = ("oss_holdout", "clean", "dev2", "author_dev", "author_holdout", "dev3", "fresh")


def labels_paths_for(corpus: str, tracked: set[str]) -> list[Path]:
    """ADR-0012 O8: a remote set has one labels file per repository; all of them count."""
    if corpus in REMOTE_SETS:
        prefix = f"bench/{corpus}/"
        return sorted(
            Path(t)
            for t in tracked
            if t.startswith(prefix) and t.endswith("/labels.yaml") and t.count("/") == 3
        )
    return [labels_path_for(corpus)]


def labels_path_for(corpus: str) -> Path:
    """dev/python -> bench/dev/python/labels.yaml (corpus names never leave bench/)."""
    if not corpus or ".." in corpus.split("/") or corpus.startswith("/"):
        raise HistoryError(f"bad corpus name {corpus!r}")
    return Path("bench") / corpus / "labels.yaml"


def _corpus_names(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key in sorted(value):
            if key == "corpus" and isinstance(value[key], str):
                yield value[key]
            else:
                yield from _corpus_names(value[key])
    elif isinstance(value, list):
        for item in value:
            yield from _corpus_names(item)


def corpora_in_result(path: Path) -> list[str]:
    return _corpora_in_text(path.read_text(encoding="utf-8"), path)


def _corpora_in_text(text: str, path: Path) -> list[str]:
    if path.suffix == ".json":
        docs = [json.loads(text)]
    else:
        docs = [json.loads(line) for line in text.splitlines() if line.strip()]
    names = sorted({name for doc in docs for name in _corpus_names(doc)})
    if not names and docs and all(d.get("outcome") == "failed" for d in docs):
        return []  # failed attempts only: no results, so nothing to order (ADR-0022)
    if not names:
        raise HistoryError(f"{path}: result file names no corpus")
    return names


def first_adding_commit(repo: Path, relpath: Path) -> str | None:
    out = git(repo, "log", "--diff-filter=A", "--format=%H", "--", relpath.as_posix()).split()
    return out[-1] if out else None


def first_naming_commits(repo: Path, relpath: Path) -> dict[str, str]:
    """Corpus -> the first commit whose version of the result file names it."""
    out: dict[str, str] = {}
    commits = git(repo, "log", "--reverse", "--format=%H", "--", relpath.as_posix()).split()
    for commit in commits:
        text = git(repo, "show", f"{commit}:{relpath.as_posix()}")
        if not text.strip():
            continue
        try:
            names = _corpora_in_text(text, relpath)
        except (HistoryError, ValueError):
            continue
        for name in names:
            out.setdefault(name, commit)
    return out


def subject(repo: Path, commit: str) -> str:
    return git(repo, "show", "-s", "--format=%s", commit).strip()


def is_strict_ancestor(repo: Path, older: str, newer: str) -> bool:
    if older == newer:
        return False
    proc = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer],
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0


def label_commit_scope_problems(repo: Path) -> list[str]:
    problems: list[str] = []
    log = git(repo, "log", "--format=%H%x00%s")
    for line in log.splitlines():
        commit, _, subj = line.partition("\x00")
        if not subj.startswith(LABEL_PREFIX):
            continue
        paths = git(repo, "show", "--name-only", "--format=", commit).split()
        sets = {"/".join(Path(p).parts[:2]) for p in paths if Path(p).parts[:1] == ("bench",)}
        outside = sorted(p for p in paths if len(Path(p).parts) < 3 or Path(p).parts[0] != "bench")
        if outside or len(sets) != 1:
            problems.append(
                f"{commit[:7]} {subj!r}: must touch one bench/<set>/ only; "
                f"sets={sorted(sets)} outside={outside}"
            )
    return problems


def check(repo: Path) -> list[str]:
    """Return every labels-before-results problem (empty when the history is clean)."""
    if git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise HistoryError("shallow clone: fetch full history (fetch-depth: 0) to check §0.11")
    problems = label_commit_scope_problems(repo)
    tracked = set(git(repo, "ls-files").split())
    results = repo / RESULTS_DIR
    files = (
        sorted(p for p in results.rglob("*") if p.suffix in {".json", ".jsonl"})
        if results.is_dir()
        else []
    )
    for path in files:
        rel = path.relative_to(repo)
        naming = first_naming_commits(repo, rel) if rel.as_posix() in tracked else {}
        for corpus in corpora_in_result(path):
            paths = labels_paths_for(corpus, tracked)
            if not paths:
                problems.append(f"{rel}: corpus {corpus} has no tracked labels")
            result_commit = naming.get(corpus)
            for labels in paths:
                problems += _label_problems(repo, rel, corpus, labels, tracked, result_commit)
    return problems


def _label_problems(
    repo: Path, rel: Path, corpus: str, labels: Path, tracked: set[str], result_commit: str | None
) -> list[str]:
    problems: list[str] = []
    if labels.as_posix() not in tracked:
        problems.append(f"{rel}: corpus {corpus} has no tracked {labels}")
        return problems
    label_commit = first_adding_commit(repo, labels)
    if label_commit is None:
        problems.append(f"{rel}: no commit adds {labels}")
        return problems
    if not subject(repo, label_commit).startswith(LABEL_PREFIX):
        problems.append(f"{labels}: first added by a non-label commit {label_commit[:7]}")
    if result_commit is not None and not is_strict_ancestor(repo, label_commit, result_commit):
        problems.append(
            f"{rel}: results for {corpus} added in {result_commit[:7]}, not after "
            f"label commit {label_commit[:7]}"
        )
    return problems
