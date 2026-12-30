"""ADR-0037 O5: the fresh-set labelling kit and its mechanical checks (offline)."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

from bench.corpora import fetch, load_manifest
from orthrus.policy.loader import load_policy
from orthrus.safety.limits import Limits
from tests.bench.tarballs import gz_tarball, tree_sha256
from tests.conftest import REPO


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


kit = _load("fresh_kit")

COMMIT = "c" * 40
APP = b"from agents import Agent\nbot = Agent(name='b', tools=[t])\n"
TEMPLATE = (
    "<!-- note for the filler -->\n\nRepository: `<OWNER/REPO>`\n"
    'Commit: `<FULL 40-CHARACTER COMMIT SHA>`\n```json\n{"corpus": "fresh"}\n```\n'
)


@functools.cache
def _limits() -> Limits:
    return load_policy(REPO / "policy").limits()


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A bench/ whose fresh manifest pins `acme/bot`, fetched into a private cache."""
    members = {"bot-cccc/app.py": APP, "bot-cccc/pkg/util.py": b"x = 1\n"}
    blob = gz_tarball(members)
    bench = tmp_path / "bench"
    (bench / "fresh").mkdir(parents=True)
    (bench / "fresh" / "manifest.yaml").write_text(
        f'repos:\n  - repo: "acme/bot"\n    stratum: "python"\n    commit: "{COMMIT}"\n'
        f'    tarball_url: "https://codeload.github.com/acme/bot/tar.gz/{COMMIT}"\n'
        f'    tarball_sha256: "{hashlib.sha256(blob).hexdigest()}"\n'
        f"    tarball_bytes: {len(blob)}\n"
        f'    tree_sha256: "{tree_sha256(members)}"\n',
        encoding="utf-8",
    )
    cache = tmp_path / "cache"
    monkeypatch.setenv("ORTHRUS_CACHE", str(cache))
    entry = load_manifest("fresh", bench)[0]
    fetch(entry, cache, _limits(), lambda _u, dest, _m: dest.write_bytes(blob))
    return bench


def _label(**over: object) -> dict[str, object]:
    item: dict[str, object] = {
        "id": "L0001",
        "file": "app.py",
        "line_start": 2,
        "line_end": 2,
        "anchor_line": 2,
        "anchor": "Agent(name='b'",
        "polarity": "positive",
        "kind": "framework_agent",
        "rule": "D1.K1",
        "attributes": {"framework": "openai-agents", "tools": ["t"]},
    }
    item.update(over)
    return item


def _answer(labels: list[dict[str, object]], repo: str = "acme/bot") -> str:
    body = json.dumps({"corpus": "fresh", "repo": repo, "labels": labels}, indent=1)
    return (
        f"1. Search log\n\n```python\nprint(1)\n```\n\n5. The JSON block\n\n```json\n{body}\n```\n"
    )


def _entry(bench: Path) -> object:
    return load_manifest("fresh", bench)[0]


# ------------------------------------------------------------------ kit
def test_folder_names_count_from_01_in_walk_order() -> None:
    assert kit.folder_name(3, "acme/bot") == "03-acme__bot"


def test_prompt_is_filled_and_the_filler_note_removed() -> None:
    text = kit.fill_prompt(TEMPLATE, "acme/bot", COMMIT)
    assert (
        text == f'Repository: `acme/bot`\nCommit: `{COMMIT}`\n```json\n{{"corpus": "fresh"}}\n```\n'
    )


def test_prompt_without_a_placeholder_is_refused() -> None:
    with pytest.raises(kit.KitError, match="placeholder"):
        kit.fill_prompt(TEMPLATE.replace("<OWNER/REPO>", "x"), "acme/bot", COMMIT)


def test_prompt_with_another_corpus_value_is_refused() -> None:
    with pytest.raises(kit.KitError, match="corpus"):
        kit.fill_prompt(TEMPLATE.replace('"fresh"', '"dev"'), "acme/bot", COMMIT)


def test_the_committed_template_fills_cleanly() -> None:
    text = kit.fill_prompt(kit.TEMPLATE.read_text(encoding="utf-8"), "acme/bot", COMMIT)
    assert "<OWNER/REPO>" not in text and "<FULL 40-CHARACTER COMMIT SHA>" not in text
    assert f"- Commit: `{COMMIT}`" in text and "- Repository: `acme/bot`" in text
    assert not text.startswith("<!--")


