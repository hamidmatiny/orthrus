"""ADR-0012 O8: OSS holdout and clean label files: fetched-tree roots and set-level rules."""

from __future__ import annotations

import functools
import hashlib
import json
import re
from pathlib import Path

import pytest

from bench import labels as labels_mod
from bench.corpora import fetch, load_manifest
from bench.labels import LabelError, check_anchors, load_label_file, set_uncertain_problems
from orthrus.policy.loader import load_policy
from orthrus.safety.limits import Limits
from tests.bench.tarballs import gz_tarball, tree_sha256
from tests.conftest import REPO

COMMIT = "b" * 40
APP = b"from agents import Agent\nbot = Agent(name='b')\n"


@functools.cache
def _limits() -> Limits:
    # Loaded lazily: a policy that fails to load must fail tests, not abort collection.
    return load_policy(REPO / "policy").limits()


def _label(lid: str, polarity: str, line: int = 2) -> dict[str, object]:
    item: dict[str, object] = {
        "id": lid,
        "file": "app.py",
        "line_start": line,
        "line_end": line,
        "anchor_line": line,
        "anchor": "Agent(",
        "polarity": polarity,
        "kind": "framework_agent",
        "rule": "D1.K1" if polarity == "positive" else ("D2" if polarity == "negative" else "D3"),
    }
    if polarity == "positive":
        item["attributes"] = {"framework": "openai-agents"}
    if polarity == "uncertain":
        item["note"] = "unclear"
    return item


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A bench/ with one fetched OSS repo, `acme/bot`, in a private cache."""
    blob = gz_tarball({"bot-bbbb/app.py": APP})
    bench = tmp_path / "bench"
    for set_name in labels_mod.REMOTE_SETS:
        (bench / set_name).mkdir(parents=True)
        (bench / set_name / "manifest.yaml").write_text(
            f'repos:\n  - repo: "acme/bot"\n    stratum: "python"\n    commit: "{COMMIT}"\n'
            f'    tarball_url: "https://codeload.github.com/acme/bot/tar.gz/{COMMIT}"\n'
            f'    tarball_sha256: "{hashlib.sha256(blob).hexdigest()}"\n'
            f"    tarball_bytes: {len(blob)}\n"
            f'    tree_sha256: "{tree_sha256({"t/app.py": APP})}"\n',
            encoding="utf-8",
        )
    cache = tmp_path / "cache"
    monkeypatch.setenv("ORTHRUS_CACHE", str(cache))
    entry = load_manifest("oss_holdout", bench)[0]
    fetch(entry, cache, _limits(), lambda _u, dest, _m: dest.write_bytes(blob))
    return bench


def _write(bench: Path, set_name: str, dirname: str, doc: dict[str, object]) -> Path:
    path = bench / set_name / dirname / "labels.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "set_name", ["oss_holdout", "dev2", "author_dev", "author_holdout", "dev3", "fresh"]
)
def test_remote_labels_read_the_fetched_tree(bench: Path, set_name: str) -> None:
    path = _write(
        bench,
        set_name,
        "acme__bot",
        {"corpus": set_name, "repo": "acme/bot", "labels": [_label("L0001", "positive")]},
    )
    lf = load_label_file(path)
    assert lf.root.name == "bot-bbbb"
    assert check_anchors(lf) == []


def test_unfetched_corpus_fails_with_a_clear_message(
    bench: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORTHRUS_CACHE", str(tmp_path / "empty"))
    path = _write(
        bench,
        "oss_holdout",
        "acme__bot",
        {"corpus": "oss_holdout", "repo": "acme/bot", "labels": [_label("L0001", "positive")]},
    )
    (problem,) = check_anchors(load_label_file(path))
    assert "NOT-FETCHED-run-make-fetch-corpora" in problem


@pytest.mark.parametrize(
    ("set_name", "dirname", "doc", "message"),
    [
        (
            "oss_holdout",
            "acme__bot",
            {"corpus": "oss_holdout", "labels": []},
            "must name their repo",
        ),
        (
            "oss_holdout",
            "other__dir",
            {"corpus": "oss_holdout", "repo": "acme/bot", "labels": []},
            "directory must be acme__bot",
        ),
        (
            "oss_holdout",
            "acme__bot",
            {"corpus": "oss_holdout", "repo": "acme/bot", "clean": True, "labels": []},
            "clean: true is required in clean and only there",
        ),
        (
            "clean",
            "acme__bot",
            {"corpus": "clean", "repo": "acme/bot", "labels": []},
            "clean: true is required in clean and only there",
        ),
        (
            "oss_holdout",
            "acme__gone",
            {"corpus": "oss_holdout", "repo": "acme/gone", "labels": []},
            "not in the manifest",
        ),
    ],
)
def test_remote_set_rules(
    bench: Path, set_name: str, dirname: str, doc: dict[str, object], message: str
) -> None:
    with pytest.raises(LabelError, match=message):
        load_label_file(_write(bench, set_name, dirname, doc))


def test_uncertain_cap_applies_to_the_set_not_each_repo(bench: Path) -> None:
    one = [_label("L0001", "uncertain"), _label("L0002", "positive")]
    path = _write(
        bench,
        "oss_holdout",
        "acme__bot",
        {"corpus": "oss_holdout", "repo": "acme/bot", "labels": one},
    )
    lf = load_label_file(path)  # 1/2 uncertain in one repo is allowed on its own
    assert set_uncertain_problems([lf]) == ["oss_holdout: 1/2 uncertain is over the 10% cap"]
    many = [_label("L0001", "uncertain")] + [_label(f"L{n:04d}", "positive") for n in range(2, 11)]
    lf = load_label_file(
        _write(
            bench,
            "oss_holdout",
            "acme__bot",
            {"corpus": "oss_holdout", "repo": "acme/bot", "labels": many},
        )
    )
    assert set_uncertain_problems([lf]) == []  # exactly 10% is at the cap, not over it


def test_label_files_lists_remote_sets(bench: Path) -> None:
    _write(
        bench,
        "clean",
        "acme__bot",
        {"corpus": "clean", "repo": "acme/bot", "clean": True, "labels": []},
    )
    _write(
        bench,
        "oss_holdout",
        "acme__bot",
        {"corpus": "oss_holdout", "repo": "acme/bot", "labels": []},
    )
    rels = [p.relative_to(bench).as_posix() for p in labels_mod.label_files(bench)]
    assert rels[-2:] == ["oss_holdout/acme__bot/labels.yaml", "clean/acme__bot/labels.yaml"]


def test_every_module_agrees_on_the_remote_sets() -> None:
    from bench import corpora, history

    assert labels_mod.REMOTE_SETS == corpora.REMOTE_SETS == history.REMOTE_SETS
    assert labels_mod.REMOTE_SETS == (
        "oss_holdout",
        "clean",
        "dev2",
        "author_dev",
        "author_holdout",
        "dev3",
        "fresh",
    )


def test_dev2_corpus_name_is_in_the_schema() -> None:
    schema = json.loads((REPO / "bench" / "scorer" / "labels.schema.json").read_text("utf-8"))
    pattern = re.compile(schema["properties"]["corpus"]["pattern"])
    assert pattern.match("dev2")
    assert pattern.match("dev3")
    assert not pattern.match("dev4")


@pytest.mark.parametrize("name", ["author_dev", "author_holdout", "dev3", "fresh"])
def test_author_set_corpus_names_are_in_the_schema(name: str) -> None:
    schema = json.loads((REPO / "bench" / "scorer" / "labels.schema.json").read_text("utf-8"))
    pattern = re.compile(schema["properties"]["corpus"]["pattern"])
    assert pattern.match(name)
    assert not pattern.match("author_blind")
    assert not pattern.match("fresh2")


def test_author_label_file_with_a_comment_header_loads_as_supplied(bench: Path) -> None:
    """ADR-0026 O1(a): a `#` header line then a JSON object, read the same as by json.loads."""
    label = {**_label("L0001", "negative"), "note": "tool_provider"}
    body = {"corpus": "author_holdout", "repo": "acme/bot", "labels": [label]}
    path = bench / "author_holdout" / "acme__bot" / "labels.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("# Labels for acme/bot (independent labeller)\n" + json.dumps(body, indent=1))
    lf = load_label_file(path)
    assert (lf.corpus, [lab.id for lab in lf.labels]) == ("author_holdout", ["L0001"])
    assert lf.root.name == "bot-bbbb" and check_anchors(lf) == []
