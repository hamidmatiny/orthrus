"""Send fresh-set kit folders to the Gemini API free tier (ADR-0041 O3(a), O4(a)).

    uv run python bench/label_bot.py [--out DIR] [--folder NN ...]            # dry run
    uv run python bench/label_bot.py [--out DIR] [--folder NN ...] --send     # the operator only
    uv run python bench/label_bot.py [--out DIR] [--folder NN ...] --count-tokens   # the operator
    uv run python bench/label_bot.py --out DIR --folder NN [--piece K] --follow-up check|questions

A folder over the input limit is split mechanically into pieces (ADR-0053, bench/label_chunks.py),
each its own conversation in ``pieces/pNN/``; the checked pieces are merged into ``answer.md``.
``--count-tokens`` posts the same bodies to Gemini's countTokens and records exact counts.

Each kit folder (``scripts/fresh_kit.py kit``) gets one request: its ``prompt.md`` with the three
delivery passages of ADR-0041 replaced, then every text file of the verified pinned tree, each
line written as ``<n>: <line>``. The reply is saved to ``answer.md`` after a turn marker, and
``scripts/fresh_kit.py check`` runs at once. A failed check is never retried automatically. A
follow-up (the checker's own message, or the architect's questions in ``questions.md``) is sent
only when the operator asks for it, in the same conversation.

Without ``--send`` nothing goes on the network, and the key is not read: the script prints what
it would send. With ``--send`` the key is read only from ``GEMINI_API_KEY`` and used only in the
request header. It is never printed, logged or written to any file.

This script reads files, sends them, saves replies and runs the mechanical check. It never runs
an ORTHRUS detector, scanner or scorer (ADR-0037 O5).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fresh_kit
from bench import label_chunks
from bench.corpora import BENCH, Entry, FetchError, cache_dir, extracted_root, load_manifest
from bench.labels import read_lines

MODEL = "gemini-3.8-flash"  # ADR-0041 O4(a)
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
COUNT_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:countTokens"
KEY_ENV = "GEMINI_API_KEY"
INPUT_LIMIT = 1_048_576  # tokens, ADR-0041 O4(a)
PIECE_BUDGET = INPUT_LIMIT * 3 // 4  # ADR-0053: estimated tokens of a whole piece request
NOTE_SLACK = 2048  # ADR-0053: estimated tokens kept free for the piece note's group names
# ADR-0053 amendment: a piece's exact count leaves room for one follow-up (the model's longest
# answer plus the follow-up text); far-over folders skip the whole count; re-splits are bounded.
OUTPUT_LIMIT = 65_536  # tokens, ADR-0041 O4(a)
FOLLOW_UP_TEXT = 8_192
FOLLOW_UP_ROOM = OUTPUT_LIMIT + FOLLOW_UP_TEXT
SKIP_WHOLE_FACTOR = 2
MAX_RESPLITS = 4
CHARS_PER_TOKEN = 4  # the estimate; counting through the API would send the repository
MAX_FILE_BYTES = 1 << 20
MAX_WAIT_SECONDS = 3600  # the longest RetryInfo wait honoured, once per request
# The directories the prompt tells the labeller to ignore ("How to work", step 2).
IGNORED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "site-packages",
        "dist",
        "build",
        ".mypy_cache",
        "__pycache__",
        "vendor",
    }
)
TURN = "<!-- label_bot turn {n} -->"
TURN_RE = fresh_kit.TURN_RE
RELABEL = "architect_relabel.md"

# ADR-0041 (prompt wording): the template passages that assume a ZIP and code execution, and
# what the API request says instead. Each must occur exactly once in prompt.md.
DELIVERY: tuple[tuple[str, str], ...] = (
    (
        "- I have uploaded the ZIP of this exact commit. Unzip it and work **only from the files"
        " in it**, using code execution (Python or shell), not from memory or the web.\n"
        "- **If you cannot run code on the uploaded ZIP, say so in one sentence and stop.** Do"
        " not produce labels from memory, from the web, or from guessed line numbers.\n",
        "- Every text file of this exact commit is included after this prompt. Each file starts"
        " with a line `=== FILE: <path> ===`, and each of its lines is written as `<n>: <line>`,"
        " where `<n>` is its 1-based line number in the file. Work **only from these files**,"
        " not from memory or the web.\n"
        "- Take every line number from the `<n>` prefixes; never count or estimate. The `<n>: `"
        " prefix is not part of the line: never put it in an anchor.\n"
        "- Files that are not included (binary, too large, or in an ignored directory) are"
        " listed by path at the end.\n",
    ),
    (
        "1. Unzip. If the ZIP contains a single top-level folder, strip it from every path;"
        " otherwise use the paths as they are. Paths in your labels",
        "1. The paths in the `=== FILE: <path> ===` lines are already relative to the"
        " repository root. Paths in your labels",
    ),
    (
        "## Before you answer: self-check with code\n\nRun this check on your labels and fix"
        " every problem it reports before answering. Show its output.\n",
        "## Before you answer: self-check\n\nYou cannot run code here. Make the checks of the"
        " script below by reading the numbered lines, fix every problem you find, and report"
        " the result in the same form as the script's last line (`problems: 0`). The same"
        " checks run mechanically on your answer.\n",
    ),
    # 4 and 5: the operator's wording (ADR-0041, 2027-01-02).
    (
        "using these searches at minimum (case-insensitive), and print each search with its hit"
        " count:\n",
        "using these searches at minimum (case-insensitive). List each search you made by reading"
        " the files, and the number of matching lines you found. Do not claim to have run code."
        " The searches:\n",
    ),
    (
        "1. **Search log:** each search from step 3 with its hit count.\n",
        "1. **Search log:** List each search you made by reading the files, and the number of"
        " matching lines you found. Do not claim to have run code.\n",
    ),
    (
        'root = pathlib.Path("PUT THE REPO ROOT YOU UNZIPPED HERE")  # labeller: set this\n'
        'data = json.loads(open("labels.json").read())\n',
        "# data: the JSON object of your answer; root: the repository root\n",
    ),
    (
        "3. **Self-check output** showing `problems: 0`.\n",
        "3. **Self-check result:** the checks above, applied by reading, ending with the line"
        " `problems: 0`.\n",
    ),
)

# (status, body, the response's Date header). Bench code never reads the clock (ADR-0007
# O11): the request time recorded is the API server's Date header.
Post = Callable[[str, Mapping[str, str], bytes], tuple[int, bytes, str]]
Sleep = Callable[[float], None]


class BotError(Exception):
    """The script cannot go on. Its message never holds the key."""

    def __init__(self, message: str, time_utc: str = "unknown", status: int = 0) -> None:
        super().__init__(message)
        self.time_utc = time_utc  # the API server's Date header, when a response gave one
        self.status = status  # the HTTP status, when a response gave one


class DailyQuota(BotError):
    """The free tier's daily quota is used up: stop for the day."""