def test_zip_has_no_top_folder_and_is_deterministic(tmp_path: Path) -> None:
    root = tmp_path / "t"
    (root / "pkg").mkdir(parents=True)
    (root / "b.py").write_bytes(b"b")
    (root / "pkg" / "a.py").write_bytes(b"a")
    assert kit.zip_tree(root, tmp_path / "1.zip") == 2
    kit.zip_tree(root, tmp_path / "2.zip")
    assert (tmp_path / "1.zip").read_bytes() == (tmp_path / "2.zip").read_bytes()
    with zipfile.ZipFile(tmp_path / "1.zip") as zf:
        assert zf.namelist() == ["b.py", "pkg/a.py"]
        assert zf.read("pkg/a.py") == b"a"


def test_zip_refuses_a_symlink(tmp_path: Path) -> None:
    root = tmp_path / "t"
    root.mkdir()
    (root / "link").symlink_to(tmp_path)
    with pytest.raises(kit.KitError, match="symlink"):
        kit.zip_tree(root, tmp_path / "x.zip")


def test_kit_folder_holds_the_pinned_tree_and_the_prompt(bench: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    made = kit.make_kit(load_manifest("fresh", bench), out, tmp_path / "cache", TEMPLATE)
    assert made == ["01-acme__bot"]
    folder = out / "01-acme__bot"
    assert sorted(p.name for p in folder.iterdir()) == ["prompt.md", "repo.zip"]
    with zipfile.ZipFile(folder / "repo.zip") as zf:
        assert zf.namelist() == ["app.py", "pkg/util.py"]
        assert zf.read("app.py") == APP
    assert f"Commit: `{COMMIT}`" in (folder / "prompt.md").read_text(encoding="utf-8")


def test_kit_leaves_an_existing_folder_alone(bench: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    (out / "01-acme__bot").mkdir(parents=True)
    (out / "01-acme__bot" / "answer.md").write_text("mine", encoding="utf-8")
    assert kit.make_kit(load_manifest("fresh", bench), out, tmp_path / "cache", TEMPLATE) == []
    assert (out / "01-acme__bot" / "answer.md").read_text(encoding="utf-8") == "mine"


def test_kit_refuses_an_unfetched_tree(bench: Path, tmp_path: Path) -> None:
    with pytest.raises(kit.KitError, match="not fetched"):
        kit.make_kit(load_manifest("fresh", bench), tmp_path / "o", tmp_path / "empty", TEMPLATE)


# ------------------------------------------------------------------ check
def test_the_single_json_block_is_extracted_verbatim() -> None:
    assert kit.extract_json('x\n```json\n{"a": 1}\n```\ny\n') == '{"a": 1}\n'


@pytest.mark.parametrize("text", ["no block", "```json\n{}\n```\n```json\n{}\n```\n"])
def test_an_answer_needs_exactly_one_json_block(text: str) -> None:
    with pytest.raises(kit.KitError, match="exactly one"):
        kit.extract_json(text)


def _check(bench: Path, tmp_path: Path, answer: str) -> object:
    return kit.check_answer(
        _entry(bench), answer, tmp_path / "staging", bench / "fresh" / "manifest.yaml"
    )


def test_a_valid_answer_passes_with_its_counts(bench: Path, tmp_path: Path) -> None:
    neg = _label(
        id="L0002",
        polarity="negative",
        rule="D2",
        anchor="from agents",
        anchor_line=1,
        line_start=1,
        line_end=1,
        note="an import, not an agent",
    )
    del neg["attributes"]
    r = _check(bench, tmp_path, _answer([_label(), neg]))
    assert (r.status, r.problems, r.positives, r.negatives, r.uncertain) == ("pass", (), 1, 1, 0)


def test_an_anchor_not_at_its_line_fails(bench: Path, tmp_path: Path) -> None:
    r = _check(bench, tmp_path, _answer([_label(anchor="not there")]))
    assert r.status == "fail"
    assert r.problems == ("L0001: anchor 'not there' not found in app.py:2 ± 3",)


def test_unsorted_tools_fail(bench: Path, tmp_path: Path) -> None:
    attrs = {"framework": "openai-agents", "tools": ["z", "a"]}
    r = _check(bench, tmp_path, _answer([_label(attributes=attrs)]))
    assert r.status == "fail"
    assert any("attributes.tools must be sorted" in p for p in r.problems)


def test_a_schema_violation_fails(bench: Path, tmp_path: Path) -> None:
    r = _check(bench, tmp_path, _answer([_label(polarity="maybe")]))
    assert r.status == "fail"
    assert r.problems[0].startswith("schema violation at labels/0/polarity")


def test_another_repository_name_fails(bench: Path, tmp_path: Path) -> None:
    r = _check(bench, tmp_path, _answer([_label()], repo="acme/other"))
    assert r.problems == ('"repo" must be "acme/bot", not "acme/other"',)


def test_another_corpus_value_fails(bench: Path, tmp_path: Path) -> None:
    answer = _answer([_label()]).replace('"corpus": "fresh"', '"corpus": "dev2"')
    r = _check(bench, tmp_path, answer)
    assert r.problems == ('"corpus" must be "fresh", not "dev2"',)


def test_json_that_does_not_parse_fails(bench: Path, tmp_path: Path) -> None:
    r = _check(bench, tmp_path, '```json\n{"corpus": \n```\n')
    assert r.status == "fail" and r.problems[0].startswith("the JSON block does not parse")


def _result(status: str, positives: int = 0) -> object:
    return kit.Result("01-a__b", "a/b", status, (), positives, 0, 0)


def test_stop_count_stops_at_the_first_repository_not_passed() -> None:
    results = [_result("pass", 3), _result("pass", 0), _result("fail"), _result("pass", 9)]
    assert kit.stop_count(results) == (2, 3, 1)


def test_status_says_whether_the_stop_rule_is_met() -> None:
    assert "Not met." in kit.render_status([_result("pass", 59)], 60, 1)
    assert "Met." in kit.render_status([_result("pass", 60)], 60, 1)
    assert "Not met." in kit.render_status([_result("pass", 60)], 60, 2)


def test_status_rows_show_counts_only_for_passing_repositories() -> None:
    text = kit.render_status(
        [
            _result("pass", 2),
            kit.Result("02-c__d", "c/d", "fail", ("x", "y")),
            kit.Result("03-e__f", "e/f", "pending"),
        ],
        60,
        20,
    )
    assert "| 01 | a/b | 2 | 0 | 0 | pass |" in text
    assert "| 02 | c/d | | | | fail (2 errors) |" in text
    assert "| 03 | e/f | | | | pending (no answer.md) |" in text


def test_run_check_records_each_folder(bench: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    folder = out / "01-acme__bot"
    folder.mkdir(parents=True)
    answer = _answer([_label()])
    (folder / "answer.md").write_text(answer, encoding="utf-8")
    manifest = bench / "fresh" / "manifest.yaml"
    [r] = kit.run_check(load_manifest("fresh", bench), out, tmp_path / "s", manifest)
    assert (r.folder, r.status) == ("01-acme__bot", "pass")
    assert (folder / "labels.json").read_text(encoding="utf-8") == kit.extract_json(answer)
    assert (folder / "check.txt").read_text(encoding="utf-8") == "pass\n"
    (folder / "answer.md").write_text(_answer([_label(anchor="nope")]), encoding="utf-8")
    [r] = kit.run_check(load_manifest("fresh", bench), out, tmp_path / "s", manifest)
    assert r.status == "fail" and not (folder / "labels.json").exists()
    assert (folder / "check.txt").read_text(encoding="utf-8") == kit.fix_message(r)


def test_a_folder_without_an_answer_is_pending(bench: Path, tmp_path: Path) -> None:
    (tmp_path / "out" / "01-acme__bot").mkdir(parents=True)
    manifest = bench / "fresh" / "manifest.yaml"
    [r] = kit.run_check(load_manifest("fresh", bench), tmp_path / "out", tmp_path / "s", manifest)
    assert r.status == "pending"


def test_the_fix_message_lists_each_error() -> None:
    msg = kit.fix_message(kit.Result("01-a__b", "a/b", "fail", ("one", "two")))
    assert msg.startswith("Your labels for a/b failed the mechanical check.")
    assert msg.endswith("\n- one\n- two\n")


# ------------------------------------------------------------------ architect decisions (O7)
RELABEL_DOC = """# Relabel

## Changes

| Folder | Label | Action | New `note` | Reason |
|---|---|---|---|---|
| 01 | L0001 | to negative (D2) | structured-output retry: one `submit` tool | rule |
| 02 | L0003 | to uncertain (D3) | cannot tell | why |

## Attribute additions (labels that stay positive)

| Folder | Label | Add |
|---|---|---|
| 01 | L0002 | `"enabled": true` |

## Confirmed as labelled (stay positive)

| Folder | Label | Action | New `note` | Reason |
|---|---|---|---|---|
| 09 | L0009 | to negative (D2) | ignored: not a decision table | x |
"""


def test_the_relabel_tables_are_parsed() -> None:
    assert kit.parse_relabel(RELABEL_DOC) == [
        kit.Change("01", "L0001", "negative", "structured-output retry: one `submit` tool"),
        kit.Change("02", "L0003", "uncertain", "cannot tell"),
        kit.Change("01", "L0002", "add", add=(("enabled", True),)),
    ]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("| 01 | L0001 | to positive | n | r |", "unknown action or empty note"),
        ("| 01 | L0001 | to negative (D2) |  | r |", "unknown action or empty note"),
        ("| 1 | L0001 | to negative (D2) | n | r |", "bad folder or label"),
        ("| 01 | L0001 | to negative (D2) | n |", "needs 5 cells"),
    ],
)
def test_a_bad_relabel_row_is_refused(row: str, message: str) -> None:
    doc = "## Changes\n\n| Folder | Label | Action | New `note` | Reason |\n|---|---|---|---|---|\n"
    with pytest.raises(kit.KitError, match=message):
        kit.parse_relabel(doc + row + "\n")


def test_a_bad_attribute_addition_is_refused() -> None:
    doc = "## Attribute additions (labels that stay positive)\n\n| 01 | L0001 | `enabled` |\n"
    with pytest.raises(kit.KitError, match="bad attribute"):
        kit.parse_relabel(doc)


def test_a_label_named_twice_is_refused() -> None:
    doc = RELABEL_DOC.replace("| 01 | L0002 | `", "| 01 | L0001 | `")
    with pytest.raises(kit.KitError, match="01 L0001 is named more than once"):
        kit.parse_relabel(doc)


def _block(labels: list[dict[str, object]]) -> str:
    return kit.extract_json(_answer(labels))


def test_without_decisions_the_block_is_unchanged() -> None:
    text = _block([_label()])
    assert kit.apply_changes(text, []) is text


def test_a_flip_rewrites_only_its_label_and_keeps_every_other_byte() -> None:
    other = _label(id="L0002")
    text = _block([_label(), other]).replace('[\n    "t"\n   ]', '["t"]')
    flip = kit.Change("01", "L0001", "negative", "structured-output retry: x")
    new = kit.apply_changes(text, [flip])
    first, second = json.loads(new)["labels"]
    assert (first["polarity"], first["rule"], first["note"]) == (
        "negative",
        "D2",
        "structured-output retry: x",
    )
    assert "attributes" not in first and first["kind"] == "framework_agent"
    assert second == other
    tail = text[text.index('"id": "L0002"') :]
    assert new.endswith(tail)
    assert new.startswith(text[: text.index('"id": "L0001"')])


def test_to_uncertain_sets_d3() -> None:
    new = kit.apply_changes(_block([_label()]), [kit.Change("01", "L0001", "uncertain", "u")])
    [lab] = json.loads(new)["labels"]
    assert (lab["polarity"], lab["rule"], lab["note"]) == ("uncertain", "D3", "u")
    assert "attributes" not in lab


def test_an_addition_keeps_the_label_positive() -> None:
    add = kit.Change("01", "L0001", "add", add=(("enabled", True),))
    [lab] = json.loads(kit.apply_changes(_block([_label()]), [add]))["labels"]
    assert lab["polarity"] == "positive"
    assert lab["attributes"] == {"framework": "openai-agents", "tools": ["t"], "enabled": True}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (kit.Change("01", "L0009", "negative", "n"), "no such label"),
        (kit.Change("01", "L0002", "negative", "n"), "the label is not positive"),
        (kit.Change("01", "L0001", "add", add=(("tools", ["t"]),)), "tools is already set"),
    ],
)
def test_a_decision_that_does_not_fit_the_answer_is_refused(change: object, message: str) -> None:
    neg = _label(id="L0002", polarity="negative", rule="D2", note="n")
    del neg["attributes"]
    with pytest.raises(kit.KitError, match=message):
        kit.apply_changes(_block([_label(), neg]), [change])


