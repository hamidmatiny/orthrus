"""Draw the fresh final evaluation set (ADR-0003 Amendment A2, ADR-0026 O4, ADR-0037).

    uv run python scripts/select_fresh.py collect        # once: bench/fresh/candidates.json
    uv run python scripts/select_fresh.py walk --next N  # pin the next N eligible repositories
    uv run python scripts/select_fresh.py walk --offline # repeat the walk from cached data
    uv run python scripts/select_fresh.py stop           # stop rule over the committed labels

`collect` runs one GitHub repository search per A2 topic, splitting a query by creation time
until no part reaches the API's result cap, and writes the union. `walk` sorts the candidates by
SHA-256(salt + "\\n" + owner/name), applies the exclusions and the ADR-0012 eligibility rules in
that order, pins each eligible repository and writes ``bench/fresh/manifest.yaml``. Every
network result is cached in ``bench/fresh/walk.json`` so ``--offline`` repeats the walk exactly.
ADR-0052: at pin time the walk caches the pinned tarball and extracts it under the §0.8 limits;
a repository whose tarball the guarded extraction refuses is ineligible.

This script never runs ORTHRUS detectors, scanners or scorers: the fresh set is labelled before
anything of ORTHRUS reads it (A2, Labelling).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import select_holdout as sh

REPO_ROOT = Path(__file__).resolve().parent.parent
FRESH = REPO_ROOT / "bench" / "fresh"

# ---- fixed by ADR-0003 Amendment A2 (2026-12-13); never changed after the capture ----------
TOPICS = (
    "ai-agent",
    "ai-agents",
    "agentic-ai",
    "llm-agent",
    "llm-agents",
    "autonomous-agents",
    "multi-agent-systems",
)
# ADR-0003 A3 and ADR-0041 O1(a): draw #2 uses its own salt, committed before its capture. Draw #1
# (salt "orthrus-adr-0003-a2-fresh-set") is dev set dev3 and is never scored as the fresh set.
SALT = "orthrus-adr-0041-fresh-draw-2"
MIN_POSITIVES = 60
MIN_POSITIVE_REPOS = 20
CAP = 80
OTHER_SETS = ("dev2", "oss_holdout", "clean", "author_dev", "author_holdout", "dev3")
# ---- ADR-0037 ----------------------------------------------------------------------------
SEARCH_CAP = 1000  # GitHub search returns at most 1,000 results per query
PAGES = 10  # ... in pages of 100
EARLIEST = datetime(2007, 10, 1, tzinfo=UTC)  # before GitHub's first repository
MIN_SLICE = timedelta(seconds=1)
# Q1 (ADR-0037 O1): the A2 eligibility rules that GitHub search can apply, added to each topic
# query. Pending the operator's decision; "" is the literal A2 form.
QUALIFIERS = "stars:>=10 archived:false"


class FreshError(Exception):
    pass


# ---- ADR-0052 ----------------------------------------------------------------------------
REFUSED = "tarball refused by the guarded extraction"
Download = Callable[[str, Path, int], None]


# ------------------------------------------------------------------ pure parts
def order_key(repo: str) -> str:
    """A2 Order: lowercase hex SHA-256 of the salt, a newline and owner/name in lowercase."""
    return hashlib.sha256(f"{SALT}\n{repo.lower()}".encode()).hexdigest()


def ordered(repos: Iterable[str]) -> list[str]:
    """Candidates in draw order; ties are impossible for distinct lowercase names."""
    names = list(repos)
    unique = {r.lower(): r for r in names}
    if len(unique) != len(set(names)):
        raise FreshError("two candidates differ only in case")
    return sorted(unique.values(), key=order_key)


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def query_text(topic: str, qualifiers: str, start: datetime, end: datetime) -> str:
    q = f"topic:{topic}"
    if qualifiers:
        q += f" {qualifiers}"
    return f"{q} created:{_iso(start)}..{_iso(end)}"


Search = Callable[[str, int], tuple[int, list[str]]]
"""search(query, page) -> (total_count, full names on that page)."""


def collect_topic(
    topic: str, qualifiers: str, start: datetime, end: datetime, search: Search
) -> tuple[set[str], list[dict[str, Any]]]:
    """Every repository the topic query returns, splitting by creation time at the cap.

    A range whose total reaches the cap is halved, and each half searched, until no part does.
    A one-second range that still reaches the cap cannot be split and is an error, never a
    silent truncation. Returns the names and one log record per leaf query.
    """
    names: set[str] = set()
    log: list[dict[str, Any]] = []
    stack = [(start, end)]
    while stack:
        lo, hi = stack.pop()
        q = query_text(topic, qualifiers, lo, hi)
        total, first = search(q, 1)
        if total >= SEARCH_CAP:
            if hi - lo <= MIN_SLICE:
                raise FreshError(f"cannot split {q!r} below one second ({total} results)")
            mid = (lo + (hi - lo) / 2).replace(microsecond=0)
            stack.append((mid + MIN_SLICE, hi))
            stack.append((lo, mid))
            continue
        got = list(first)
        page = 2
        while len(got) < total and page <= PAGES:
            _, more = search(q, page)
            if not more:
                break
            got.extend(more)
            page += 1
        names.update(got)
        log.append({"query": q, "total_count": total, "collected": len(set(got))})
    return names, log


def capture(
    qualifiers: str, capture_time: datetime, search: Search, topics: Sequence[str] = TOPICS
) -> dict[str, Any]:
    union: dict[str, list[str]] = {}
    queries: list[dict[str, Any]] = []
    for topic in topics:
        names, log = collect_topic(topic, qualifiers, EARLIEST, capture_time, search)
        for n in names:
            union.setdefault(n, []).append(topic)
        queries.extend(log)
    short = [r for r in queries if r["collected"] < r["total_count"]]
    return {
        "set": "fresh",
        "captured": _iso(capture_time),
        "salt": SALT,
        "topics": list(topics),
        "qualifiers": qualifiers,
        "queries": sorted(queries, key=lambda r: r["query"]),
        "short_queries": len(short),
        "candidates": {n: sorted(t) for n, t in sorted(union.items())},
    }


def other_set_repos(bench: Path) -> set[str]:
    """Every repository in an existing ORTHRUS set's manifest, lowercased (A2 Exclusions)."""
    from orthrus.safety.limits import BOOTSTRAP, load_yaml

    out: set[str] = set()
    for name in OTHER_SETS:
        doc = load_yaml((bench / name / "manifest.yaml").read_bytes(), BOOTSTRAP)
        out.update(str(e["repo"]).lower() for e in doc["repos"])
    return out