# ------------------------------------------------------------------ the request
def deliver(prompt: str) -> str:
    """``prompt.md`` with ADR-0041's delivery passages replaced; fails closed."""
    for old, new in DELIVERY:
        n = prompt.count(old)
        if n != 1:
            raise BotError(f"prompt.md: a delivery passage occurs {n} times (need exactly 1)")
        prompt = prompt.replace(old, new)
    return prompt


@dataclass(frozen=True)
class Tree:
    files: tuple[tuple[str, tuple[str, ...]], ...]  # (path, lines) in path order
    left_out: tuple[tuple[str, str], ...]  # (path, reason)


def read_tree(root: Path) -> Tree:
    """Every UTF-8 text file (no NUL, at most 1 MiB) outside the ignored directories."""
    files: list[tuple[str, tuple[str, ...]]] = []
    left: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            left.append((rel, "symlink"))
            continue
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.relative_to(root).parts[:-1]):
            left.append((rel, "ignored directory"))
            continue
        data = path.read_bytes()
        if len(data) > MAX_FILE_BYTES:
            left.append((rel, "over 1 MiB"))
            continue
        if b"\0" in data:
            left.append((rel, "binary"))
            continue
        try:
            lines = read_lines(root, rel)  # the anchor check's own reading (bench/labels.py)
        except (UnicodeDecodeError, OSError, ValueError):
            left.append((rel, "binary"))
            continue
        if lines and lines[-1] == "":
            lines = lines[:-1]
        files.append((rel, tuple(lines)))
    return Tree(tuple(files), tuple(left))


def request_text(prompt: str, tree: Tree) -> str:
    text = deliver(prompt).rstrip("\n") + "\n\n# The files\n\n"
    text += "".join(label_chunks.file_block(rel, lines) for rel, lines in tree.files)
    tail = ["# Files not included", ""]
    tail += [f"- {rel}: {why}" for rel, why in tree.left_out] or ["none"]
    return text + "\n".join(tail) + "\n"


def estimate_tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN)


# ------------------------------------------------------------------ the conversation
def split_answers(answer: str) -> list[str]:
    """The model's answers in ``answer.md``, in order (one if there are no turn markers)."""
    if not TURN_RE.search(answer):
        return [answer] if answer.strip() else []
    chunks = TURN_RE.split(answer)
    return [c.strip("\n") for c in chunks[1:]]


