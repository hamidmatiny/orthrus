"""Send fresh-set kit folders to the Gemini API free tier (ADR-0041 O3(a), O4(a)).

    uv run python bench/label_bot.py [--out DIR] [--folder NN ...]            # dry run
    uv run python bench/label_bot.py [--out DIR] [--folder NN ...] --send     # the operator only
    uv run python bench/label_bot.py --out DIR --folder NN --follow-up check|questions [--send]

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
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fresh_kit
from bench.corpora import BENCH, Entry, FetchError, cache_dir, extracted_root, load_manifest
from bench.labels import read_lines

MODEL = "gemini-3.8-flash"  # ADR-0041 O4(a)
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
KEY_ENV = "GEMINI_API_KEY"
INPUT_LIMIT = 1_048_576  # tokens, ADR-0041 O4(a)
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

# ADR-0041, implementation: the three template passages that assume a ZIP and code execution,
# and what the API request says instead. Each must occur exactly once in prompt.md.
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
)

# (status, body, the response's Date header). Bench code never reads the clock (ADR-0007
# O11): the request time recorded is the API server's Date header.
Post = Callable[[str, Mapping[str, str], bytes], tuple[int, bytes, str]]
Sleep = Callable[[float], None]


class BotError(Exception):
    """The script cannot go on. Its message never holds the key."""

    def __init__(self, message: str, time_utc: str = "unknown") -> None:
        super().__init__(message)
        self.time_utc = time_utc  # the API server's Date header, when a response gave one


class DailyQuota(BotError):
    """The free tier's daily quota is used up: stop for the day."""


# ------------------------------------------------------------------ the request
def deliver(prompt: str) -> str:
    """``prompt.md`` with ADR-0041's three delivery passages replaced; fails closed."""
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
    parts = [deliver(prompt).rstrip("\n"), "", "# The files", ""]
    for rel, lines in tree.files:
        parts.append(f"=== FILE: {rel} ===")
        parts.extend(f"{n}: {line}" for n, line in enumerate(lines, start=1))
        parts.append("")
    parts += ["# Files not included", ""]
    parts += [f"- {rel}: {why}" for rel, why in tree.left_out] or ["none"]
    return "\n".join(parts) + "\n"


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


def send(turns: list[Any], key: str, post: Post, sleep: Sleep) -> Reply:
    """One generateContent request; on 429 waits once for RetryInfo, else stops."""
    url = ENDPOINT.format(model=MODEL)
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    body = json.dumps({"contents": turns}).encode("utf-8")
    waited = 0.0
    for attempt in (1, 2):
        status, raw, date = post(url, headers, body)
        try:
            doc: dict[str, Any] = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            doc = {}
        if status == 200:
            cands = doc.get("candidates") or [{}]
            parts = (cands[0].get("content") or {}).get("parts") or []
            text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
            return Reply(
                200,
                text,
                str(doc.get("modelVersion", "")),
                str(cands[0].get("finishReason", "")),
                waited,
                server_time(date),
            )
        message = _scrub(str(doc.get("error", {}).get("message", "")), key)
        when = server_time(date)
        if status == 429:
            delay, per_day = _retry_after(doc)
            if per_day:
                raise DailyQuota("HTTP 429: the daily quota is used up; stop for today", when)
            if delay is not None and attempt == 1 and delay <= MAX_WAIT_SECONDS:
                sleep(delay)
                waited = delay
                continue
            if attempt == 2:
                raise BotError(f"HTTP 429 again after the RetryInfo wait; stopped. {message}", when)
            raise BotError(f"HTTP 429 without a usable RetryInfo delay; stopped. {message}", when)
        raise BotError(f"HTTP {status}; stopped. {message}".strip(), when)
    raise BotError("unreachable: the request loop ended without a result")


# ------------------------------------------------------------------ one folder
@dataclass
class Plan:
    folder: Path
    entry: Entry
    kind: str  # "first" or "follow-up"
    text: str  # the new user turn (the first request, or the follow-up text)
    turns: list[Any] = field(default_factory=list)
    files: int = 0
    left_out: int = 0
    tokens: int = 0
    refused: str = ""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _labeller(folder: Path) -> dict[str, Any]:
    path = folder / "labeller.json"
    if path.is_file():
        doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return doc
    return {"model_requested": MODEL, "requests": [], "followups": []}