def exclusion_reason(repo: str, others: set[str]) -> str | None:
    owner = repo.split("/")[0].lower()
    if owner in sh.OPERATOR_OWNERS:
        return "owned by the operator"
    if repo.lower() in others:
        return "already in an ORTHRUS set"
    return None


@dataclass
class Walk:
    taken: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    walked: int = 0


def walk(order: Sequence[str], check: Callable[[str], str | None], want: int) -> Walk:
    """Take candidates in order until ``want`` are eligible; none is passed over once reached."""
    out = Walk()
    for repo in order:
        if len(out.taken) >= want:
            break
        out.walked += 1
        reason = check(repo)
        if reason is None:
            out.taken.append(repo)
        else:
            out.skipped[repo] = reason
    return out


@dataclass(frozen=True)
class StopResult:
    labelled: int
    positives: int
    positive_repos: int
    stop_after: int | None  # count of labelled repositories at which the rule is met
    cap_reached: bool


def stop_rule(positives_in_order: Sequence[int]) -> StopResult:
    """A2 Stop rule over each labelled repository's positive-label count, in draw order."""
    total = repos = 0
    for i, n in enumerate(positives_in_order[:CAP], start=1):
        total += n
        repos += 1 if n > 0 else 0
        if total >= MIN_POSITIVES and repos >= MIN_POSITIVE_REPOS:
            return StopResult(i, total, repos, i, False)
    labelled = min(len(positives_in_order), CAP)
    return StopResult(labelled, total, repos, None, labelled >= CAP)


_STRATUM_BY_LANGUAGE = {
    "Python": "python",
    "Jupyter Notebook": "python",
    "TypeScript": "ts_js",
    "JavaScript": "ts_js",
    "Go": "go",
    "Java": "jvm_dotnet",
    "Kotlin": "jvm_dotnet",
    "C#": "jvm_dotnet",
}


def stratum_of(primary_language: str | None) -> str:
    """Manifest stratum from GitHub's primary language; anything else is ``other``.

    Informational only: the transfer floor (F6) uses each label's own language (ADR-0002 D5).
    """
    return _STRATUM_BY_LANGUAGE.get(primary_language or "", "other")


def eligibility(
    meta: Mapping[str, Any] | None,
    checks: Mapping[str, Any] | None,
    pin: Mapping[str, Any] | None,
    floor: str,
    extract: Mapping[str, Any] | None,
) -> str | None:
    """ADR-0012's rules, then ADR-0052's extraction rule, on cached results; the first failing."""
    reason = adr0012_reason(meta, checks, pin, floor)
    if reason is not None:
        return reason
    if extract is None:
        raise FreshError(f"{meta and meta['repo']}: no extraction verdict cached")
    return REFUSED if "refused" in extract else None