def contents(first: str, answers: Sequence[str], followups: Sequence[str]) -> list[Any]:
    """The conversation: the first request, then each answer and the follow-up after it."""
    turns: list[Any] = [{"role": "user", "parts": [{"text": first}]}]
    for i, answer in enumerate(answers):
        turns.append({"role": "model", "parts": [{"text": answer}]})
        if i < len(followups):
            turns.append({"role": "user", "parts": [{"text": followups[i]}]})
    return turns


# ------------------------------------------------------------------ the network
def http_post(url: str, headers: Mapping[str, str], body: bytes) -> tuple[int, bytes, str]:
    if not url.startswith("https://"):
        raise BotError("only https requests are sent")
    req = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:  # noqa: S310 (fixed https URL)
            return int(resp.status), bytes(resp.read()), str(resp.headers.get("Date", ""))
    except urllib.error.HTTPError as exc:
        return int(exc.code), bytes(exc.read()), str(exc.headers.get("Date", ""))
    except urllib.error.URLError as exc:
        raise BotError(f"network error: {exc.reason}") from None


def server_time(date: str) -> str:
    """The Date header as ``YYYY-MM-DDTHH:MM:SSZ``, or ``unknown``."""
    try:
        return parsedate_to_datetime(date).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, IndexError):
        return "unknown"


def _scrub(text: str, key: str) -> str:
    return text.replace(key, "[key]") if key else text


def _retry_after(body: Mapping[str, Any]) -> tuple[float | None, bool]:
    """(RetryInfo delay in seconds, whether a per-day quota was exceeded) from a 429 body."""
    delay: float | None = None
    per_day = False
    for d in body.get("error", {}).get("details", []) or []:
        kind = str(d.get("@type", ""))
        if kind.endswith("google.rpc.RetryInfo"):
            m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)s", str(d.get("retryDelay", "")))
            delay = float(m.group(1)) if m else None
        if kind.endswith("google.rpc.QuotaFailure"):
            for v in d.get("violations", []) or []:
                if "perday" in str(v.get("quotaId", "")).lower():
                    per_day = True
    return delay, per_day


@dataclass
class Reply:
    status: int
    text: str = ""
    model_version: str = ""
    finish_reason: str = ""
    waited: float = 0.0
    time_utc: str = "unknown"


def _post_json(
    url: str, turns: list[Any], key: str, post: Post, sleep: Sleep
) -> tuple[dict[str, Any], str, float]:
    """One request; on 429 waits once for RetryInfo, else stops. Returns (body, time, waited)."""
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    body = json.dumps({"contents": turns}).encode("utf-8")
    waited = 0.0
    for attempt in (1, 2):
        status, raw, date = post(url, headers, body)
        try:
            doc: dict[str, Any] = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            doc = {}
        when = server_time(date)
        if status == 200:
            return doc, when, waited
        message = _scrub(str(doc.get("error", {}).get("message", "")), key)
        if status == 429:
            delay, per_day = _retry_after(doc)
            if per_day:
                raise DailyQuota("HTTP 429: the daily quota is used up; stop for today", when, 429)
            if delay is not None and attempt == 1 and delay <= MAX_WAIT_SECONDS:
                sleep(delay)
                waited = delay
                continue
            if attempt == 2:
                raise BotError(
                    f"HTTP 429 again after the RetryInfo wait; stopped. {message}", when, 429
                )
            raise BotError(
                f"HTTP 429 without a usable RetryInfo delay; stopped. {message}", when, 429
            )
        raise BotError(f"HTTP {status}; stopped. {message}".strip(), when, status)
    raise BotError("unreachable: the request loop ended without a result")


def send(turns: list[Any], key: str, post: Post, sleep: Sleep) -> Reply:
    """One generateContent request."""
    doc, when, waited = _post_json(ENDPOINT.format(model=MODEL), turns, key, post, sleep)
    cands = doc.get("candidates") or [{}]
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
    return Reply(
        200,
        text,
        str(doc.get("modelVersion", "")),
        str(cands[0].get("finishReason", "")),
        waited,
        when,
    )


def count_tokens(turns: list[Any], key: str, post: Post, sleep: Sleep) -> tuple[int, str]:
    """ADR-0053: the exact input tokens of the body ``send`` would post, and the server time."""
    doc, when, _ = _post_json(COUNT_ENDPOINT.format(model=MODEL), turns, key, post, sleep)
    total = doc.get("totalTokens")
    if not isinstance(total, int):
        raise BotError("countTokens gave no totalTokens", when, 200)
    return total, when


