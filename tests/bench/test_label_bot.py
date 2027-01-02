"""bench/label_bot.py (ADR-0041 O3(a), O4(a)): the request, its pacing and the key's safety."""

from __future__ import annotations

import hashlib
import json
import re
import signal
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from bench import label_bot as bot
from bench import label_chunks
from bench.corpora import fetch, load_manifest
from bench.labels import read_lines
from tests.bench.tarballs import gz_tarball, tree_sha256
from tests.bench.test_fresh_kit import (  # noqa: F401
    APP,
    COMMIT,
    _answer,
    _label,
    _limits,
    bench,
    kit,
)
from tests.conftest import REPO

KEY = "AIza" + "Q7testkeyZZ9" * 3  # a fake key, built so no key-shaped literal is tracked
DATE = "Fri, 01 Jan 2027 12:00:00 GMT"  # the response Date header
TEMPLATE = REPO / "docs" / "fresh-set-labelling-prompt-template.md"


class FakeApi:
    """Records each request; answers from a queue of (status, body) pairs."""

    def __init__(self, *replies: tuple[int, Any]) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def __call__(self, url: str, headers: Mapping[str, str], body: bytes) -> tuple[int, bytes, str]:
        self.calls.append((url, dict(headers), json.loads(body)))
        status, doc = self.replies.pop(0)
        return status, json.dumps(doc).encode("utf-8"), DATE


def _ok(text: str, version: str = "gemini-3.8-flash-001") -> tuple[int, Any]:
    return 200, {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
        "modelVersion": version,
    }


def _kit_folder(bench: Path, out: Path) -> Path:  # noqa: F811
    entry = load_manifest("fresh", bench)[0]
    kit.make_kit([entry], out, Path(bench).parent / "cache", TEMPLATE.read_text(encoding="utf-8"))
    return out / "01-acme__bot"


def _check_fn(bench: Path) -> Any:  # noqa: F811
    def run(out: Path) -> int:
        entries = load_manifest("fresh", bench)
        kit.run_check(entries, out, bench.parent / "staging", bench / "fresh" / "manifest.yaml")
        return 0

    return run


def _main(
    bench: Path,  # noqa: F811
    out: Path,
    api: Any,
    *args: str,
    env: dict[str, str] | None = None,
    **kw: Any,
) -> int:
    environ = {"ORTHRUS_CACHE": str(bench.parent / "cache")} if env is None else env
    return bot.main(
        ["--out", str(out), *args],
        environ=environ,
        post=api,
        sleep=kw.pop("sleep", lambda _s: None),
        bench=bench,
        cache=bench.parent / "cache",
        log=bench.parent / "cache" / "label_bot.log",
        check=kw.pop("check", None) or _check_fn(bench),
    )


# ------------------------------------------------------------------ the request
def test_the_committed_template_takes_every_delivery_replacement() -> None:
    prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    text = bot.deliver(prompt)
    for gone in (
        "uploaded the ZIP",
        "Unzip",
        "If you cannot run code",
        "self-check with code",
        "single top-level",
    ):
        assert gone not in text, gone
    assert "`<n>: <line>`" in text and "self-check\n" in text
    assert text.count("=== FILE: <path> ===") == 2


def test_the_searches_are_reported_as_read_not_run() -> None:
    """ADR-0041 passage 4, the operator's wording."""
    prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    text = bot.deliver(prompt)
    assert "print each search" not in text and "with its hit count" not in text
    said = (
        "List each search you made by reading the files, and the number of matching lines you"
        " found. Do not claim to have run code."
    )
    assert text.count(said) == 2


def test_the_self_check_is_a_list_of_checks_with_no_run_instructions() -> None:
    """ADR-0041 passage 5."""
    prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    text = bot.deliver(prompt)
    for gone in ("UNZIPPED", 'open("labels.json")', "Self-check output", "Show its output"):
        assert gone not in text, gone
    assert "3. **Self-check result:** the checks above, applied by reading" in text
    assert 'assert ids == [f"L{i:04d}"' in text  # the checks themselves stay


def test_a_missing_delivery_passage_fails_closed() -> None:
    prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    with pytest.raises(bot.BotError, match="delivery passage occurs 0 times"):
        bot.deliver(prompt.replace("1. Unzip.", "1. Extract."))


def test_the_template_enums_are_the_schema_enums() -> None:
    schema = json.loads((REPO / "bench/scorer/labels.schema.json").read_text(encoding="utf-8"))
    props = schema["$defs"]["attributes"]["properties"]
    template = TEMPLATE.read_text(encoding="utf-8")
    for name in ("framework", "model_provider"):
        line = next(x for x in template.splitlines() if x.strip().startswith(f"- `{name}`"))
        values = re.findall(r"`([a-z0-9-]+)`", line.split("exactly one of", 1)[1].split(".")[0])
        assert values == props[name]["enum"], name
    assert {"qwen-code", "kimi-cli"} <= set(props["framework"]["enum"])  # ADR-0003 A3


def test_the_tree_is_numbered_like_the_anchor_check_and_filtered(tmp_path: Path) -> None:
    root = tmp_path / "r"
    (root / "node_modules" / "x").mkdir(parents=True)
    (root / "node_modules" / "x" / "a.js").write_text("agent()\n")
    (root / "img.png").write_bytes(b"PNG\0\0")
    (root / "big.txt").write_bytes(b"a" * (bot.MAX_FILE_BYTES + 1))
    (root / "app.py").write_bytes(b"one\r\ntwo\n\nfour\n")
    tree = bot.read_tree(root)
    assert [p for p, _ in tree.files] == ["app.py"]
    assert list(tree.files[0][1]) == read_lines(root, "app.py")[:-1]
    assert dict(tree.left_out) == {
        "big.txt": "over 1 MiB",
        "img.png": "binary",
        "node_modules/x/a.js": "ignored directory",
    }


def test_the_request_numbers_every_line_and_lists_what_is_left_out() -> None:
    tree = bot.Tree((("a.py", ("x = 1", "y = 2")),), (("b.bin", "binary"),))
    prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    text = bot.request_text(prompt, tree)
    assert "=== FILE: a.py ===\n1: x = 1\n2: y = 2\n" in text
    assert text.endswith("# Files not included\n\n- b.bin: binary\n")