def plan_folder(folder: Path, entry: Entry, cache: Path, follow_up: str | None) -> Plan:
    prompt = (folder / "prompt.md").read_text(encoding="utf-8")
    root = extracted_root(entry, cache)
    if not root.is_dir():
        raise BotError(f"{entry.repo}: pinned tree not fetched (scripts/fetch_corpus.py)")
    tree = read_tree(root)
    first = request_text(prompt, tree)
    answer_path = folder / "answer.md"
    previous = answer_path.read_text(encoding="utf-8") if answer_path.is_file() else ""
    answers = split_answers(previous)
    meta = _labeller(folder)
    if follow_up is None:
        if answers:
            raise BotError(f"{folder.name}: answer.md exists; use --follow-up to continue")
        kind, text, turns = "first", first, contents(first, [], [])
    else:
        if not answers:
            raise BotError(f"{folder.name}: no answer yet; a follow-up needs one")
        source = folder / ("check.txt" if follow_up == "check" else "questions.md")
        if not source.is_file():
            raise BotError(f"{folder.name}: {source.name} not found")
        text = source.read_text(encoding="utf-8")
        if follow_up == "check" and text.strip() == "pass":
            raise BotError(f"{folder.name}: the check passed; there is nothing to fix")
        if meta.get("prompt_sha256") not in (None, _sha256(prompt.encode("utf-8"))):
            raise BotError(f"{folder.name}: prompt.md changed since the first request")
        kind = "follow-up"
        turns = contents(first, answers, [*meta.get("followups", []), text])
    size = sum(len(t["parts"][0]["text"]) for t in turns)
    tokens = -(-size // CHARS_PER_TOKEN)
    refused = "over the input limit: label this folder by hand" if tokens > INPUT_LIMIT else ""
    return Plan(
        folder, entry, kind, text, turns, len(tree.files), len(tree.left_out), tokens, refused
    )


def body_bytes(turns: list[Any]) -> int:
    """The size of the JSON body ``send`` posts for these turns."""
    return len(json.dumps({"contents": turns}).encode("utf-8"))


def describe(plan: Plan) -> str:
    what = "first request" if plan.kind == "first" else "follow-up"
    line = (
        f"{plan.folder.name} {plan.entry.repo}: {what}, {plan.files} files sent, "
        f"{plan.left_out} left out, ~{plan.tokens} tokens (characters / {CHARS_PER_TOKEN}), "
        f"{body_bytes(plan.turns)} bytes"
    )
    return line + (f"; REFUSED, {plan.refused}" if plan.refused else "")


def _log(log: Path, record: Mapping[str, Any]) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def run_plan(plan: Plan, key: str, post: Post, sleep: Sleep, log: Path) -> Reply:
    folder = plan.folder
    meta = _labeller(folder)
    prompt_bytes = (folder / "prompt.md").read_bytes()
    body_size = body_bytes(plan.turns)
    try:
        reply = send(plan.turns, key, post, sleep)
    except BotError as exc:
        _log(
            log,
            {
                "time_utc": exc.time_utc,
                "folder": folder.name,
                "bytes": body_size,
                "estimated_tokens": plan.tokens,
                "outcome": _scrub(str(exc), key),
            },
        )
        raise
    _log(
        log,
        {
            "time_utc": reply.time_utc,
            "folder": folder.name,
            "bytes": body_size,
            "estimated_tokens": plan.tokens,
            "http_status": reply.status,
            "model_version": reply.model_version,
            "waited_seconds": reply.waited,
        },
    )
    if not reply.text.strip():
        raise BotError(f"{folder.name}: empty reply (finishReason {reply.finish_reason!r})")
    answer_path = folder / "answer.md"
    previous = answer_path.read_text(encoding="utf-8") if answer_path.is_file() else ""
    n = len(split_answers(previous)) + 1 if previous else 1
    text = _scrub(reply.text, key)
    answer_path.write_text(
        f"{previous.rstrip(chr(10))}\n\n{TURN.format(n=n)}\n{text}\n".lstrip("\n"), encoding="utf-8"
    )
    meta.update(
        {
            "model_requested": MODEL,
            "prompt_sha256": _sha256(prompt_bytes),
            "tree_sha256": plan.entry.tree_sha256,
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
    (folder / "labeller.json").write_text(
        json.dumps(meta, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return reply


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
    parser.add_argument("--follow-up", choices=("check", "questions"))
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args(argv)
    cache = cache or cache_dir(environ)
    log = log or cache / "label_bot.log"
    try:
        if (bench / "fresh" / RELABEL).exists():
            raise BotError(f"bench/fresh/{RELABEL} exists: draw #2 labels are never edited")
        if args.follow_up and len(args.folder) != 1:
            raise BotError("--follow-up needs exactly one --folder")
        entries = load_manifest("fresh", bench)
        chosen = select(entries, args.out, args.folder)
        plans = []
        for folder, entry in chosen:
            has_answer = (folder / "answer.md").is_file()
            if args.follow_up is None and has_answer:
                continue
            plans.append(plan_folder(folder, entry, cache, args.follow_up))
        for plan in plans:
            print(describe(plan))
            if plan.kind == "follow-up":
                print(f"  follow-up text ({args.follow_up}):")
                print("".join(f"    {line}\n" for line in plan.text.splitlines()), end="")
        if not args.send:
            refused = sum(1 for plan in plans if plan.refused)
            print(
                f"dry run: nothing sent; --send would send {len(plans) - refused} requests "
                f"and skip {refused} folders over the input limit"
            )
            return 0
        key = environ.get(KEY_ENV, "")
        if not key:
            raise BotError(f"{KEY_ENV} is not set")
        run_check = check or (lambda out: fresh_kit.main(["check", "--out", str(out)]))
        for plan in plans:
            if plan.refused:
                print(f"{plan.folder.name}: skipped, {plan.refused}")
                continue
            reply = run_plan(plan, key, post, sleep, log)
            print(f"{plan.folder.name}: saved answer.md (model {reply.model_version or '?'})")
            run_check(args.out)
            status = (plan.folder / "check.txt").read_text(encoding="utf-8").strip()
            verdict = "pass" if status == "pass" else "FAIL (see check.txt)"
            print(f"{plan.folder.name}: check {verdict}")
            repo_dir = bench / "fresh" / plan.entry.repo.replace("/", "__")
            if status == "pass" and (repo_dir / "labels.yaml").is_file():
                copy = (plan.folder / "labeller.json").read_bytes()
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