# ------------------------------------------------------------------ units: a folder or a piece
@dataclass
class Unit:
    """One conversation: a whole kit folder, or one piece of a chunked folder (ADR-0053)."""

    folder: Path  # the kit folder (prompt.md lives here)
    entry: Entry
    dir: Path  # where answer.md, labeller.json, check.txt and questions.md live
    first: str  # the first user turn
    label: str
    files: int
    left_out: int
    piece: label_chunks.Piece | None = None


@dataclass
class FolderPlan:
    folder: Path
    entry: Entry
    whole: str  # the whole-folder first turn, whether or not it is chunked
    units: list[Unit] = field(default_factory=list)
    pieces: list[label_chunks.Piece] = field(default_factory=list)
    refused: str = ""
    budget: int = 0


@dataclass
class Plan:
    unit: Unit
    kind: str  # "first" or "follow-up"
    text: str  # the new user turn (the first request, or the follow-up text)
    turns: list[Any] = field(default_factory=list)
    tokens: int = 0
    exact: bool = False
    refused: str = ""

    @property
    def folder(self) -> Path:  # the directory of this conversation
        return self.unit.dir


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def body_bytes(turns: list[Any]) -> int:
    """The size of the JSON body ``send`` posts for these turns."""
    return len(json.dumps({"contents": turns}).encode("utf-8"))


def body_sha256(turns: list[Any]) -> str:
    return _sha256(json.dumps({"contents": turns}).encode("utf-8"))


def _labeller(folder: Path) -> dict[str, Any]:
    path = folder / "labeller.json"
    if path.is_file():
        doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return doc
    return {"model_requested": MODEL, "requests": [], "followups": []}


def piece_max() -> int:
    """ADR-0053 amendment: the most exact tokens a piece may count before it is sent."""
    return INPUT_LIMIT - FOLLOW_UP_ROOM


def _tokens_doc(folder: Path) -> dict[str, Any]:
    path = folder / "tokens.json"
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return doc


def load_counts(folder: Path) -> dict[str, Any]:
    """ADR-0053: exact counts, keyed by the SHA-256 of the body they were taken for."""
    counts: dict[str, Any] = _tokens_doc(folder).get("counts", {})
    return counts


def load_budget(folder: Path) -> int:
    """ADR-0053 amendment: the piece budget in use (smaller after a re-split)."""
    return int(_tokens_doc(folder).get("piece_budget", PIECE_BUDGET))


def _save_tokens(folder: Path, doc: dict[str, Any]) -> None:
    doc = {**doc, "model": MODEL, "counts": dict(sorted(doc.get("counts", {}).items()))}
    (folder / "tokens.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", "utf-8")


def _save_count(folder: Path, sha: str, record: Mapping[str, Any]) -> None:
    doc = _tokens_doc(folder)
    doc["counts"] = {**doc.get("counts", {}), sha: dict(record)}
    _save_tokens(folder, doc)


def _save_budget(folder: Path, budget: int) -> None:
    _save_tokens(folder, {**_tokens_doc(folder), "piece_budget": budget})


def _tokens(folder: Path, first: str) -> int:
    """The exact count of the first-request body if recorded, else the estimate."""
    total = load_counts(folder).get(body_sha256(contents(first, [], [])), {}).get("total_tokens")
    return total if isinstance(total, int) else estimate_tokens(first)


def _plan_record(pieces: Sequence[label_chunks.Piece], budget: int) -> dict[str, Any]:
    return {
        "piece_budget": budget,
        "pieces": [
            {"index": p.index, "groups": list(p.groups), "files": list(p.files)} for p in pieces
        ],
    }