# ------------------------------------------------------------------ dry run and send
def test_the_dry_run_sends_nothing_and_reads_no_key(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    api = FakeApi()
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, api, env=env) == 0
    printed = capsys.readouterr().out
    assert api.calls == []
    assert "01-acme__bot acme/bot: first request, 2 files sent, 0 left out, ~" in printed
    # ADR-0053 amendment: a whole folder, too, needs an exact count before it is sent.
    assert "REFUSED, no exact count yet: run --count-tokens first" in printed
    assert "nothing sent; --send would send 0 requests (0 of them pieces) and skip 1" in printed
    assert not (folder / "answer.md").exists() and not (folder / "labeller.json").exists()
    size = int(re.search(r"tokens \(characters / 4\), ([0-9]+) bytes", printed).group(1))
    _counted(bench, out)
    assert _main(bench, out, api, env=env) == 0
    printed = capsys.readouterr().out
    assert "first request, 2 files sent, 0 left out, 100 tokens (exact)" in printed
    assert "nothing sent; --send would send 1 requests (0 of them pieces) and skip 0" in printed
    assert api.calls == []
    api2 = FakeApi(_ok(_answer([_label()])))
    assert _main(bench, out, api2, "--send", env=env) == 0
    assert size == len(json.dumps(api2.calls[0][2]).encode("utf-8"))  # the exact body posted


def test_send_without_the_key_is_refused(bench: Path, tmp_path: Path) -> None:  # noqa: F811
    out = tmp_path / "out"
    _kit_folder(bench, out)
    api = FakeApi()
    assert _main(bench, out, api, "--send") == 1
    assert api.calls == []


def test_send_puts_the_key_in_the_header_only_and_checks_the_answer(
    bench: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    _counted(bench, out)
    api = FakeApi(_ok(_answer([_label()])))
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, api, "--send", env=env) == 0
    url, headers, body = api.calls[0]
    assert url == bot.ENDPOINT.format(model="gemini-3.8-flash") and KEY not in url
    assert headers["x-goog-api-key"] == KEY
    assert [t["role"] for t in body["contents"]] == ["user"]
    assert (
        "=== FILE: app.py ===\n1: from agents import Agent\n"
        in body["contents"][0]["parts"][0]["text"]
    )
    assert (folder / "check.txt").read_text(encoding="utf-8") == "pass\n"
    meta = json.loads((folder / "labeller.json").read_text(encoding="utf-8"))
    assert meta["model_requested"] == "gemini-3.8-flash"
    assert meta["request_count"] == 1
    assert meta["requests"][0]["model_version"] == "gemini-3.8-flash-001"
    assert meta["requests"][0]["time_utc"] == "2027-01-01T12:00:00Z"
    prompt = (folder / "prompt.md").read_bytes()
    assert meta["prompt_sha256"] == hashlib.sha256(prompt).hexdigest()
    assert meta["tree_sha256"] == load_manifest("fresh", bench)[0].tree_sha256


def test_the_key_value_never_appears_in_any_output(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    _kit_folder(bench, out)
    _counted(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    # A reply that echoes the key, then an error that echoes it.
    echoed = _answer([_label()]).replace("1. Search log", f"1. Search log {KEY}")
    assert _main(bench, out, FakeApi(_ok(echoed)), "--send", env=env) == 0
    (out / "01-acme__bot" / "check.txt").write_text("L0001: fix it\n", encoding="utf-8")
    bad = FakeApi((400, {"error": {"message": f"API key {KEY} not valid"}}))
    assert _main(bench, out, bad, "--folder", "01", "--follow-up", "check", "--send", env=env) == 1
    printed = capsys.readouterr()
    assert KEY not in printed.out and KEY not in printed.err
    assert "[key]" in printed.err
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert KEY.encode() not in path.read_bytes(), path


def test_no_file_in_the_tree_holds_a_google_api_key() -> None:
    """Tracked or untracked (not ignored), like the PEM check of ADR-0025 O5."""
    names = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        check=True,
        capture_output=True,
    ).stdout.split(b"\0")
    shape = re.compile(rb"AIza[0-9A-Za-z_\-]{35}")
    hits = [
        n
        for n in names
        if n and (REPO / n.decode()).is_file() and shape.search((REPO / n.decode()).read_bytes())
    ]
    assert hits == []


# ------------------------------------------------------------------ pacing
def test_a_429_waits_for_retry_info_once_then_sends_again() -> None:
    slept: list[float] = []
    retry = {
        "error": {
            "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "21s"}]
        }
    }
    api = FakeApi((429, retry), _ok("done"))
    reply = bot.send([], KEY, api, slept.append)
    assert (reply.text, slept, len(api.calls)) == ("done", [21.0], 2)


def test_a_second_429_stops() -> None:
    retry = {
        "error": {
            "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "2s"}]
        }
    }
    with pytest.raises(bot.BotError, match="429 again after the RetryInfo wait"):
        bot.send([], KEY, FakeApi((429, retry), (429, retry)), lambda _s: None)


def test_a_429_without_retry_info_stops_without_waiting() -> None:
    slept: list[float] = []
    with pytest.raises(bot.BotError, match="without a usable RetryInfo"):
        bot.send([], KEY, FakeApi((429, {"error": {"message": "slow down"}})), slept.append)
    assert slept == []


def test_the_daily_quota_stops_for_the_day(bench: Path, tmp_path: Path) -> None:  # noqa: F811
    out = tmp_path / "out"
    _kit_folder(bench, out)
    _counted(bench, out)
    quota = {
        "error": {
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [
                        {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}
                    ],
                },
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "30s"},
            ]
        }
    }
    slept: list[float] = []
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    api = FakeApi((429, quota))
    assert _main(bench, out, api, "--send", env=env, sleep=slept.append) == 3
    assert (slept, len(api.calls)) == ([], 1)
    log = (bench.parent / "cache" / "label_bot.log").read_text(encoding="utf-8").splitlines()
    record = json.loads(log[-1])
    assert (record["time_utc"], record["folder"]) == ("2027-01-01T12:00:00Z", "01-acme__bot")
    assert "daily quota" in record["outcome"]


def test_an_input_over_the_limit_is_refused(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    _kit_folder(bench, out)
    monkeypatch.setattr(bot, "INPUT_LIMIT", 10)
    api = FakeApi()
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, api, env=env) == 0
    printed = capsys.readouterr().out
    assert "would send 0 requests (0 of them pieces) and skip 0 refused" in printed
    assert "and 1 folders that cannot be chunked" in printed
    assert _main(bench, out, api, "--send", env=env) == 0
    assert api.calls == []
    assert "REFUSED, cannot be chunked" in capsys.readouterr().out