def _matches_pin(path: Path, pin: Mapping[str, Any]) -> bool:
    from bench.corpora import sha256_file

    return (
        path.is_file()
        and path.stat().st_size == pin["tarball_bytes"]
        and sha256_file(path) == pin["tarball_sha256"]
    )


def extraction_verdict(
    pin: Mapping[str, Any], tarballs: Path, limits: Any, download: Download
) -> dict[str, str]:
    """ADR-0052: cache the pinned tarball (kept only if it matches the pin), then extract it.

    Returns ``{"tree_sha256": ...}``, or ``{"refused": <error class>}`` when the guarded extraction
    refuses it. A download that does not match its pin is an error, never a refusal.
    """
    from bench.corpora import FetchError, archive_tree_sha256
    from orthrus.errors import OrthrusError

    tarballs.mkdir(parents=True, exist_ok=True)
    dest = tarballs / f"{pin['tarball_sha256']}.tar.gz"
    if not _matches_pin(dest, pin):
        part = dest.with_suffix(".part")
        try:
            download(pin["tarball_url"], part, pin["tarball_bytes"])
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        if not _matches_pin(part, pin):
            part.unlink()
            raise FreshError(f"{pin['tarball_url']}: the download does not match its pin")
        part.replace(dest)
    try:
        return {"tree_sha256": archive_tree_sha256(dest, limits)}
    except (OrthrusError, FetchError) as exc:
        return {"refused": type(exc).__name__}


def adr0012_reason(
    meta: Mapping[str, Any] | None,
    checks: Mapping[str, Any] | None,
    pin: Mapping[str, Any] | None,
    floor: str,
) -> str | None:
    """ADR-0012's rules, unchanged (A2 Eligibility), on cached results; the first failing one."""
    if meta is None:
        return "repository no longer exists"
    reason = sh.cheap_reason(meta)
    if reason is not None:
        return reason
    if checks is None:
        raise FreshError(f"{meta['repo']}: no checks cached")
    reason = sh.expensive_reason(checks, floor)
    if reason is not None:
        return reason
    if pin is None:
        raise FreshError(f"{meta['repo']}: no pin cached")
    if pin["tarball_too_big"]:
        return "tarball over max_total_bytes"
    if pin["licence_at_commit"] not in sh.LICENCES:
        return "licence at commit"
    return None


def pushed_floor(captured: str) -> str:
    """The earliest accepted last-commit date: the capture date minus 365 days (A2)."""
    return (date.fromisoformat(captured[:10]) - timedelta(days=sh.ACTIVE_DAYS)).isoformat()


