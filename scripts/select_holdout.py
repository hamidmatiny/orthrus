"""Select the OSS holdout and the clean corpus (ADR-0002 D6, ADR-0012).

    uv run python scripts/select_holdout.py collect --set oss_holdout
    uv run python scripts/select_holdout.py draw --set oss_holdout [--offline]
    uv run python scripts/select_holdout.py collect --set clean
    uv run python scripts/select_holdout.py draw --set clean [--offline]

`collect` runs the fixed queries below and writes ``bench/<set>/candidates.json`` with every
candidate's metadata. `draw` walks a seeded shuffle of the eligible candidates, applies the
expensive checks lazily (caching each result in candidates.json), pins each drawn repo and writes
``bench/<set>/manifest.yaml``. With ``--offline`` it uses only cached data, so anyone can repeat
the draw from the committed files.

This script never runs ORTHRUS detectors, scanners or scorers (operator constraint, ADR-0012).
Network access goes through the GitHub CLI (`gh api`, argument lists, no shell) and one HTTPS
download per drawn repo to hash its tarball.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import random
import re
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SELECTION_DATE = "2026-12-10"
LICENCES = ("Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "MIT")
MIN_STARS = 10
ACTIVE_DAYS = 365
MAX_FILES = 2000  # ADR-0012 O4 (proposed size cap)
MAX_DOCS_SHARE = 0.5
STRATA = ("python", "ts_js", "go", "jvm_dotnet", "config_only")
QUOTA = {"oss_holdout": 8, "clean": 2}
RESERVES = {"oss_holdout": 0, "clean": 3}
MAX_TARBALL_BYTES = 536870912  # policy/limits.yaml max_total_bytes
OPERATOR_OWNERS = frozenset({"hamidmatiny"})
DEV_REPOS: frozenset[str] = frozenset()  # bench/dev is hand-written; no repo is reused there
# D6.3: the frameworks' own organisations (their repos are the frameworks, not users of them).
VENDOR_OWNERS = frozenset(
    {
        "anthropics",
        "crewaiinc",
        "google",
        "googleapis",
        "google-gemini",
        "huggingface",
        "langchain-ai",
        "langchain4j",
        "mastra-ai",
        "microsoft",
        "modelcontextprotocol",
        "openai",
        "pydantic",
        "run-llama",
        "spring-projects",
        "strands-agents",
        "tmc",
        "vercel",
        "ag2ai",
        "aws",
        "awslabs",
        "azure",
        "azure-samples",
        "github",
        "google-github-actions",  # amendment 2026-12-10 (ADR-0012 O10)
    }
)

# D6.8: fixed queries. Framework imports and config file names for every supported surface,
# plus framework-agnostic raw-SDK tool use (ADR-0012 O2). Never changed after the first run.
CODE_QUERIES: dict[str, tuple[str, ...]] = {
    "python": (
        '"from agents import Agent" language:python',
        '"from langchain.agents import" language:python',
        '"from crewai import" language:python',
        '"from llama_index.core.agent" language:python',
        '"from google.adk" language:python',
        '"from agent_framework" language:python',
        '"from claude_agent_sdk" language:python',
        '"from pydantic_ai import" language:python',
        '"from smolagents import" language:python',
        '"from strands import" language:python',
        '"from autogen" language:python',
        '"tool_calls" "from openai import" language:python',
        '"tool_use" "import anthropic" language:python',
    ),
    "ts_js": (
        '"@openai/agents" language:typescript',
        '"createAgent" "langchain" language:typescript',
        '"generateText" "tools" "from \'ai\'" language:typescript',
        '"@mastra/core" language:typescript',
        '"@google/adk" language:typescript',
        '"@anthropic-ai/sdk" "tool_use" language:typescript',
        '"tool_calls" "openai" language:typescript',
        '"tool_calls" "openai" language:javascript',
        '"@anthropic-ai/sdk" "tool_use" language:javascript',
    ),
    "go": (
        '"google.golang.org/adk" language:go',
        '"github.com/tmc/langchaingo/agents" language:go',
        '"github.com/openai/openai-go" "ToolCalls" language:go',
        '"github.com/sashabaranov/go-openai" "ToolCalls" language:go',
        '"github.com/anthropics/anthropic-sdk-go" "ToolUse" language:go',
    ),
    "jvm_dotnet": (
        '"dev.langchain4j" "AiServices" language:java',
        '"org.springframework.ai.chat.client" language:java',
        '"com.google.adk" language:java',
        '"Microsoft.Agents.AI" language:csharp',
        '"Microsoft.SemanticKernel" language:csharp',
        '"com.openai" "toolCalls" language:java',
        '"Microsoft.Extensions.AI" "AIFunction" language:csharp',
    ),
    "config_only": (
        "mcpServers filename:mcp.json path:.cursor",
        "servers filename:mcp.json path:.vscode",
        "mcpServers filename:.mcp.json",
        "anthropics/claude-code-action path:.github/workflows",
        "openai/codex-action path:.github/workflows",
        "google-github-actions/run-gemini-cli path:.github/workflows",
        "aws_bedrockagent_agent extension:tf",
    ),
}
_PUSHED = (date.fromisoformat(SELECTION_DATE) - timedelta(days=ACTIVE_DAYS)).isoformat()
_CLEAN_LANGS = {
    "python": ("python",),
    "ts_js": ("typescript", "javascript"),
    "go": ("go",),
    "jvm_dotnet": ("java", "c#"),
    "config_only": ("hcl",),
}
REPO_QUERIES: dict[str, tuple[str, ...]] = {
    stratum: tuple(
        f"language:{lang} license:{lic} stars:>={MIN_STARS} pushed:>={_PUSHED} fork:false"
        for lang in langs
        for lic in ("mit", "apache-2.0", "bsd-3-clause")
    )
    for stratum, langs in _CLEAN_LANGS.items()
}

DOC_SUFFIXES = (".md", ".mdx", ".rst", ".txt", ".adoc")
VENDORED = re.compile(
    r"(^|/)(site-packages|node_modules)/"
    r"|(^|/)vendor/(github\.com/tmc/langchaingo|github\.com/openai/openai-go"
    r"|google\.golang\.org/adk|github\.com/anthropics/anthropic-sdk-go)/"
)
TUTORIAL = re.compile(r"\b(tutorials?|courses?|workshops?|bootcamp)\b", re.IGNORECASE)
# ADR-0012 O10 (amendment after the first draw): tutorial, sample and book repos.
TEACHING_WORDS = frozenset(
    {"sample", "samples", "example", "examples", "tutorial", "tutorials"}
    | {"course", "courses", "book", "books"}
)
TEACHING_PHRASES = re.compile(
    r"published by|companion code|code for the book|sample collection", re.IGNORECASE
)
_TEACHING_NOUN = r"(?:samples?|examples?|tutorials?|courses?|books?)"
# The description presents the repo as one: the noun is among its first six words and is not
# introduced by "with", "including", "includes", "see", "and", "plus" or "has".
_PRESENTS = re.compile(
    r"^\W*(?:(?P<prev>[\w.+#-]+)\W+){0,5}?" + _TEACHING_NOUN + r"(?![\w-])", re.IGNORECASE
)
_EMOJI_SHORTCODE = re.compile(r":[a-z0-9_+-]+:")  # ":books:" is decoration, not a word
_MENTION_ONLY = frozenset({"with", "including", "includes", "see", "and", "plus", "has"})


def name_words(name: str) -> list[str]:
    """Words of a repo name: split on separators and camelCase, lower-cased."""
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[0-9]+", name)]


def is_teaching_repo(name: str, description: str) -> bool:
    """ADR-0012 O10: tutorial, sample, example, course or book repos (name or description)."""
    if TEACHING_WORDS.intersection(name_words(name)):
        return True
    if TEACHING_PHRASES.search(description):
        return True
    m = _PRESENTS.match(_EMOJI_SHORTCODE.sub(" ", description))
    if m is None:
        return False
    return (m.group("prev") or "").lower() not in _MENTION_ONLY


class SelectionError(Exception):
    pass


# ------------------------------------------------------------------ pure checks
def cheap_reason(meta: Mapping[str, Any]) -> str | None:
    """D6.1-D6.3 from metadata alone. Returns the first failing criterion, or None."""
    repo = str(meta["repo"])
    owner = repo.split("/")[0].lower()
    name = repo.split("/")[1].lower()
    if meta.get("licence") not in LICENCES:
        return "licence"
    if int(meta.get("stars", 0)) < MIN_STARS:
        return "stars"
    if meta.get("fork"):
        return "fork"
    if meta.get("archived"):
        return "archived"
    if owner in VENDOR_OWNERS:
        return "framework vendor"
    if name.startswith("awesome"):
        return "awesome-list"
    if is_teaching_repo(repo.split("/")[1], str(meta.get("description") or "")):
        return "tutorial, sample or book"
    if owner in OPERATOR_OWNERS or "orthrus" in name:
        return "operator or orthrus"
    if repo in DEV_REPOS:
        return "used in bench/dev"
    return None


def docs_share(paths: Sequence[str]) -> float:
    if not paths:
        return 1.0
    docs = sum(
        1 for p in paths if p.lower().endswith(DOC_SUFFIXES) or p.lower().startswith("docs/")
    )
    return docs / len(paths)


def is_tutorial(description: str, topics: Iterable[str], readme_head: str) -> bool:
    """D6.3: the repo describes itself as a tutorial, course or workshop.

    Self-description is the one-line description, the topics, or the README's first heading.
    """
    heading = next(
        (ln.lstrip("# ").strip() for ln in readme_head.splitlines() if ln.startswith("#")), ""
    )
    return any(TUTORIAL.search(text) for text in (description, " ".join(topics), heading))


def expensive_reason(checks: Mapping[str, Any], pushed: str = _PUSHED) -> str | None:
    """D6.2, D6.3 and ADR-0012 O4 from the lazily fetched checks.

    ``pushed`` is the earliest accepted last-commit date (selection date minus 365 days).
    """
    if str(checks["last_commit_date"])[:10] < pushed:
        return "inactive"
    if checks["tree_truncated"]:
        return "tree truncated"
    if int(checks["files"]) > MAX_FILES:
        return "too many files"
    if float(checks["docs_share"]) > MAX_DOCS_SHARE:
        return "mostly docs"
    if checks["vendored"]:
        return "vendors a framework"
    if checks["tutorial"]:
        return "tutorial"
    return None


@dataclass
class Draw:
    selected: dict[str, list[str]] = field(default_factory=dict)
    reserves: dict[str, list[str]] = field(default_factory=dict)
    eligible: dict[str, int] = field(default_factory=dict)
    walked: dict[str, int] = field(default_factory=dict)
    rejected: dict[str, dict[str, int]] = field(default_factory=dict)


def draw(
    pools: Mapping[str, Sequence[str]],
    owners: Mapping[str, str],
    seed: int,
    quota: int | Mapping[str, int],
    reserves: int,
    check: Callable[[str], str | None],
    strata: Sequence[str] = STRATA,
) -> Draw:
    """ADR-0012 O5: fixed stratum order, sorted then seeded shuffle, walk until quota (+reserves).

    ``check(repo)`` returns the expensive-pass rejection reason, or None. ``quota`` is one number
    for every stratum, or a quota per stratum (ADR-0013 O4); ``strata`` is the walk order.
    """
    rng = random.Random(seed)  # noqa: S311 - a reproducible sample, not a secret
    out = Draw()
    taken: set[str] = set()
    for stratum in strata:
        want = quota if isinstance(quota, int) else quota[stratum]
        pool = sorted(set(pools.get(stratum, ())))
        rng.shuffle(pool)
        out.eligible[stratum] = len(pool)
        chosen: list[str] = []
        spare: list[str] = []
        seen_owners: set[str] = set()
        rejected: dict[str, int] = {}
        walked = 0
        for repo in pool:
            if len(chosen) >= want and len(spare) >= reserves:
                break
            walked += 1
            owner = owners[repo].lower()
            reason = (
                "drawn in an earlier stratum"
                if repo in taken
                else "owner already drawn in stratum"
                if owner in seen_owners
                else check(repo)
            )
            if reason is not None:
                rejected[reason] = rejected.get(reason, 0) + 1
                continue
            seen_owners.add(owner)
            (chosen if len(chosen) < want else spare).append(repo)
        taken.update(chosen)
        out.selected[stratum] = chosen
        out.reserves[stratum] = spare
        out.walked[stratum] = walked
        out.rejected[stratum] = dict(sorted(rejected.items()))
    return out


def seed_from(seed_file: Path, is_ancestor: Callable[[str], bool]) -> tuple[str, int]:
    """ADR-0012 O1: the seed is a commit SHA already in history before the draw."""
    sha = seed_file.read_text(encoding="utf-8").split()[0]
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SelectionError(f"{seed_file}: expected a full 40-character commit SHA")
    if not is_ancestor(sha):
        raise SelectionError(f"{seed_file}: {sha} is not an ancestor of HEAD")
    return sha, int(sha, 16)


def carry_tree_hashes(
    entries: Sequence[Mapping[str, Any]], previous: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    """ADR-0012 O12: keep a pinned ``tree_sha256`` for an entry re-rendered at the same commit.

    ``tree_sha256`` is added by ``scripts/tree_hashes.py`` after selection; re-running a selection
    must not drop it. An entry at a different commit gets none (fetching then refuses the set
    until ``tree_hashes.py`` pins it).
    """
    pinned = {
        (str(e["repo"]), str(e["commit"])): str(e["tree_sha256"])
        for e in (previous or {}).get("repos", [])
        if e.get("tree_sha256")
    }
    out = []
    for e in entries:
        item = dict(e)
        tree = pinned.get((str(item["repo"]), str(item["commit"])))
        if tree is not None:
            item["tree_sha256"] = tree
        out.append(item)
    return out


def _previous_manifest(path: Path) -> dict[str, Any] | None:
    from orthrus.safety.limits import BOOTSTRAP, load_yaml

    if not path.is_file():
        return None
    doc: dict[str, Any] = load_yaml(path.read_bytes(), BOOTSTRAP)
    return doc


def render_manifest(header: Mapping[str, Any], entries: Sequence[Mapping[str, Any]]) -> str:
    """Deterministic YAML (a JSON-compatible subset): scalars quoted with json.dumps."""

    def scalar(v: Any) -> str:
        return str(v) if isinstance(v, int) and not isinstance(v, bool) else json.dumps(v)

    lines = [
        "# Generated by scripts/select_holdout.py (ADR-0012). Do not edit by hand.",
    ]
    for key, value in header.items():
        if isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                inner = ", ".join(f"{ik}: {scalar(iv)}" for ik, iv in item.items())
                lines.append(f"  - {{{inner}}}")
        elif isinstance(value, Mapping):
            lines.append(f"{key}:")
            for k, v in value.items():
                if isinstance(v, Mapping):
                    inner = ", ".join(f"{ik}: {scalar(iv)}" for ik, iv in v.items())
                    lines.append(f"  {k}: {{{inner}}}")
                elif isinstance(v, list):
                    lines.append(f"  {k}: [{', '.join(scalar(i) for i in v)}]")
                else:
                    lines.append(f"  {k}: {scalar(v)}")
        else:
            lines.append(f"{key}: {scalar(value)}")
    lines.append("repos:")
    for e in entries:
        first = True
        for k, v in e.items():
            lines.append(f"  {'- ' if first else '  '}{k}: {scalar(v)}")
            first = False
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ network
def gh_json(args: Sequence[str]) -> Any:
    for attempt in range(6):
        run = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False)
        if run.returncode == 0:
            return json.loads(run.stdout)
        if args[0] == "graphql" and run.stdout.startswith("{") and '"data"' in run.stdout:
            return json.loads(run.stdout)  # partial data: a repo that no longer exists is null
        if "rate limit" in (run.stderr + run.stdout).lower() and attempt < 5:
            time.sleep(65)
            continue
        raise SelectionError(f"gh api {args[0]} failed: {run.stderr.strip()[:200]}")
    raise SelectionError("unreachable")


_GQL_FIELDS = (
    "nameWithOwner stargazerCount isFork isArchived diskUsage description "
    "licenseInfo { spdxId } owner { login } defaultBranchRef { name } "
    "repositoryTopics(first: 20) { nodes { topic { name } } }"
)


def fetch_metadata(repos: Sequence[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for i in range(0, len(repos), 50):
        batch = repos[i : i + 50]
        parts = []
        for n, full in enumerate(batch):
            owner, name = full.split("/")
            where = f"owner: {json.dumps(owner)}, name: {json.dumps(name)}"
            parts.append(f"r{n}: repository({where}) {{ {_GQL_FIELDS} }}")
        data = gh_json(["graphql", "-f", "query={ " + " ".join(parts) + " }"])["data"]
        for n, full in enumerate(batch):
            node = data.get(f"r{n}")
            if node is None:
                continue
            out[full] = {
                "repo": full,
                "canonical": node["nameWithOwner"],
                "stars": node["stargazerCount"],
                "fork": node["isFork"],
                "archived": node["isArchived"],
                "disk_kb": node["diskUsage"] or 0,
                "description": node["description"] or "",
                "licence": (node["licenseInfo"] or {}).get("spdxId"),
                "owner": node["owner"]["login"],
                "default_branch": (node["defaultBranchRef"] or {}).get("name"),
                "topics": sorted(t["topic"]["name"] for t in node["repositoryTopics"]["nodes"]),
            }
    return out


def collect(set_name: str) -> dict[str, Any]:
    hits: dict[str, dict[str, list[int]]] = {}
    queries = CODE_QUERIES if set_name == "oss_holdout" else REPO_QUERIES
    for stratum in STRATA:
        for qi, q in enumerate(queries[stratum]):
            if set_name == "oss_holdout":
                res = gh_json(["-X", "GET", "search/code", "-f", f"q={q}", "-f", "per_page=100"])
                names = [it["repository"]["full_name"] for it in res["items"]]
                time.sleep(7)  # code search: 10 requests per minute
            else:
                res = gh_json(
                    ["-X", "GET", "search/repositories", "-f", f"q={q}", "-f", "per_page=100"]
                )
                names = [it["full_name"] for it in res["items"]]
                time.sleep(2.5)
            for full in names:
                hits.setdefault(full, {}).setdefault(stratum, [])
                if qi not in hits[full][stratum]:
                    hits[full][stratum].append(qi)
            print(f"{stratum} q{qi}: {len(names)} hits", file=sys.stderr)
    meta = fetch_metadata(sorted(hits))
    candidates = {
        full: {**meta[full], "hits": {s: sorted(v) for s, v in sorted(hits[full].items())}}
        for full in sorted(meta)
    }
    return {
        "set": set_name,
        "selection_date": SELECTION_DATE,
        "queries": {s: list(queries[s]) for s in STRATA},
        "candidates": candidates,
    }


def fetch_checks(meta: Mapping[str, Any]) -> dict[str, Any]:
    repo, branch = meta["repo"], meta["default_branch"]
    commit = gh_json([f"repos/{repo}/commits?sha={branch}&per_page=1"])[0]
    sha = commit["sha"]
    tree = gh_json([f"repos/{repo}/git/trees/{sha}?recursive=1"])
    paths = [t["path"] for t in tree["tree"] if t["type"] == "blob"]
    try:
        readme = gh_json([f"repos/{repo}/readme?ref={sha}"])
        head = base64.b64decode(readme["content"]).decode("utf-8", "replace")[:3000]
    except SelectionError:
        head = ""
    return {
        "head_commit": sha,
        "last_commit_date": commit["commit"]["committer"]["date"],
        "tree_truncated": bool(tree.get("truncated")),
        "files": len(paths),
        "docs_share": round(docs_share(paths), 4),
        "vendored": any(VENDORED.search(p) for p in paths),
        "tutorial": is_tutorial(meta["description"], meta["topics"], head),
    }


def fetch_pin(meta: Mapping[str, Any], sha: str) -> dict[str, Any]:
    repo = meta["repo"]
    licence = gh_json([f"repos/{repo}/license?ref={sha}"])["license"]["spdx_id"]
    url = f"https://codeload.github.com/{repo}/tar.gz/{sha}"
    digest = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(url, timeout=120) as resp:
        while chunk := resp.read(1 << 20):
            size += len(chunk)
            if size > MAX_TARBALL_BYTES:
                return {"licence_at_commit": licence, "tarball_too_big": True}
            digest.update(chunk)
    return {
        "licence_at_commit": licence,
        "tarball_url": url,
        "tarball_sha256": digest.hexdigest(),
        "tarball_bytes": size,
        "tarball_too_big": False,
    }


# ------------------------------------------------------------------ driver
def _is_ancestor(sha: str) -> bool:
    run = subprocess.run(
        ["git", "merge-base", "--is-ancestor", sha, "HEAD"], cwd=REPO_ROOT, check=False
    )
    return run.returncode == 0


def _write_json(path: Path, doc: Any) -> None:
    path.write_text(json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")


def run_draw(set_name: str, offline: bool) -> str:
    bench = REPO_ROOT / "bench" / set_name
    cand_path = bench / "candidates.json"
    doc = json.loads(cand_path.read_text(encoding="utf-8"))
    cands: dict[str, dict[str, Any]] = doc["candidates"]
    seed_sha, seed = seed_from(REPO_ROOT / "bench" / "oss_holdout" / "seed.txt", _is_ancestor)
    agent_hits: set[str] = set()
    if set_name == "clean":
        oss = json.loads((REPO_ROOT / "bench/oss_holdout/candidates.json").read_text("utf-8"))
        agent_hits = set(oss["candidates"])
    pools: dict[str, list[str]] = {s: [] for s in STRATA}
    cheap_rejects: dict[str, int] = {}
    for full, meta in cands.items():
        reason = cheap_reason(meta) or ("found by an agent query" if full in agent_hits else None)
        if reason:
            cheap_rejects[reason] = cheap_rejects.get(reason, 0) + 1
            continue
        for stratum in meta["hits"]:
            pools[stratum].append(full)

    def check(full: str) -> str | None:
        meta = cands[full]
        if "checks" not in meta:
            if offline:
                raise SelectionError(f"--offline: no cached checks for {full}")
            meta["checks"] = fetch_checks(meta)
            _write_json(cand_path, doc)
        reason = expensive_reason(meta["checks"])
        if reason is None:
            if "pin" not in meta:
                if offline:
                    raise SelectionError(f"--offline: no cached pin for {full}")
                meta["pin"] = fetch_pin(meta, meta["checks"]["head_commit"])
                _write_json(cand_path, doc)
            pin = meta["pin"]
            if pin["tarball_too_big"]:
                reason = "tarball over max_total_bytes"
            elif pin["licence_at_commit"] not in LICENCES:
                reason = "licence at commit"
        return reason

    owners = {full: meta["owner"] for full, meta in cands.items()}
    result = draw(pools, owners, seed, QUOTA[set_name], RESERVES[set_name], check)
    entries = []
    for stratum in STRATA:
        for full in result.selected[stratum]:
            m = cands[full]
            entries.append(
                {
                    "repo": full,
                    "stratum": stratum,
                    "commit": m["checks"]["head_commit"],
                    "licence": m["pin"]["licence_at_commit"],
                    "stars": m["stars"],
                    "files": m["checks"]["files"],
                    "tarball_url": m["pin"]["tarball_url"],
                    "tarball_sha256": m["pin"]["tarball_sha256"],
                    "tarball_bytes": m["pin"]["tarball_bytes"],
                }
            )
    quota = QUOTA[set_name]
    header: dict[str, Any] = {
        "set": set_name,
        "selection_date": SELECTION_DATE,
        "seed_commit": seed_sha,
        "quota_per_stratum": quota,
        "max_files": MAX_FILES,
        "candidates": len(cands),
        "cheap_rejections": dict(sorted(cheap_rejects.items())),
        "strata": {
            s: {
                "eligible": result.eligible[s],
                "walked": result.walked[s],
                "drawn": len(result.selected[s]),
                "shortfall": max(0, quota - len(result.selected[s])),
            }
            for s in STRATA
        },
        "rejections_in_walk": {
            s: ", ".join(f"{k}={v}" for k, v in result.rejected[s].items()) or "none"
            for s in STRATA
        },
    }
    if RESERVES[set_name]:
        header["reserves"] = {s: result.reserves[s] for s in STRATA}
    entries = carry_tree_hashes(entries, _previous_manifest(bench / "manifest.yaml"))
    text = render_manifest(header, entries)
    (bench / "manifest.yaml").write_text(text, encoding="utf-8")
    return text


def apply_swap(
    manifest: Mapping[str, Any], candidates: Mapping[str, Any], repo: str, reason: str
) -> dict[str, Any]:
    """ADR-0012 O11: replace a contaminated clean repo by the next unused reserve of its stratum.

    The reserve's pin comes from the selection walk (candidates.json), so the swap is offline and
    reproducible. With no reserve left the entry is dropped and the stratum's shortfall recorded.
    """
    if not reason.strip():
        raise SelectionError("a swap needs a reason: the file and the ADR-0002 D1 clause")
    entries = [dict(e) for e in manifest["repos"]]
    index = next((i for i, e in enumerate(entries) if e["repo"] == repo), None)
    if index is None:
        raise SelectionError(f"{repo} is not a drawn repository of this set")
    stratum = entries[index]["stratum"]
    swaps = [dict(s) for s in manifest.get("swaps", [])]
    used = {e["repo"] for e in entries} | {s["removed"] for s in swaps}
    spare = [r for r in manifest["reserves"][stratum] if r not in used]
    header = {k: v for k, v in manifest.items() if k not in ("repos", "swaps")}
    record: dict[str, Any] = {"stratum": stratum, "removed": repo}
    if spare:
        added = spare[0]
        m = candidates[added]
        entries[index] = {
            "repo": added,
            "stratum": stratum,
            "commit": m["checks"]["head_commit"],
            "licence": m["pin"]["licence_at_commit"],
            "stars": m["stars"],
            "files": m["checks"]["files"],
            "tarball_url": m["pin"]["tarball_url"],
            "tarball_sha256": m["pin"]["tarball_sha256"],
            "tarball_bytes": m["pin"]["tarball_bytes"],
        }
        record["added"] = added
    else:
        del entries[index]
        strata = {k: dict(v) for k, v in header["strata"].items()}
        strata[stratum]["drawn"] -= 1
        strata[stratum]["shortfall"] += 1
        header["strata"] = strata
        record["added"] = "none: reserves exhausted"
    record["reason"] = reason
    return {**header, "swaps": [*swaps, record], "repos": entries}


def run_swap(set_name: str, repo: str, reason: str) -> str:
    from orthrus.safety.limits import BOOTSTRAP, load_yaml

    bench = REPO_ROOT / "bench" / set_name
    if not RESERVES[set_name]:
        raise SelectionError(f"set {set_name} has no reserves to swap in")
    manifest = load_yaml((bench / "manifest.yaml").read_bytes(), BOOTSTRAP)
    cands = json.loads((bench / "candidates.json").read_text(encoding="utf-8"))["candidates"]
    doc = apply_swap(manifest, cands, repo, reason)
    header = {k: v for k, v in doc.items() if k != "repos"}
    text = render_manifest(header, doc["repos"])
    (bench / "manifest.yaml").write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("collect", "draw", "swap"))
    parser.add_argument("--set", dest="set_name", choices=tuple(QUOTA), required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--repo", help="swap: the contaminated repository")
    parser.add_argument("--reason", default="", help="swap: file and ADR-0002 D1 clause")
    args = parser.parse_args(argv)
    bench = REPO_ROOT / "bench" / args.set_name
    bench.mkdir(parents=True, exist_ok=True)
    try:
        if args.command == "collect":
            _write_json(bench / "candidates.json", collect(args.set_name))
        elif args.command == "swap":
            sys.stdout.write(run_swap(args.set_name, args.repo or "", args.reason))
        else:
            sys.stdout.write(run_draw(args.set_name, args.offline))
    except SelectionError as exc:
        print(f"select_holdout: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
