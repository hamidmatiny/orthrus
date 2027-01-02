"""bench/label_bot.py (ADR-0041 O3(a), O4(a)): the request, its pacing and the key's safety."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from bench import label_bot as bot
from bench.corpora import load_manifest
from bench.labels import read_lines
from tests.bench.test_fresh_kit import APP, COMMIT, _answer, _label, bench, kit  # noqa: F401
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
        check=_check_fn(bench),
    )


# ------------------------------------------------------------------ the request
def test_the_committed_template_takes_all_three_delivery_replacements() -> None:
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
    assert "dry run: nothing sent; --send would send 1 requests and skip 0 folders" in printed
    assert not (folder / "answer.md").exists() and not (folder / "labeller.json").exists()
    size = int(re.search(r"tokens \(characters / 4\), ([0-9]+) bytes", printed).group(1))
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
    assert "--send would send 0 requests and skip 1 folders over" in capsys.readouterr().out
    assert _main(bench, out, api, "--send", env=env) == 0
    assert api.calls == []
    assert "REFUSED, over the input limit" in capsys.readouterr().out


# ------------------------------------------------------------------ the conversation
def test_a_follow_up_resends_the_conversation_and_the_checker_reads_the_last_turn(
    bench: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    folder = _kit_folder(bench, out)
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
    env = {"ORTHRUS_CACHE": str(bench.parent / "cache"), bot.KEY_ENV: KEY}
    assert _main(bench, out, FakeApi(_ok(_answer([_label()]))), "--send", env=env) == 0
    api = FakeApi()
    assert _main(bench, out, api, "--send", env=env) == 0
    assert api.calls == []


def test_a_passing_folder_gets_no_check_follow_up(bench: Path, tmp_path: Path) -> None:  # noqa: F811
    out = tmp_path / "out"
    _kit_folder(bench, out)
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