# ------------------------------------------------------------------ network and driver
def gh_search(query: str, page: int) -> tuple[int, list[str]]:
    args = ["-X", "GET", "search/repositories", "-f", f"q={query}", "-f", "per_page=100"]
    for _ in range(3):
        res = sh.gh_json([*args, "-f", f"page={page}"])
        time.sleep(2.2)  # search: 30 requests per minute when authenticated
        if not res.get("incomplete_results"):
            return int(res["total_count"]), [it["full_name"] for it in res["items"]]
    raise FreshError(f"incomplete results three times for {query!r}, page {page}")


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, doc: Any) -> None:
    path.write_text(json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")


def run_walk(
    want: int,
    offline: bool,
    bench: Path = REPO_ROOT / "bench",
    tarballs: Path | None = None,
    download: Download | None = None,
) -> str:
    from bench.corpora import cache_dir, http_download
    from orthrus.policy.loader import load_policy

    fresh = bench / "fresh"
    tarballs = tarballs or cache_dir() / "tarballs"
    limits = load_policy(REPO_ROOT / "policy").limits()
    cands = _read(fresh / "candidates.json")
    cache_path = fresh / "walk.json"
    cache: dict[str, Any] = _read(cache_path) if cache_path.is_file() else {}
    others = other_set_repos(bench)
    floor = pushed_floor(cands["captured"])

    def check(repo: str) -> str | None:
        reason = exclusion_reason(repo, others)
        if reason is not None:
            return reason
        entry = cache.get(repo)
        if entry is None:
            if offline:
                raise FreshError(f"--offline: nothing cached for {repo}")
            meta = sh.fetch_metadata([repo]).get(repo)
            if meta is not None:
                meta["primary_language"] = sh.gh_json([f"repos/{repo}"]).get("language")
            entry = cache[repo] = {"meta": meta}
            if meta is not None and sh.cheap_reason(meta) is None:
                entry["checks"] = sh.fetch_checks(meta)
                if sh.expensive_reason(entry["checks"], floor) is None:
                    entry["pin"] = sh.fetch_pin(meta, entry["checks"]["head_commit"])
            _write(cache_path, cache)
        reason = adr0012_reason(entry.get("meta"), entry.get("checks"), entry.get("pin"), floor)
        if reason is not None:
            return reason
        if "extract" not in entry:  # ADR-0052, at pin time
            if offline:
                raise FreshError(f"--offline: no extraction verdict cached for {repo}")
            entry["extract"] = extraction_verdict(
                entry["pin"], tarballs, limits, download or http_download
            )
            _write(cache_path, cache)
        return eligibility(
            entry.get("meta"), entry.get("checks"), entry.get("pin"), floor, entry["extract"]
        )

    result = walk(ordered(cands["candidates"]), check, min(want, CAP))
    entries = []
    for repo in result.taken:
        c = cache[repo]
        entries.append(
            {
                "repo": repo,
                "stratum": stratum_of(c["meta"].get("primary_language")),
                "commit": c["checks"]["head_commit"],
                "licence": c["pin"]["licence_at_commit"],
                "stars": c["meta"]["stars"],
                "files": c["checks"]["files"],
                "tarball_url": c["pin"]["tarball_url"],
                "tarball_sha256": c["pin"]["tarball_sha256"],
                "tarball_bytes": c["pin"]["tarball_bytes"],
                # ADR-0052: the tree pin comes from the walk's own cached extraction, so
                # ``walk --offline`` alone rebuilds the manifest; tree_hashes.py --check agrees.
                "tree_sha256": c["extract"]["tree_sha256"],
            }
        )
    skipped: dict[str, int] = {}
    for reason in result.skipped.values():
        skipped[reason] = skipped.get(reason, 0) + 1
    header: dict[str, Any] = {
        "set": "fresh",
        "role": "final evaluation: labelled before any scan, scored once at phase-13 (A2)",
        "captured": cands["captured"],
        "salt": SALT,
        "candidates": len(cands["candidates"]),
        "walked": result.walked,
        "taken": len(result.taken),
        "skipped": dict(sorted(skipped.items())),
        "skipped_repos": [{"repo": r, "reason": why} for r, why in result.skipped.items()],
    }
    previous = sh._previous_manifest(fresh / "manifest.yaml")
    for ours, carried in zip(entries, sh.carry_tree_hashes(entries, previous), strict=True):
        if carried["tree_sha256"] != ours["tree_sha256"]:
            raise FreshError(
                f"{ours['repo']}: the manifest pins another tree_sha256; never changed"
            )
    text = sh.render_manifest(header, entries).replace(
        "select_holdout.py (ADR-0012)", "select_fresh.py (ADR-0003 A2, ADR-0037)"
    )
    (fresh / "manifest.yaml").write_text(text, encoding="utf-8")
    return text


def positives_in_order(bench: Path = REPO_ROOT / "bench") -> list[int]:
    """Each manifest repository's positive-label count, in draw order, up to the first unlabelled.

    Labelling goes in order (A2: none may be passed over), so the count stops at the first
    repository with no committed label file.
    """
    from bench.labels import load_label_file
    from orthrus.safety.limits import BOOTSTRAP, load_yaml

    doc = load_yaml((bench / "fresh" / "manifest.yaml").read_bytes(), BOOTSTRAP)
    out: list[int] = []
    for e in doc["repos"]:
        path = bench / "fresh" / str(e["repo"]).replace("/", "__") / "labels.yaml"
        if not path.is_file():
            break
        lf = load_label_file(path)
        out.append(sum(1 for lab in lf.labels if lab.polarity == "positive"))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("collect", "walk", "stop"))
    parser.add_argument("--next", dest="want", type=int, default=CAP)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "collect":
            if (FRESH / "candidates.json").exists():
                raise FreshError("candidates.json exists: A2 captures the list once")
            FRESH.mkdir(parents=True, exist_ok=True)
            now = datetime.now(tz=UTC).replace(microsecond=0)  # the capture time (scripts/)
            _write(FRESH / "candidates.json", capture(QUALIFIERS, now, gh_search))
        elif args.command == "walk":
            sys.stdout.write(run_walk(args.want, args.offline))
        else:
            r = stop_rule(positives_in_order())
            state = (
                f"met after {r.stop_after}"
                if r.stop_after
                else ("cap reached: F1 fails" if r.cap_reached else "not met")
            )
            print(
                f"fresh: {r.labelled} labelled, {r.positives} positive labels in "
                f"{r.positive_repos} repositories; stop rule {state}"
            )
    except (FreshError, sh.SelectionError) as exc:
        print(f"select_fresh: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