def plan_units(folder: Path, entry: Entry, cache: Path) -> FolderPlan:
    """The conversations of one kit folder: the whole folder, or its pieces (ADR-0053)."""
    prompt = (folder / "prompt.md").read_text(encoding="utf-8")
    root = extracted_root(entry, cache)
    if not root.is_dir():
        raise BotError(f"{entry.repo}: pinned tree not fetched (scripts/fetch_corpus.py)")
    tree = read_tree(root)
    whole = request_text(prompt, tree)
    fp = FolderPlan(folder, entry, whole)
    pieces_dir = folder / "pieces"
    whole_count = load_counts(folder).get(body_sha256(contents(whole, [], [])), {})
    refused_whole = "refused" in whole_count  # ADR-0053 amendment: then it is chunked
    if not pieces_dir.is_dir() and not refused_whole and _tokens(folder, whole) <= INPUT_LIMIT:
        unit = Unit(folder, entry, folder, whole, folder.name, len(tree.files), len(tree.left_out))
        fp.units = [unit]
        return fp
    delivered = deliver(prompt)
    paths = [rel for rel, _ in tree.files]
    blocks = {rel: label_chunks.file_block(rel, lines) for rel, lines in tree.files}
    empty = label_chunks.Piece(1, (), ())
    fixed = estimate_tokens(label_chunks.piece_text(delivered, empty, 1, paths, {}, tree.left_out))
    piece_budget = load_budget(folder)
    budget = piece_budget - fixed - NOTE_SLACK
    try:
        pieces = label_chunks.split([(r, estimate_tokens(b)) for r, b in blocks.items()], budget)
    except label_chunks.ChunkError as exc:
        fp.refused = f"cannot be chunked ({exc}): label this folder by hand"
        return fp
    recorded = pieces_dir / "plan.json"
    record = _plan_record(pieces, piece_budget)
    if recorded.is_file() and json.loads(recorded.read_text("utf-8")) != record:
        raise BotError(f"{folder.name}: pieces/plan.json no longer matches the tree and prompt")
    fp.pieces = pieces
    fp.budget = piece_budget
    for piece in pieces:
        text = label_chunks.piece_text(delivered, piece, len(pieces), paths, blocks, tree.left_out)
        fp.units.append(
            Unit(
                folder,
                entry,
                pieces_dir / f"p{piece.index:02d}",
                text,
                f"{folder.name} piece {piece.index}/{len(pieces)}",
                len(piece.files),
                len(tree.left_out),
                piece,
            )
        )
    return fp