def test_the_check_applies_the_decisions_and_counts_them(bench: Path, tmp_path: Path) -> None:
    flip = kit.Change("01", "L0001", "negative", "structured-output retry: x")
    r = kit.check_answer(
        _entry(bench),
        _answer([_label()]),
        tmp_path / "s",
        bench / "fresh" / "manifest.yaml",
        [flip],
    )
    assert (r.status, r.positives, r.negatives, r.changes) == ("pass", 0, 1, 1)
    assert json.loads(r.text)["labels"][0]["polarity"] == "negative"


def test_decisions_for_a_malformed_answer_are_refused(bench: Path, tmp_path: Path) -> None:
    flip = kit.Change("01", "L0001", "negative", "n")
    answer = '```json\n{"corpus": "fresh", "repo": "acme/bot", "labels": [1]}\n```\n'
    with pytest.raises(kit.KitError, match="malformed answer"):
        kit.check_answer(
            _entry(bench), answer, tmp_path / "s", bench / "fresh" / "manifest.yaml", [flip]
        )


def test_status_marks_a_relabelled_repository() -> None:
    r = kit.Result("01-a__b", "a/b", "pass", (), 1, 2, 0, 3)
    assert "| 01 | a/b | 1 | 2 | 0 | pass (3 architect changes) |" in kit.render_status([r], 60, 20)