# ------------------------------------------------------------------ the conversation
def test_a_follow_up_resends_the_conversation_and_the_checker_reads_the_last_turn(
    bench: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    _counted(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    wrong = _answer([_label(anchor="bot = Nothing")])
    assert _main(bench, out, FakeApi(_ok(wrong)), "--send", env=env) == 0
    fix = (folder / "check.txt").read_text(encoding="utf-8")
    assert fix != "pass\n"
    api = FakeApi(_ok(_answer([_label()])))
    assert _main(bench, out, api, "--folder", "01", "--follow-up", "check", "--send", env=env) == 0
    turns = api.calls[0][2]["contents"]
    assert [t["role"] for t in turns] == ["user", "model", "user"]
    assert turns[1]["parts"][0]["text"] == wrong.strip("\n")
    assert turns[2]["parts"][0]["text"] == fix
    answer = (folder / "answer.md").read_text(encoding="utf-8")
    assert answer.count("<!-- label_bot turn ") == 2
    assert (folder / "check.txt").read_text(encoding="utf-8") == "pass\n"
    meta = json.loads((folder / "labeller.json").read_text(encoding="utf-8"))
    assert (meta["request_count"], meta["followups"]) == (2, [fix])


def test_the_checker_reads_only_the_last_turn() -> None:
    first = _answer([_label(id="L0009")])
    last = _answer([_label()])
    text = f"<!-- label_bot turn 1 -->\n{first}\n<!-- label_bot turn 2 -->\n{last}"
    assert '"L0001"' in kit.extract_json(text) and '"L0009"' not in kit.extract_json(text)
    assert kit.extract_json(last) == kit.extract_json(text)


def test_a_first_request_is_never_sent_twice(bench: Path, tmp_path: Path) -> None:  # noqa: F811
    out = tmp_path / "out"
    _kit_folder(bench, out)
    _counted(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, FakeApi(_ok(_answer([_label()]))), "--send", env=env) == 0
    api = FakeApi()
    assert _main(bench, out, api, "--send", env=env) == 0
    assert api.calls == []


def test_a_passing_folder_gets_no_check_follow_up(bench: Path, tmp_path: Path) -> None:  # noqa: F811
    out = tmp_path / "out"
    _kit_folder(bench, out)
    _counted(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, FakeApi(_ok(_answer([_label()]))), "--send", env=env) == 0
    api = FakeApi()
    assert _main(bench, out, api, "--folder", "01", "--follow-up", "check", "--send", env=env) == 1
    assert api.calls == []


def test_the_architect_relabel_path_is_refused(bench: Path, tmp_path: Path) -> None:  # noqa: F811
    out = tmp_path / "out"
    _kit_folder(bench, out)
    (bench / "fresh" / "architect_relabel.md").write_text("x\n", encoding="utf-8")
    api = FakeApi()
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, api, "--send", env=env) == 1
    assert api.calls == []


def test_the_script_never_imports_a_detector_or_scorer() -> None:
    source = (REPO / "bench" / "label_bot.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import)\s+(orthrus|bench\.scorer)", source, re.MULTILINE)


def test_a_missing_manifest_is_reported_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bench_dir = tmp_path / "bench"
    bench_dir.mkdir()
    env = {"ORTHRUS_CACHE": str(tmp_path / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench_dir, tmp_path / "out", FakeApi(), env=env) == 1
    err = capsys.readouterr().err
    assert err.startswith("label_bot: ") and "manifest.yaml" in err
    assert "Traceback" not in err and KEY not in err


# ------------------------------------------------------------------ ADR-0053: counting and chunking
def _counted(bench: Path, out: Path, total: int = 100) -> None:  # noqa: F811
    """Record an exact count for folder 01's whole body, as --count-tokens would."""
    folder = out / "01-acme__bot"
    fp = bot.plan_units(folder, load_manifest("fresh", bench)[0], bench.parent / "cache")
    sha = bot.body_sha256(bot.contents(fp.whole, [], []))
    bot._save_count(folder, sha, {"label": "01-acme__bot whole folder", "total_tokens": total})


def _count_ok(total: int) -> tuple[int, Any]:
    return 200, {"totalTokens": total, "promptTokensDetails": []}


def test_count_tokens_posts_the_send_body_and_records_the_exact_count(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    counter = FakeApi(_count_ok(1234))
    assert _main(bench, out, counter, "--count-tokens", env=env) == 0
    url, headers, body = counter.calls[0]
    assert url == bot.COUNT_ENDPOINT.format(model="gemini-3.8-flash") and KEY not in url
    assert headers["x-goog-api-key"] == KEY
    assert not (folder / "answer.md").exists()
    doc = json.loads((folder / "tokens.json").read_text(encoding="utf-8"))
    (record,) = doc["counts"].values()
    assert record["total_tokens"] == 1234 and record["time_utc"] == "2027-01-01T12:00:00Z"
    capsys.readouterr()
    assert _main(bench, out, FakeApi(), env=env) == 0  # the dry run now shows the exact count
    assert "1234 tokens (exact)" in capsys.readouterr().out
    sender = FakeApi(_ok(_answer([_label()])))
    assert _main(bench, out, sender, "--send", env=env) == 0
    assert sender.calls[0][2] == body  # byte for byte the body that was counted


def test_count_tokens_needs_the_key_and_is_not_combined_with_send(
    bench: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    _kit_folder(bench, out)
    api = FakeApi()
    assert _main(bench, out, api, "--count-tokens") == 1
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, api, "--count-tokens", "--send", env=env) == 1
    assert api.calls == []


def test_a_body_count_tokens_refuses_is_recorded_and_the_run_goes_on(
    bench: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    api = FakeApi((400, {"error": {"message": "request too large"}}), _count_ok(321))
    assert _main(bench, out, api, "--count-tokens", env=env) == 0
    counts = json.loads((folder / "tokens.json").read_text("utf-8"))["counts"]
    by_label = {c["label"]: c for c in counts.values()}
    whole = by_label["01-acme__bot whole folder"]
    assert whole["refused"] == "HTTP 400" and "total_tokens" not in whole
    # ADR-0053 amendment: a refused whole body makes the folder chunked, and its pieces are
    # counted in the same run, although its estimate is under the limit.
    assert by_label["01-acme__bot piece 1/1"]["total_tokens"] == 321
    assert len(api.calls) == 2
    api = FakeApi((403, {"error": {"message": "forbidden"}}))
    assert _main(bench, out, api, "--count-tokens", env=env) == 0  # already recorded: not resent
    assert api.calls == []


NOTES = [f"note line {i} of the design notes" for i in range(1, 2401)]
VALUES = [f"value_{i} = {i}" for i in range(1, 3001)]


@pytest.fixture
def big(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A bench/ whose fresh manifest pins `acme/bot` with two large directories."""
    members = {
        "bot-cccc/app.py": APP,
        "bot-cccc/docs/notes.py": ("\n".join(NOTES) + "\n").encode(),
        "bot-cccc/pkg/values.py": ("\n".join(VALUES) + "\n").encode(),
    }
    blob = gz_tarball(members)
    bench_dir = tmp_path / "bench"
    (bench_dir / "fresh").mkdir(parents=True)
    (bench_dir / "fresh" / "manifest.yaml").write_text(
        f'repos:\n  - repo: "acme/bot"\n    stratum: "python"\n    commit: "{COMMIT}"\n'
        f'    tarball_url: "https://codeload.github.com/acme/bot/tar.gz/{COMMIT}"\n'
        f'    tarball_sha256: "{hashlib.sha256(blob).hexdigest()}"\n'
        f"    tarball_bytes: {len(blob)}\n"
        f'    tree_sha256: "{tree_sha256(members)}"\n',
        encoding="utf-8",
    )
    cache = tmp_path / "cache"
    monkeypatch.setenv("ORTHRUS_CACHE", str(cache))
    entry = load_manifest("fresh", bench_dir)[0]
    fetch(entry, cache, _limits(), lambda _u, dest, _m: dest.write_bytes(blob))
    # Limits sized so the whole folder is over the limit and the two directories fit one each.
    est = bot.estimate_tokens
    notes = est(label_chunks.file_block("docs/notes.py", NOTES))
    app = est(label_chunks.file_block("app.py", APP.decode().splitlines()))
    prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    paths = ["app.py", "docs/notes.py", "pkg/values.py"]
    fixed = est(
        label_chunks.piece_text(
            bot.deliver(prompt, True), label_chunks.Piece(1, (), ()), 1, paths, {}, []
        )
    )
    monkeypatch.setattr(bot, "NOTE_SLACK", 50)
    monkeypatch.setattr(bot, "FOLLOW_UP_ROOM", 100)
    monkeypatch.setattr(bot, "PIECE_BUDGET", fixed + 50 + notes + app + 5)
    tree = bot.Tree(
        (
            ("app.py", tuple(APP.decode().splitlines())),
            ("docs/notes.py", tuple(NOTES)),
            ("pkg/values.py", tuple(VALUES)),
        ),
        (),
    )
    monkeypatch.setattr(bot, "INPUT_LIMIT", est(bot.request_text(prompt, tree, True)) - 1)
    return bench_dir


def _big_sizes() -> tuple[int, int]:
    """(the fixed part of a piece of the big fixture, the estimate of docs/notes.py's block)."""
    est = bot.estimate_tokens
    prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    paths = ["app.py", "docs/notes.py", "pkg/values.py"]
    empty = label_chunks.Piece(1, (), ())
    fixed = est(label_chunks.piece_text(bot.deliver(prompt, True), empty, 1, paths, {}, []))
    return fixed, est(label_chunks.file_block("docs/notes.py", NOTES))


def _piece_answer(labels: list[dict[str, object]]) -> str:
    return _answer(labels)


def _count_big(big: Path, out: Path, env: dict[str, str], *piece_counts: int) -> FakeApi:
    """--count-tokens on the big fixture: the whole body over the limit, then each piece."""
    counts = piece_counts or (10, 10)
    api = FakeApi(_count_ok(bot.INPUT_LIMIT + 1), *(_count_ok(n) for n in counts))
    assert _main(big, out, api, "--count-tokens", env=env) == 0
    return api


VALUE_LABEL = {
    "id": "L0001",
    "file": "pkg/values.py",
    "line_start": 3,
    "line_end": 3,
    "anchor_line": 3,
    "anchor": "value_3 = 3",
    "polarity": "negative",
    "kind": "framework_agent",
    "rule": "D2",
    "note": "a plain assignment a detector could misread",
}


def test_an_over_limit_folder_is_chunked_by_directory_in_the_dry_run(
    big: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache")}
    assert _main(big, out, FakeApi(), env=env) == 0
    printed = capsys.readouterr().out
    assert "01-acme__bot acme/bot: chunked into 2 pieces" in printed
    assert "01-acme__bot piece 1/2 acme/bot: first request, 2 files sent" in printed
    assert "01-acme__bot piece 2/2 acme/bot: first request, 1 files sent" in printed
    assert "piece 1/2 acme/bot: first request" in printed
    assert printed.count("REFUSED, no exact count yet: run --count-tokens first") == 2
    assert "would send 0 requests (0 of them pieces) and skip 2 refused" in printed


def test_a_chunked_folder_is_sent_piece_by_piece_checked_and_merged(
    big: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    _count_big(big, out, env)
    api = FakeApi(_ok(_piece_answer([_label()])), _ok(_piece_answer([VALUE_LABEL])))
    assert _main(big, out, api, "--send", env=env) == 0
    first, second = (c[2]["contents"][0]["parts"][0]["text"] for c in api.calls)
    assert "piece 1 of 2" in first and "=== FILE: docs/notes.py ===" in first
    assert "=== FILE: pkg/values.py ===" not in first and "- pkg/values.py\n" in first
    assert "piece 2 of 2" in second and "=== FILE: pkg/values.py ===" in second
    for n in (1, 2):
        assert (folder / "pieces" / f"p0{n}" / "check.txt").read_text("utf-8") == "pass\n"
    merged = json.loads(kit.extract_json((folder / "answer.md").read_text(encoding="utf-8")))
    assert [(x["id"], x["file"]) for x in merged["labels"]] == [
        ("L0001", "app.py"),
        ("L0002", "pkg/values.py"),
    ]
    assert (folder / "check.txt").read_text(encoding="utf-8") == "pass\n"
    meta = json.loads((folder / "labeller.json").read_text(encoding="utf-8"))
    assert meta["chunked"]["pieces"] == 2 and meta["request_count"] == 2
    assert [r["piece"] for r in meta["requests"]] == [1, 2]
    plan = json.loads((folder / "pieces" / "plan.json").read_text(encoding="utf-8"))
    assert [p["files"] for p in plan["pieces"]] == [["app.py", "docs/notes.py"], ["pkg/values.py"]]


def test_a_label_outside_its_piece_fails_and_the_follow_up_goes_to_that_piece(
    big: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    _count_big(big, out, env)
    stray = {**VALUE_LABEL, "id": "L0002"}
    api = FakeApi(_ok(_piece_answer([_label(), stray])), _ok(_piece_answer([VALUE_LABEL])))
    assert _main(big, out, api, "--send", env=env) == 0
    fix = (folder / "pieces" / "p01" / "check.txt").read_text(encoding="utf-8")
    assert "L0002: pkg/values.py is not in this piece" in fix
    assert not (folder / "answer.md").exists()  # no merge until every piece passed
    assert _main(big, out, FakeApi(), "--folder", "01", "--follow-up", "check", env=env) == 1
    fixed = FakeApi(_ok(_piece_answer([_label()])))
    argv = ["--folder", "01", "--piece", "1", "--follow-up", "check", "--send"]
    assert _main(big, out, fixed, *argv, env=env) == 0
    turns = fixed.calls[0][2]["contents"]
    assert [t["role"] for t in turns] == ["user", "model", "user"] and turns[2]["parts"][0][
        "text"
    ] == fix
    assert (folder / "check.txt").read_text(encoding="utf-8") == "pass\n"


def test_a_file_over_the_piece_budget_is_a_piece_by_itself(
    big: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0055: the file goes alone, up to the exact maximum, not to hand labelling."""
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    monkeypatch.setattr(bot, "PIECE_BUDGET", bot.PIECE_BUDGET - 200)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache")}
    assert _main(big, out, FakeApi(), env=env) == 0
    printed = capsys.readouterr().out
    assert "cannot be chunked" not in printed.split("dry run:")[0]
    assert "and 0 folders that cannot be chunked" in printed
    fp = bot.plan_units(folder, load_manifest("fresh", big)[0], big.parent / "cache")
    assert [p.files for p in fp.pieces] == [("app.py",), ("docs/notes.py",), ("pkg/values.py",)]
    assert [u.hand for u in fp.units] == [False, False, False]
    assert "This piece is one file by itself, `docs/notes.py`:" in fp.units[1].first
    assert bot.estimate_tokens(fp.units[1].first) > bot.default_budget()  # over the budget


def _hand_setup(big: Path, out: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """docs/notes.py fits no request even alone; app.py and pkg/values.py do."""
    folder = _kit_folder(big, out)
    fixed, notes = _big_sizes()
    monkeypatch.setattr(bot, "PIECE_BUDGET", bot.PIECE_BUDGET - 200)
    # the maximum leaves docs/notes.py's block one token short, even alone
    monkeypatch.setattr(bot, "INPUT_LIMIT", fixed + bot.NOTE_SLACK + notes - 1 + bot.FOLLOW_UP_ROOM)
    return folder


NOTE_LABEL = {
    "id": "L0001",
    "file": "docs/notes.py",
    "line_start": 5,
    "line_end": 5,
    "anchor_line": 5,
    "anchor": "note line 5 of",
    "polarity": "negative",
    "kind": "framework_agent",
    "rule": "D2",
    "note": "design notes a detector could misread",
}


def test_a_file_that_fits_no_request_is_labelled_by_hand_and_the_rest_by_the_bot(
    big: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = _hand_setup(big, out, monkeypatch)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(big, out, FakeApi(), env=env) == 0
    printed = capsys.readouterr().out
    assert "01-acme__bot piece 2/3 acme/bot: HAND FILE docs/notes.py, ~" in printed
    assert "label this file by hand (ADR-0055), prompt in pieces/p02/request.md" in printed
    assert "skip 2 refused (over a limit, or a piece not yet counted), 1 hand files" in printed
    assert _main(big, out, FakeApi(), "--hand", env=env) == 0  # not yet: pieces 1, 3 uncounted
    assert "hand prompts wait until every other piece counts under" in capsys.readouterr().out
    assert not (folder / "pieces").exists()
    counter = FakeApi(_count_ok(bot.INPUT_LIMIT + 1), _count_ok(10), _count_ok(10))
    assert _main(big, out, counter, "--count-tokens", env=env) == 0
    assert len(counter.calls) == 3  # the whole body and pieces 1 and 3: the hand file is not
    assert "except 1 hand files (ADR-0055)" in capsys.readouterr().out
    assert _main(big, out, FakeApi(), "--hand", env=env) == 0
    fp = bot.plan_units(folder, load_manifest("fresh", big)[0], big.parent / "cache")
    request = (folder / "pieces" / "p02" / "request.md").read_text(encoding="utf-8")
    assert request == fp.units[1].first  # exactly what the bot would send for that piece
    assert "This piece is one file by itself, `docs/notes.py`:" in request
    assert "Every text file of this exact commit is included after this prompt." in request
    assert "=== FILE: docs/notes.py ===" in request and "=== FILE: app.py ===" not in request
    plan = json.loads((folder / "pieces" / "plan.json").read_text("utf-8"))
    assert [p.get("hand", False) for p in plan["pieces"]] == [False, True, False]
    sender = FakeApi(_ok(_piece_answer([_label()])), _ok(_piece_answer([VALUE_LABEL])))
    assert _main(big, out, sender, "--send", env=env) == 0
    assert len(sender.calls) == 2 and not (folder / "answer.md").exists()
    (folder / "pieces" / "p02" / "answer.md").write_text(_piece_answer([NOTE_LABEL]), "utf-8")
    capsys.readouterr()
    assert _main(big, out, FakeApi(), "--hand", env=env) == 0
    printed = capsys.readouterr().out
    assert "piece 2/3: hand piece check pass" in printed and "merged into answer.md" in printed
    merged = json.loads(kit.extract_json((folder / "answer.md").read_text(encoding="utf-8")))
    assert [(x["id"], x["file"]) for x in merged["labels"]] == [
        ("L0001", "app.py"),
        ("L0002", "docs/notes.py"),
        ("L0003", "pkg/values.py"),
    ]
    meta = json.loads((folder / "labeller.json").read_text(encoding="utf-8"))
    assert meta["chunked"]["hand_pieces"] == [2] and meta["request_count"] == 2
    assert meta["scope"] == "ADR-0054"
    assert (folder / "check.txt").read_text(encoding="utf-8") == "pass\n"


def test_a_hand_piece_is_never_sent_and_its_follow_up_is_by_hand(
    big: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = _hand_setup(big, out, monkeypatch)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    _count_big(big, out, env, 10, 10)
    (folder / "pieces" / "p02").mkdir(parents=True)
    (folder / "pieces" / "p02" / "answer.md").write_text(_piece_answer([]), "utf-8")
    api = FakeApi(_ok(_piece_answer([_label()])), _ok(_piece_answer([VALUE_LABEL])))
    assert _main(big, out, api, "--send", env=env) == 0
    assert all("piece 2 of 3" not in c[2]["contents"][0]["parts"][0]["text"] for c in api.calls)
    argv = ["--folder", "01", "--piece", "2", "--follow-up", "check", "--send"]
    assert _main(big, out, FakeApi(), *argv, env=env) == 1
    assert "a hand piece's follow-up is sent by hand (ADR-0055)" in capsys.readouterr().err


def test_a_single_file_piece_counted_over_the_maximum_becomes_a_hand_file(
    big: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    monkeypatch.setattr(bot, "PIECE_BUDGET", bot.PIECE_BUDGET - 200)  # notes.py goes alone
    before = bot.load_budget(folder)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    over = bot.piece_max() + 1
    api = _count_big(big, out, env, 10, over, 10)
    printed = capsys.readouterr().out
    assert f"piece 2/3: docs/notes.py alone counts over {bot.piece_max()} tokens" in printed
    assert "re-split" not in printed and bot.load_budget(folder) == before
    assert len(api.calls) == 4
    hand = json.loads((folder / "tokens.json").read_text("utf-8"))["hand_files"]
    assert hand["docs/notes.py"]["total_tokens"] == over
    assert _main(big, out, FakeApi(), env=env) == 0
    printed = capsys.readouterr().out
    assert f"HAND FILE docs/notes.py, {over} tokens (exact)" in printed
    assert "would send 2 requests (2 of them pieces)" in printed


# ------------------------------------------------------------------ ADR-0054: out of scope
def test_the_out_of_scope_rule_reads_only_the_path() -> None:
    from bench import label_scope

    out = ["README.md", "docs/GUIDE.RST", "notes.txt", "web/app.min.js", "a.js.map", "x/go.sum"]
    out += ["ui/package-lock.json", "Cargo.lock", "data.csv", "logo.svg", "site.min.css"]
    kept = ["mcp.json", ".github/workflows/ci.yml", "config.yaml", "pyproject.toml", "run.sh"]
    kept += ["app.py", "main.js", "package.json", "lock.py", "LICENSE"]
    assert [r for r in out if not label_scope.out_of_scope(r)] == []
    assert [r for r in kept if label_scope.out_of_scope(r)] == []
    assert TEMPLATE.read_text(encoding="utf-8").count(label_scope.passage()) == 1
    doc = json.loads(label_scope.SCOPE_FILE.read_text(encoding="utf-8"))
    assert doc["adr"] == "ADR-0054" and "ADR-0002 D7" in doc["source"]


def test_a_scoped_request_leaves_out_docs_and_says_why(tmp_path: Path) -> None:
    from bench import label_scope

    root = tmp_path / "tree"
    for rel, text in {
        "app.py": "x = 1\n",
        "README.md": "# hi\n",
        "web/pnpm-lock.yaml": "a: 1\n",
        ".mcp.json": "{}\n",
        "run.sh": "echo\n",
    }.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    tree = bot.read_tree(root, scoped=True)
    assert [r for r, _ in tree.files] == [".mcp.json", "app.py", "run.sh"]
    assert dict(tree.left_out) == {
        "README.md": label_scope.REASON,
        "web/pnpm-lock.yaml": label_scope.REASON,
    }
    assert [r for r, _ in bot.read_tree(root).files][1] == "README.md"  # unscoped: all of them
    old_prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    old_prompt = old_prompt.replace(label_scope.passage(), "")  # a prompt.md made before
    text = bot.request_text(old_prompt, tree, scoped=True)
    assert text.count(label_scope.passage()) == 1
    assert text.index(bot.STEP_2_END) < text.index(label_scope.passage())
    assert "- README.md: cannot hold a positive (ADR-0002, ADR-0054)\n" in text
    assert label_scope.passage() not in bot.deliver(old_prompt)
    new_prompt = kit.fill_prompt(TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    assert bot.deliver(new_prompt, True).count(label_scope.passage()) == 1


@pytest.fixture
def docs_bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A bench/ whose fresh manifest pins `acme/bot` with app.py and a README.md."""
    members = {"bot-cccc/app.py": APP, "bot-cccc/README.md": b"# Bot\n\nuse the Agent\n"}
    blob = gz_tarball(members)
    bench_dir = tmp_path / "bench"
    (bench_dir / "fresh").mkdir(parents=True)
    (bench_dir / "fresh" / "manifest.yaml").write_text(
        f'repos:\n  - repo: "acme/bot"\n    stratum: "python"\n    commit: "{COMMIT}"\n'
        f'    tarball_url: "https://codeload.github.com/acme/bot/tar.gz/{COMMIT}"\n'
        f'    tarball_sha256: "{hashlib.sha256(blob).hexdigest()}"\n'
        f"    tarball_bytes: {len(blob)}\n"
        f'    tree_sha256: "{tree_sha256(members)}"\n',
        encoding="utf-8",
    )
    cache = tmp_path / "cache"
    monkeypatch.setenv("ORTHRUS_CACHE", str(cache))
    entry = load_manifest("fresh", bench_dir)[0]
    fetch(entry, cache, _limits(), lambda _u, dest, _m: dest.write_bytes(blob))
    return bench_dir


README_LABEL = {
    "id": "L0002",
    "file": "README.md",
    "line_start": 3,
    "line_end": 3,
    "anchor_line": 3,
    "anchor": "use the Agent",
    "polarity": "negative",
    "kind": "framework_agent",
    "rule": "D2",
    "note": "documentation that mentions an agent",
}


def test_a_folder_answered_whole_before_adr_0054_keeps_its_docs(
    docs_bench: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(docs_bench, out)
    entry = load_manifest("fresh", docs_bench)[0]
    cache = docs_bench.parent / "cache"
    fp = bot.plan_units(folder, entry, cache)
    assert fp.scoped and "=== FILE: README.md ===" not in fp.whole
    (folder / "answer.md").write_text(_answer([_label()]), encoding="utf-8")
    (folder / "labeller.json").write_text('{"requests": []}\n', encoding="utf-8")  # no scope
    before = bot.plan_units(folder, entry, cache)
    assert not before.scoped and "=== FILE: README.md ===" in before.whole
    staging, manifest = tmp_path / "staging", docs_bench / "fresh" / "manifest.yaml"
    answer = _answer([_label(), README_LABEL])
    assert kit.check_answer(entry, answer, staging, manifest).status == "pass"
    scoped = kit.check_answer(entry, answer, staging, manifest, scoped=True)
    assert scoped.status == "fail"
    assert scoped.problems == (
        "L0002: README.md is out of scope (ADR-0054): files of this type are never labelled, "
        "not even as negatives; remove this label",
    )


def test_a_scoped_folder_records_its_scope_and_the_check_refuses_a_docs_label(
    docs_bench: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(docs_bench, out)
    _counted(docs_bench, out, 100)
    env = {"ORTHRUS_CACHE": str(docs_bench.parent / "cache"), bot.KEY_ENV: KEY}
    api = FakeApi(_ok(_answer([_label(), README_LABEL])))
    assert _main(docs_bench, out, api, "--send", env=env) == 0
    sent = api.calls[0][2]["contents"][0]["parts"][0]["text"]
    assert "- README.md: cannot hold a positive (ADR-0002, ADR-0054)" in sent
    meta = json.loads((folder / "labeller.json").read_text(encoding="utf-8"))
    assert meta["scope"] == "ADR-0054"
    assert "L0002: README.md is out of scope (ADR-0054)" in (folder / "check.txt").read_text(
        "utf-8"
    )
    again = bot.plan_units(
        folder, load_manifest("fresh", docs_bench)[0], docs_bench.parent / "cache"
    )
    assert again.scoped and again.units[0].first == sent  # a follow-up repeats the same request


def test_a_changed_piece_plan_is_refused(
    big: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    _count_big(big, out, env)
    api = FakeApi(_ok(_piece_answer([_label()])), _ok(_piece_answer([VALUE_LABEL])))
    assert _main(big, out, api, "--send", env=env) == 0
    monkeypatch.setattr(bot, "PIECE_BUDGET", bot.PIECE_BUDGET + 10_000)
    assert _main(big, out, FakeApi(), env=env) == 1
    assert (folder / "pieces" / "plan.json").is_file()


def test_count_tokens_counts_the_pieces_of_a_folder_over_the_limit(
    big: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    api = FakeApi(_count_ok(bot.INPUT_LIMIT + 1), _count_ok(111), _count_ok(222))
    assert _main(big, out, api, "--count-tokens", env=env) == 0
    assert len(api.calls) == 3 and not (folder / "pieces").exists()
    counts = json.loads((folder / "tokens.json").read_text("utf-8"))["counts"]
    assert sorted(c["total_tokens"] for c in counts.values()) == [111, 222, bot.INPUT_LIMIT + 1]
    assert sorted(c["label"] for c in counts.values()) == [
        "01-acme__bot piece 1/2",
        "01-acme__bot piece 2/2",
        "01-acme__bot whole folder",
    ]


def test_an_exact_count_under_the_limit_keeps_the_folder_whole(big: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    api = FakeApi(_count_ok(bot.piece_max() - 1))
    assert _main(big, out, api, "--count-tokens", env=env) == 0
    assert len(api.calls) == 1  # the estimate was over, the exact count is not: no pieces
    sender = FakeApi(_ok(_answer([_label()])))
    assert _main(big, out, sender, "--send", env=env) == 0
    assert len(sender.calls) == 1 and not (folder / "pieces").exists()


def test_a_folder_far_over_the_limit_skips_the_whole_count(
    big: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    whole = bot.estimate_tokens(
        bot.plan_units(folder, load_manifest("fresh", big)[0], big.parent / "cache").whole
    )
    monkeypatch.setattr(bot, "INPUT_LIMIT", whole // 2 - 1)  # the estimate is over 2x the limit
    api = FakeApi(_count_ok(10), _count_ok(10), _count_ok(10), _count_ok(10))
    assert _main(big, out, api, "--count-tokens", env=env) == 0
    assert "whole-body count skipped (estimate over 2x the request limit" in capsys.readouterr().out
    labels = sorted(
        c["label"]
        for c in json.loads((folder / "tokens.json").read_text("utf-8"))["counts"].values()
    )
    assert "01-acme__bot whole folder" not in labels and labels[0].startswith(
        "01-acme__bot piece 1/"
    )
    assert len(api.calls) == len(labels)  # only pieces were posted


def test_a_piece_over_its_exact_limit_is_re_split_and_recounted(
    big: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    monkeypatch.setattr(bot, "PIECE_BUDGET", bot.INPUT_LIMIT + 5000)  # by estimate: one piece
    before = bot.load_budget(folder)
    api = FakeApi(
        _count_ok(bot.INPUT_LIMIT + 1),  # whole: over, so chunked
        _count_ok(bot.piece_max() + 5),  # piece 1/1: over, so the folder is re-split
        _count_ok(10),  # piece 1/2
        _count_ok(10),  # piece 2/2
    )
    assert _main(big, out, api, "--count-tokens", env=env) == 0
    printed = capsys.readouterr().out
    assert "a piece is over; re-split with budget" in printed
    assert "every piece counts under" in printed
    after = bot.load_budget(folder)
    assert after < before
    fp = bot.plan_units(folder, load_manifest("fresh", big)[0], big.parent / "cache")
    assert len(fp.pieces) == 2 and fp.budget == after and len(api.calls) == 4
    assert _main(big, out, FakeApi(), env=env) == 0
    assert "would send 2 requests (2 of them pieces) and skip 0 refused" in capsys.readouterr().out


def test_a_piece_counted_over_the_limit_is_never_sent(
    big: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(big, out)
    env = {"ORTHRUS_CACHE": str(big.parent / "cache"), bot.KEY_ENV: KEY}
    fp = bot.plan_units(folder, load_manifest("fresh", big)[0], big.parent / "cache")
    for unit in fp.units:  # counts recorded over the maximum, as a re-split could not fix
        sha = bot.body_sha256(bot.contents(unit.first, [], []))
        bot._save_count(folder, sha, {"label": unit.label, "total_tokens": bot.piece_max() + 1})
    api = FakeApi()
    assert _main(big, out, api, "--send", env=env) == 0
    assert capsys.readouterr().out.count("skipped, counts over the request limit") == 2
    assert api.calls == []


# ---------------------------------------------------------------- ADR-0053: the per-minute cap
REAL_429 = (
    "You exceeded your current quota, please check your plan and billing details. \n"
    "* Quota exceeded for metric: generativelanguage.googleapis.com/"
    "generate_content_free_tier_input_token_count, limit: 250000, model: gemini-3.8-flash, "
    "description: Generate content input tokens per minute limit exceeded on Free Tier. "
    "See https://aistudio.google.com/docs/rate-limits.\nPlease retry in 59.704961916s."
)


def test_the_committed_per_minute_limit_cites_its_429() -> None:
    doc = json.loads(bot.LIMITS_FILE.read_text("utf-8"))
    tpm = doc["input_tokens_per_minute"]
    assert "HTTP 429 quota details" in tpm["source"] and f"limit: {tpm['value']}," in tpm["source"]
    for name in ("requests_per_day", "input_tokens_per_day"):
        assert doc[name]["source"]  # unknown values say where they will come from


def test_the_request_limit_is_the_per_minute_limit_less_the_follow_up_room(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bot.piece_max() == min(bot.INPUT_LIMIT, bot.TOKENS_PER_MINUTE) - bot.FOLLOW_UP_ROOM
    assert bot.default_budget() * 204 // 100 <= bot.piece_max()  # a 2.04x undercount still fits
    out = tmp_path / "out"
    _kit_folder(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    monkeypatch.setattr(bot, "TOKENS_PER_MINUTE", bot.FOLLOW_UP_ROOM + 50)
    _counted(bench, out, 60)  # under the input limit, over the per-minute limit less the room
    assert _main(bench, out, FakeApi(), env=env) == 0
    printed = capsys.readouterr().out
    assert "first request, 2 files sent, 0 left out, 60 tokens (exact)" not in printed
    assert "--send would send 0 requests" in printed  # not whole: chunked, or by hand


def test_a_429s_quota_details_are_recorded_and_override_the_committed_limit(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    v = bot.quota_violations({}, REAL_429)
    assert v == [
        {
            "metric": (
                "generativelanguage.googleapis.com/generate_content_free_tier_input_token_count"
            ),
            "quota_id": "",
            "value": 250000,
            "description": "Generate content input tokens per minute limit exceeded on Free Tier",
        }
    ]
    assert bot.is_per_minute_input(v[0])
    out = tmp_path / "out"
    _kit_folder(bench, out)
    _counted(bench, out)
    monkeypatch.setattr(bot, "TOKENS_PER_MINUTE", bot.TOKENS_PER_MINUTE)  # restored afterwards
    details = {
        "error": {
            "message": "quota",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [
                        {
                            "quotaMetric": "generativelanguage.googleapis.com/x_input_token_count",
                            "quotaId": "GenerateContentInputTokensPerModelPerMinute-FreeTier",
                            "quotaValue": "200000",
                        }
                    ],
                }
            ],
        }
    }
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, FakeApi((429, details)), "--send", env=env) == 1
    quotas = json.loads((out / "rate_limits.json").read_text("utf-8"))["quotas"]
    rec = quotas["GenerateContentInputTokensPerModelPerMinute-FreeTier"]
    assert (rec["value"], rec["seen_utc"]) == (200000, "2027-01-01T12:00:00Z")
    assert rec["source"] == "HTTP 429 quota details"
    assert _main(bench, out, FakeApi(), env=env) == 0
    assert bot.TOKENS_PER_MINUTE == 200000


def _sent_at(pacer: Any, tokens: int, stamp: str) -> None:
    entry = pacer.sent(tokens)
    pacer.replied(entry, stamp)
    pacer.save()


def test_pacing_waits_until_the_last_60_seconds_have_room(tmp_path: Path) -> None:
    slept: list[float] = []
    pacer = bot.Pacer(tmp_path / "sent.json", 100, slept.append)
    assert pacer.wait_for(60) == 0.0
    _sent_at(pacer, 60, "2027-01-02T14:00:00Z")
    assert pacer.wait_for(40) == 0.0  # 60 + 40 fits
    # 60 + 50 does not: wait until the first request is surely 60 s old (its Date + 1 s).
    assert pacer.wait_for(50) == 61.0 and slept == [61.0]
    assert pacer.wait_for(50) == 0.0
    with pytest.raises(bot.BotError, match="over the per-minute limit of 100"):
        pacer.wait_for(101)


def test_the_window_carries_over_to_the_next_run_and_a_lost_reply_counts(tmp_path: Path) -> None:
    path = tmp_path / "sent.json"
    first = bot.Pacer(path, 100, lambda s: None)
    _sent_at(first, 60, "2027-01-02T14:00:00Z")
    first.sent(30)  # sent, and the reply never came (Ctrl-C)
    slept: list[float] = []
    later = bot.Pacer(path, 100, slept.append)  # no clock: no time is assumed to have passed
    assert later.wait_for(20) == 61.0 and slept == [61.0]  # 60 + 30 + 20 is over 100
    assert later.used(later.elapsed_floor()) == 0


def test_a_follow_up_is_paced_with_the_follow_up_room(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    _counted(bench, out, 100)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    monkeypatch.setattr(bot, "FOLLOW_UP_ROOM", 5000)
    monkeypatch.setattr(bot, "TOKENS_PER_MINUTE", 5150)
    slept: list[float] = []
    wrong = _answer([_label(anchor="bot = Nothing")])
    assert _main(bench, out, FakeApi(_ok(wrong)), "--send", env=env, sleep=slept.append) == 0
    assert slept == [] and (folder / "check.txt").read_text("utf-8") != "pass\n"
    api = FakeApi(_ok(_answer([_label()])))
    args = ("--folder", "01", "--follow-up", "check", "--send")
    assert _main(bench, out, api, *args, env=env, sleep=slept.append) == 0
    assert slept == [61.0]  # 100 + (100 + 5000) is over 5150


def test_each_request_says_it_is_waiting_for_the_reply(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    _kit_folder(bench, out)
    _counted(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, FakeApi(_ok(_answer([_label()]))), "--send", env=env) == 0
    assert "01-acme__bot: waiting for the reply, up to 10 min\n" in capsys.readouterr().out


class _Interrupt:
    def __call__(self, url: str, headers: Mapping[str, str], body: bytes) -> tuple[int, bytes, str]:
        raise KeyboardInterrupt


def test_ctrl_c_while_waiting_saves_nothing_and_prints_no_traceback(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    _counted(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, _Interrupt(), "--send", env=env) == 130
    err = capsys.readouterr().err
    assert "label_bot: interrupted (Ctrl-C). Saved this run: nothing was saved." in err
    assert "Traceback" not in err
    assert not (folder / "answer.md").exists() and not (folder / "labeller.json").exists()
    assert json.loads((out / "sent.json").read_text("utf-8"))["sent"] == [
        {"tokens": 100, "at": None}
    ]
    assert not list(tmp_path.rglob("*.part"))


def test_ctrl_c_after_a_reply_says_what_was_saved(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    _counted(bench, out)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}

    def check(_: Path) -> int:
        raise KeyboardInterrupt

    api = FakeApi(_ok(_answer([_label()])))
    assert _main(bench, out, api, "--send", env=env, check=check) == 130
    err = capsys.readouterr().err
    assert "Saved this run: 01-acme__bot: answer.md and labeller.json." in err
    assert (folder / "answer.md").is_file() and (folder / "labeller.json").is_file()


def test_ctrl_c_during_a_save_step_waits_for_the_step_to_end() -> None:
    done: list[int] = []
    with pytest.raises(KeyboardInterrupt), bot._deferred_interrupt():
        signal.raise_signal(signal.SIGINT)
        done.append(1)
    assert done == [1]


def test_a_file_is_written_whole_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "answer.md"
    path.write_text("old\n", encoding="utf-8")

    def interrupted(self: Path, target: Path) -> Path:
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        bot._write(path, "new and long\n")
    assert path.read_text(encoding="utf-8") == "old\n"


def test_a_folder_answered_whole_stays_whole_and_its_oversize_follow_up_is_refused(
    bench: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
    _counted(bench, out, 100)
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    wrong = _answer([_label(anchor="bot = Nothing")])
    assert _main(bench, out, FakeApi(_ok(wrong)), "--send", env=env) == 0
    monkeypatch.setattr(bot, "FOLLOW_UP_ROOM", 10)
    monkeypatch.setattr(bot, "TOKENS_PER_MINUTE", 100)  # the maximum is 90: 100 no longer fits
    capsys.readouterr()
    assert _main(bench, out, FakeApi(), env=env) == 0
    printed = capsys.readouterr().out
    assert "chunked into" not in printed and not (folder / "pieces").exists()
    api = FakeApi()
    args = ("--folder", "01", "--follow-up", "check", "--send")
    assert _main(bench, out, api, *args, env=env) == 0
    assert api.calls == []
    assert "skipped, over the per-minute token limit: label this folder by hand" in (
        capsys.readouterr().out
    )