def plan_unit(unit: Unit, follow_up: str | None) -> Plan:
    answer_path = unit.dir / "answer.md"
    previous = answer_path.read_text(encoding="utf-8") if answer_path.is_file() else ""
    answers = split_answers(previous)
    meta = _labeller(unit.dir)
    prompt = (unit.folder / "prompt.md").read_text(encoding="utf-8")
    if follow_up is None:
        if answers:
            raise BotError(f"{unit.label}: answer.md exists; use --follow-up to continue")
        turns = contents(unit.first, [], [])
        sha = body_sha256(turns)
        total = load_counts(unit.folder).get(sha, {}).get("total_tokens")
        exact = isinstance(total, int)
        tokens = total if isinstance(total, int) else estimate_tokens(unit.first)
        plan = Plan(unit, "first", unit.first, turns, tokens, exact)
        if unit.piece is not None and not exact:  # ADR-0053 amendment
            plan.refused = "no exact count yet: run --count-tokens first"
            return plan
        if unit.piece is not None and tokens > piece_max():
            plan.refused = "counts over the piece limit: run --count-tokens to re-split"
            return plan
    else:
        if not answers:
            raise BotError(f"{unit.label}: no answer yet; a follow-up needs one")
        source = unit.dir / ("check.txt" if follow_up == "check" else "questions.md")
        if not source.is_file():
            raise BotError(f"{unit.label}: {source.name} not found")
        text = source.read_text(encoding="utf-8")
        if follow_up == "check" and text.strip() == "pass":
            raise BotError(f"{unit.label}: the check passed; there is nothing to fix")
        if meta.get("prompt_sha256") not in (None, _sha256(prompt.encode("utf-8"))):
            raise BotError(f"{unit.label}: prompt.md changed since the first request")
        turns = contents(unit.first, answers, [*meta.get("followups", []), text])
        size = sum(len(t["parts"][0]["text"]) for t in turns)
        plan = Plan(unit, "follow-up", text, turns, -(-size // CHARS_PER_TOKEN))
    if plan.tokens > INPUT_LIMIT:
        plan.refused = "over the input limit: label this folder by hand"
    return plan


def describe(plan: Plan) -> str:
    what = "first request" if plan.kind == "first" else "follow-up"
    size = (
        f"{plan.tokens} tokens (exact)"
        if plan.exact
        else (f"~{plan.tokens} tokens (characters / {CHARS_PER_TOKEN})")
    )
    line = (
        f"{plan.unit.label} {plan.unit.entry.repo}: {what}, {plan.unit.files} files sent, "
        f"{plan.unit.left_out} left out, {size}, {body_bytes(plan.turns)} bytes"
    )
    return line + (f"; REFUSED, {plan.refused}" if plan.refused else "")


def _log(log: Path, record: Mapping[str, Any]) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def run_plan(plan: Plan, key: str, post: Post, sleep: Sleep, log: Path) -> Reply:
    unit = plan.unit
    meta = _labeller(unit.dir)
    prompt_bytes = (unit.folder / "prompt.md").read_bytes()
    body_size = body_bytes(plan.turns)
    record = {"folder": unit.label, "bytes": body_size, "estimated_tokens": plan.tokens}
    try:
        reply = send(plan.turns, key, post, sleep)
    except BotError as exc:
        _log(log, {**record, "time_utc": exc.time_utc, "outcome": _scrub(str(exc), key)})
        raise
    _log(
        log,
        {
            **record,
            "time_utc": reply.time_utc,
            "http_status": reply.status,
            "model_version": reply.model_version,
            "waited_seconds": reply.waited,
        },
    )
    if not reply.text.strip():
        raise BotError(f"{unit.label}: empty reply (finishReason {reply.finish_reason!r})")
    unit.dir.mkdir(parents=True, exist_ok=True)
    _append_turn(unit.dir / "answer.md", _scrub(reply.text, key))
    meta.update(
        {
            "model_requested": MODEL,
            "prompt_sha256": _sha256(prompt_bytes),
            "tree_sha256": unit.entry.tree_sha256,
        }
    )
    if plan.kind == "follow-up":
        meta["followups"] = [*meta.get("followups", []), plan.text]
    meta["requests"] = [
        *meta.get("requests", []),
        {
            "time_utc": reply.time_utc,
            "kind": plan.kind,
            "model_version": reply.model_version,
            "finish_reason": reply.finish_reason,
            "request_bytes": body_size,
            "estimated_tokens": plan.tokens,
        },
    ]
    meta["request_count"] = len(meta["requests"])
    (unit.dir / "labeller.json").write_text(
        json.dumps(meta, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return reply


def _append_turn(path: Path, text: str) -> None:
    previous = path.read_text(encoding="utf-8") if path.is_file() else ""
    n = len(split_answers(previous)) + 1 if previous else 1
    path.write_text(
        f"{previous.rstrip(chr(10))}\n\n{TURN.format(n=n)}\n{text}\n".lstrip("\n"), encoding="utf-8"
    )


# ------------------------------------------------------------------ pieces: check and merge
def check_piece(unit: Unit, bench: Path, cache: Path) -> bool:
    """ADR-0053: the fresh_kit checker on the piece's last answer, plus the in-piece rule."""
    assert unit.piece is not None
    answer = (unit.dir / "answer.md").read_text(encoding="utf-8")
    staging = cache / "fresh-check-pieces" / unit.folder.name / unit.dir.name
    r = fresh_kit.check_answer(unit.entry, answer, staging, bench / "fresh" / "manifest.yaml")
    try:
        text = fresh_kit.extract_json(answer)
    except fresh_kit.KitError:
        text = ""
    extra = label_chunks.outside_piece(text, unit.piece.files)
    if r.status == "pass" and not extra:
        (unit.dir / "check.txt").write_text("pass\n", encoding="utf-8")
        return True
    failed = replace(r, status="fail", problems=(*r.problems, *extra))
    (unit.dir / "check.txt").write_text(fresh_kit.fix_message(failed), encoding="utf-8")
    return False


def _passed(directory: Path) -> bool:
    check = directory / "check.txt"
    return check.is_file() and check.read_text(encoding="utf-8").strip() == "pass"


def merge_pieces(fp: FolderPlan) -> bool:
    """ADR-0053: once every piece passed, append the merged turn to the folder's answer.md."""
    if not fp.units or not all(_passed(u.dir) for u in fp.units):
        return False
    answers = [
        split_answers((u.dir / "answer.md").read_text(encoding="utf-8"))[-1] for u in fp.units
    ]
    jsons = [fresh_kit.extract_json(a) for a in answers]
    merged = label_chunks.merge(fp.entry.repo, fresh_kit.CORPUS, jsons)
    _append_turn(fp.folder / "answer.md", label_chunks.merged_answer(fp.pieces, answers, merged))
    plan_path = fp.folder / "pieces" / "plan.json"
    requests = []
    for u in fp.units:
        assert u.piece is not None
        requests += [{**r, "piece": u.piece.index} for r in _labeller(u.dir)["requests"]]
    first = _labeller(fp.units[0].dir)
    meta = {
        "model_requested": MODEL,
        "prompt_sha256": first.get("prompt_sha256"),
        "tree_sha256": fp.entry.tree_sha256,
        "chunked": {
            "pieces": len(fp.units),
            "piece_budget": fp.budget,
            "plan_sha256": _sha256(plan_path.read_bytes()),
        },
        "requests": requests,
        "request_count": len(requests),
    }
    (fp.folder / "labeller.json").write_text(
        json.dumps(meta, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return True


# ------------------------------------------------------------------ the command
def select(entries: Sequence[Entry], out: Path, folders: Sequence[str]) -> list[tuple[Path, Entry]]:
    """Kit folders in walk order, up to the first that does not exist; ``folders`` narrows them."""
    chosen = []
    for i, entry in enumerate(entries, start=1):
        folder = out / fresh_kit.folder_name(i, entry.repo)
        if not folder.is_dir():
            break
        if folders and folder.name[:2] not in folders:
            continue
        chosen.append((folder, entry))
    return chosen


def _count_all(
    fplans: Sequence[FolderPlan],
    cache: Path,
    key: str,
    post: Post,
    sleep: Sleep,
    log: Path,
) -> None:
    """ADR-0053 and its amendment: count each pending first-request body.

    The whole body first, unless the estimate is over SKIP_WHOLE_FACTOR x the input limit; a
    whole body that countTokens refuses (400/413) is recorded and the folder is chunked. Then the
    pieces; if any counts over piece_max() (or is refused), the folder is re-split with a smaller
    budget and the new pieces are counted, at most MAX_RESPLITS times.
    """

    def count(folder: Path, label: str, first: str) -> dict[str, Any]:
        turns = contents(first, [], [])
        sha = body_sha256(turns)
        known = load_counts(folder).get(sha)
        if known is not None:
            print(f"{label}: already counted")
            return dict(known)
        record: dict[str, Any] = {"label": label, "request_bytes": body_bytes(turns)}
        try:
            total, when = count_tokens(turns, key, post, sleep)
            record |= {"total_tokens": total, "time_utc": when}
            print(f"{label}: {total} tokens (exact), {record['request_bytes']} bytes")
        except DailyQuota:
            raise
        except BotError as exc:
            if exc.status not in (400, 413):
                raise
            record |= {"refused": f"HTTP {exc.status}", "time_utc": exc.time_utc}
            print(f"{label}: countTokens refused the body (HTTP {exc.status})")
        _log(log, {"mode": "count-tokens", **record})
        _save_count(folder, sha, record)
        return record

    for fp in fplans:
        if (fp.folder / "answer.md").is_file():
            continue
        sent = (fp.folder / "pieces").is_dir()
        if not sent:
            if estimate_tokens(fp.whole) > SKIP_WHOLE_FACTOR * INPUT_LIMIT:
                print(f"{fp.folder.name}: whole-body count skipped (estimate over 2x the limit)")
            else:
                count(fp.folder, f"{fp.folder.name} whole folder", fp.whole)
        again = plan_units(fp.folder, fp.entry, cache)
        for round_ in range(MAX_RESPLITS + 1):
            if again.refused or not again.pieces:
                break
            targets = []  # ADR-0053 amendment: a budget under which each over piece fits
            for unit in again.units:
                if (unit.dir / "answer.md").is_file():
                    continue
                record = count(fp.folder, unit.label, unit.first)
                total = record.get("total_tokens")
                est = estimate_tokens(unit.first)
                if not isinstance(total, int):
                    targets.append(est // 2)  # refused body: half its estimate
                elif total > piece_max():
                    targets.append(est * piece_max() * 9 // (total * 10))
            if not targets:
                print(f"{fp.folder.name}: every piece counts under {piece_max()} tokens")
                break
            if sent:
                print(f"{fp.folder.name}: a piece is over, but pieces were sent; label by hand")
                break
            if round_ == MAX_RESPLITS:
                print(
                    f"{fp.folder.name}: pieces still over after {MAX_RESPLITS} re-splits; "
                    "label this folder by hand"
                )
                break
            budget = min([*targets, again.budget - 1])
            print(f"{fp.folder.name}: a piece is over; re-split with budget {budget}")
            _save_budget(fp.folder, budget)
            again = plan_units(fp.folder, fp.entry, cache)
        if again.refused:
            print(f"{fp.folder.name}: {again.refused}")


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] = os.environ,
    post: Post = http_post,
    sleep: Sleep = time.sleep,
    bench: Path = BENCH,
    cache: Path | None = None,
    log: Path | None = None,
    check: Callable[[Path], int] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path.home() / "orthrus-labelling")
    parser.add_argument("--folder", action="append", default=[], help="two-digit NN; repeatable")
    parser.add_argument("--piece", type=int, help="a piece of a chunked folder (ADR-0053)")
    parser.add_argument("--follow-up", choices=("check", "questions"))
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--count-tokens", action="store_true")
    args = parser.parse_args(argv)
    cache = cache or cache_dir(environ)
    log = log or cache / "label_bot.log"
    try:
        if (bench / "fresh" / RELABEL).exists():
            raise BotError(f"bench/fresh/{RELABEL} exists: draw #2 labels are never edited")
        if args.send and args.count_tokens:
            raise BotError("--count-tokens and --send are separate runs")
        if args.follow_up and len(args.folder) != 1:
            raise BotError("--follow-up needs exactly one --folder")
        if args.piece is not None and not args.follow_up:
            raise BotError("--piece is for a follow-up to one piece")
        if args.count_tokens and args.follow_up:
            raise BotError("--count-tokens counts first requests only")
        entries = load_manifest("fresh", bench)
        fplans = [plan_units(f, e, cache) for f, e in select(entries, args.out, args.folder)]
        plans: list[Plan] = []
        if args.follow_up:
            if not fplans:
                raise BotError(f"folder {args.folder[0]} not found")
            fp = fplans[0]
            if fp.refused:
                raise BotError(f"{fp.folder.name}: {fp.refused}")
            if fp.pieces and args.piece is None:
                raise BotError(f"{fp.folder.name} is chunked: name the piece with --piece")
            if not fp.pieces and args.piece is not None:
                raise BotError(f"{fp.folder.name} is not chunked: --piece does not apply")
            index = (args.piece or 1) - 1
            if not 0 <= index < len(fp.units):
                raise BotError(f"{fp.folder.name} has no piece {args.piece}")
            plans = [plan_unit(fp.units[index], args.follow_up)]
        else:
            for fp in fplans:
                if fp.refused:
                    print(f"{fp.folder.name} {fp.entry.repo}: REFUSED, {fp.refused}")
                    continue
                if fp.pieces:
                    print(f"{fp.folder.name} {fp.entry.repo}: chunked into {len(fp.pieces)} pieces")
                pending = [u for u in fp.units if not (u.dir / "answer.md").is_file()]
                mine = [plan_unit(u, None) for u in pending]
                for plan in mine:
                    print(describe(plan))
                plans += mine
        for plan in plans:
            if plan.kind == "follow-up":
                print(describe(plan))
                print(f"  follow-up text ({args.follow_up}):")
                print("".join(f"    {line}\n" for line in plan.text.splitlines()), end="")
        refused_folders = sum(1 for fp in fplans if fp.refused) if not args.follow_up else 0
        if not args.send and not args.count_tokens:
            refused = sum(1 for plan in plans if plan.refused)
            pieces = sum(1 for plan in plans if plan.unit.piece and not plan.refused)
            print(
                f"dry run: nothing sent; --send would send {len(plans) - refused} requests "
                f"({pieces} of them pieces) and skip {refused} refused (over a limit, or a piece "
                f"not yet counted) and {refused_folders} folders that cannot be chunked"
            )
            return 0
        key = environ.get(KEY_ENV, "")
        if not key:
            raise BotError(f"{KEY_ENV} is not set")
        if args.count_tokens:
            _count_all(fplans, cache, key, post, sleep, log)
            return 0
        run_check = check or (lambda out: fresh_kit.main(["check", "--out", str(out)]))
        by_folder = {fp.folder: fp for fp in fplans}
        for plan in plans:
            unit = plan.unit
            if plan.refused:
                print(f"{unit.label}: skipped, {plan.refused}")
                continue
            fp = by_folder[unit.folder]
            if unit.piece is not None:
                record = unit.folder / "pieces" / "plan.json"
                if not record.is_file():
                    record.parent.mkdir(parents=True, exist_ok=True)
                    record.write_text(
                        json.dumps(_plan_record(fp.pieces, fp.budget), indent=1) + "\n",
                        encoding="utf-8",
                    )
            reply = run_plan(plan, key, post, sleep, log)
            print(f"{unit.label}: saved answer.md (model {reply.model_version or '?'})")
            if unit.piece is not None:
                ok = check_piece(unit, bench, cache)
                print(f"{unit.label}: piece check {'pass' if ok else 'FAIL (see check.txt)'}")
                if not (ok and merge_pieces(fp)):
                    continue
                print(f"{unit.folder.name}: every piece passed; merged into answer.md")
            run_check(args.out)
            status = (unit.folder / "check.txt").read_text(encoding="utf-8").strip()
            verdict = "pass" if status == "pass" else "FAIL (see check.txt)"
            print(f"{unit.folder.name}: check {verdict}")
            repo_dir = bench / "fresh" / unit.entry.repo.replace("/", "__")
            if status == "pass" and (repo_dir / "labels.yaml").is_file():
                copy = (unit.folder / "labeller.json").read_bytes()
                (repo_dir / "labeller.json").write_bytes(copy)
        return 0
    except DailyQuota as exc:
        print(f"label_bot: {exc}", file=sys.stderr)
        return 3
    except (BotError, fresh_kit.KitError, FetchError, OSError) as exc:  # no traceback, no key
        key = environ.get(KEY_ENV, "")
        print(f"label_bot: {_scrub(str(exc), key)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