def test_run_check_writes_the_labels_file_and_the_report(bench: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    folder = out / "01-acme__bot"
    folder.mkdir(parents=True)
    answer = _answer([_label()])
    (folder / "answer.md").write_text(answer, encoding="utf-8")
    manifest = bench / "fresh" / "manifest.yaml"
    flip = kit.Change("01", "L0001", "negative", "structured-output retry: x")
    entries = load_manifest("fresh", bench)
    [r] = kit.run_check(entries, out, tmp_path / "s", manifest, [flip], bench / "fresh")
    repo_dir = bench / "fresh" / "acme__bot"
    assert json.loads(r.text)["labels"][0]["polarity"] == "negative"
    assert (repo_dir / "labels.yaml").read_text(encoding="utf-8") == r.text
    assert (folder / "labels.json").read_text(encoding="utf-8") == r.text
    assert (repo_dir / "labeller_report.md").read_text(encoding="utf-8") == answer
    assert (folder / "answer.md").read_text(encoding="utf-8") == answer
    (folder / "answer.md").write_text(_answer([_label(anchor="nope")]), encoding="utf-8")
    [r] = kit.run_check(entries, out, tmp_path / "s", manifest, [], bench / "fresh")
    assert r.status == "fail"
    assert not (repo_dir / "labels.yaml").exists()
    assert not (repo_dir / "labeller_report.md").exists()


def test_a_decision_for_a_folder_without_an_answer_is_refused(bench: Path, tmp_path: Path) -> None:
    (tmp_path / "out" / "01-acme__bot").mkdir(parents=True)
    manifest = bench / "fresh" / "manifest.yaml"
    entries = load_manifest("fresh", bench)
    for folder in ("01", "02"):
        flip = kit.Change(folder, "L0001", "negative", "n")
        with pytest.raises(kit.KitError, match=f"folder {folder} has no answer"):
            kit.run_check(entries, tmp_path / "out", tmp_path / "s", manifest, [flip])


def test_the_committed_relabel_file_parses() -> None:
    path = REPO / "bench" / "dev3" / "architect_relabel.md"  # ADR-0039: draw #1 is dev3
    if not path.is_file():
        pytest.skip("no relabel file yet")
    changes = kit.parse_relabel(path.read_text(encoding="utf-8"))
    assert {c.action for c in changes} == {"negative", "uncertain", "add"}


def test_a_rewrite_that_changes_more_than_the_decisions_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = _block([_label(), _label(id="L0002")])
    spans = kit._label_spans(text)
    monkeypatch.setattr(kit, "_label_spans", lambda _t: [spans[0], spans[0]])
    both = [kit.Change("01", i, "negative", "n") for i in ("L0001", "L0002")]
    with pytest.raises(kit.KitError, match="changed more than the decisions"):
        kit.apply_changes(text, both)
