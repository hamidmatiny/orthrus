"""The fresh-set labelling kit and its mechanical checks (ADR-0037 O5).

    uv run python scripts/fresh_kit.py kit [--first N] [--out DIR]
    uv run python scripts/fresh_kit.py check [--out DIR]

``kit`` makes ``DIR/<NN>-<owner>__<name>/`` for the first N repositories of
``bench/fresh/manifest.yaml`` (walk order), each with ``repo.zip`` (the verified pinned tree from
the cache, no top-level folder) and ``prompt.md`` (the template with the repository and commit
filled in). The trees must be fetched first (``scripts/fetch_corpus.py --set fresh``).

``check`` reads every ``answer.md`` and extracts its single JSON block. If
``bench/fresh/architect_relabel.md`` exists, it applies that file's decisions (ADR-0037 O7) and
nothing else: only the label objects named there are rewritten, and every other byte of the
block is kept. It checks the result with the labels schema, the loader
(``bench.labels.load_label_file``) and the anchor check against the pinned tree. It writes
``check.txt`` in each checked folder, ``DIR/status.md`` and, for each passing folder,
``labels.json`` and ``bench/fresh/<owner>__<name>/labels.yaml`` (the checked block) with
``labeller_report.md`` (a copy of ``answer.md``). It never changes ``answer.md``, and it never
runs a detector, scanner or scorer.

The default DIR is ``~/orthrus-labelling``.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench import label_scope
from bench.corpora import BENCH, Entry, cache_dir, extracted_root, load_manifest
from bench.labels import LabelError, check_anchors, load_label_file

TEMPLATE = (
    Path(__file__).resolve().parent.parent / "docs" / "fresh-set-labelling-prompt-template.md"
)
REPO_PLACEHOLDER = "<OWNER/REPO>"
COMMIT_PLACEHOLDER = "<FULL 40-CHARACTER COMMIT SHA>"
CORPUS = "fresh"
RELABEL = "architect_relabel.md"
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
_JSON_BLOCK = re.compile(r"^```json[ \t]*\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)
# ADR-0041: the marker bench/label_bot.py writes before each answer in answer.md.
TURN_RE = re.compile(r"^<!-- label_bot turn [0-9]+ -->$", re.MULTILINE)


class KitError(Exception):
    """A kit or check step cannot go on."""


def folder_name(index: int, repo: str) -> str:
    """``<NN>-<owner>__<name>``, NN counted from 01 in walk order."""
    return f"{index:02d}-{repo.replace('/', '__')}"


def fill_prompt(template: str, repo: str, commit: str) -> str:
    """The template with the repository and commit filled in, and its filler's note removed."""
    if REPO_PLACEHOLDER not in template or COMMIT_PLACEHOLDER not in template:
        raise KitError("template lacks a placeholder")
    if f'"corpus": "{CORPUS}"' not in template:
        raise KitError(f"template corpus value is not {CORPUS!r}")
    lines = template.split("\n")
    if lines[0].startswith("<!--") and lines[0].endswith("-->"):
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines = lines[1:]
    text = "\n".join(lines)
    return text.replace(REPO_PLACEHOLDER, repo).replace(COMMIT_PLACEHOLDER, commit)


def zip_tree(root: Path, dest: Path) -> int:
    """Zip the regular files under ``root`` with paths relative to it; returns the file count.

    Deterministic: sorted names, fixed timestamps. Symlinks are refused, never followed.
    """
    files = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise KitError(f"symlink in the pinned tree: {path.relative_to(root)}")
        if path.is_file():
            files.append(path)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(root).as_posix(), ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    return len(files)


def make_kit(entries: list[Entry], out: Path, cache: Path, template: str) -> list[str]:
    """Create the kit folders; an existing folder is left alone. Returns the folder names."""
    made = []
    for i, entry in enumerate(entries, start=1):
        folder = out / folder_name(i, entry.repo)
        if folder.exists():
            continue
        root = extracted_root(entry, cache)
        if not root.is_dir():
            raise KitError(f"{entry.repo}: pinned tree not fetched (scripts/fetch_corpus.py)")
        staging = out / f".{folder.name}.partial"
        staging.mkdir(parents=True)
        zip_tree(root, staging / "repo.zip")
        (staging / "prompt.md").write_text(
            fill_prompt(template, entry.repo, entry.commit), encoding="utf-8"
        )
        staging.rename(folder)
        made.append(folder.name)
    return made


def last_turn(answer: str) -> str:
    """ADR-0041: ``answer.md`` written by ``bench/label_bot.py`` holds every answer, each after
    a turn marker; only the last answer counts. An answer without markers is read whole."""
    parts = TURN_RE.split(answer)
    return parts[-1]


def extract_json(answer: str) -> str:
    """The text of the single ```json block in the answer's last turn."""
    blocks = _JSON_BLOCK.findall(last_turn(answer))
    if len(blocks) != 1:
        raise KitError(
            f"the answer must contain exactly one ```json block; it contains {len(blocks)}"
        )
    text: str = blocks[0]
    return text


@dataclass(frozen=True)
class Change:
    """One decision of the architect's relabel file (ADR-0037 O7)."""

    folder: str  # the two-digit folder number, e.g. "04"
    label: str
    action: str  # "negative", "uncertain" or "add"
    note: str = ""
    add: tuple[tuple[str, object], ...] = ()


_ACTIONS = {"to negative (D2)": "negative", "to uncertain (D3)": "uncertain"}
_NEW_RULE = {"negative": "D2", "uncertain": "D3"}
_SECTIONS = {"## Changes": 5, "## Attribute additions (labels that stay positive)": 3}


def parse_relabel(text: str) -> list[Change]:
    """The decisions in the tables of the "Changes" and "Attribute additions" sections."""
    changes: list[Change] = []
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line.strip()
            continue
        if section not in _SECTIONS or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "Folder" or set("".join(cells)) <= {"-"}:
            continue
        if len(cells) != _SECTIONS[section]:
            raise KitError(f"{RELABEL}: a row of {section!r} needs {_SECTIONS[section]} cells")
        folder, label = cells[0], cells[1]
        if not re.fullmatch(r"[0-9]{2}", folder) or not re.fullmatch(r"L[0-9]{4}", label):
            raise KitError(f"{RELABEL}: bad folder or label in row {line!r}")
        if len(cells) == 5:
            if cells[2] not in _ACTIONS or not cells[3]:
                raise KitError(f"{RELABEL}: {folder} {label}: unknown action or empty note")
            changes.append(Change(folder, label, _ACTIONS[cells[2]], cells[3]))
            continue
        try:
            add = json.loads("{" + cells[2].strip("`") + "}")
        except json.JSONDecodeError as exc:
            raise KitError(f"{RELABEL}: {folder} {label}: bad attribute {cells[2]!r}") from exc
        changes.append(Change(folder, label, "add", add=tuple(sorted(add.items()))))
    seen: set[tuple[str, str]] = set()
    for c in changes:
        if (c.folder, c.label) in seen:
            raise KitError(f"{RELABEL}: {c.folder} {c.label} is named more than once")
        seen.add((c.folder, c.label))
    return changes


def _label_spans(text: str) -> list[tuple[int, int]]:
    """Where each object of the top-level "labels" array starts and ends in ``text``."""
    decoder = json.JSONDecoder()
    found = re.search(r'"labels"\s*:\s*\[', text)
    if found is None:
        raise KitError('the JSON block has no "labels" array')
    spans: list[tuple[int, int]] = []
    pos = found.end()
    while True:
        pos = len(text) - len(text[pos:].lstrip())
        if text[pos] == "]":
            return spans
        _, end = decoder.raw_decode(text, pos)
        spans.append((pos, end))
        pos = len(text) - len(text[end:].lstrip())
        pos += 1 if text[pos] == "," else 0


def apply_changes(text: str, changes: list[Change]) -> str:
    """``text`` with only the named label objects rewritten; every other byte stays."""
    if not changes:
        return text
    data = json.loads(text)
    labels = data["labels"]
    by_id = {lab["id"]: i for i, lab in enumerate(labels)}
    touched = set()
    for c in changes:
        if c.label not in by_id:
            raise KitError(f"{RELABEL}: {c.folder} {c.label}: no such label")
        lab = labels[by_id[c.label]]
        if lab["polarity"] != "positive":
            raise KitError(f"{RELABEL}: {c.folder} {c.label}: the label is not positive")
        if c.action == "add":
            for key, value in c.add:
                if key in lab.get("attributes", {}):
                    raise KitError(f"{RELABEL}: {c.folder} {c.label}: {key} is already set")
                lab.setdefault("attributes", {})[key] = value
        else:
            lab["polarity"], lab["rule"] = c.action, _NEW_RULE[c.action]
            lab.pop("attributes", None)
            lab["note"] = c.note
        touched.add(by_id[c.label])
    spans = _label_spans(text)
    out, last = [], 0
    for i, (start, end) in enumerate(spans):
        if i not in touched:
            continue
        indent = start - (text.rfind("\n", 0, start) + 1)
        body = json.dumps(labels[i], indent=2, ensure_ascii=False)
        out += [text[last:start], body.replace("\n", "\n" + " " * indent)]
        last = end
    new = "".join(out) + text[last:]
    try:
        same = json.loads(new) == data
    except json.JSONDecodeError:
        same = False
    if not same:
        raise KitError(f"{RELABEL}: rewriting the labels changed more than the decisions")
    return new


@dataclass(frozen=True)
class Result:
    folder: str
    repo: str
    status: str  # "pending", "pass" or "fail"
    problems: tuple[str, ...] = ()
    positives: int = 0
    negatives: int = 0
    uncertain: int = 0
    changes: int = 0
    text: str = ""  # the checked JSON block, decisions applied


def check_answer(
    entry: Entry,
    answer: str,
    staging: Path,
    manifest: Path,
    changes: Sequence[Change] = (),
    scoped: bool = False,
) -> Result:
    """Check one answer, with the architect's decisions for it applied, with the schema, the
    loader and the anchors. A decision that cannot be applied raises KitError: it is an error
    in the decision file, not in the answer. ``scoped`` (ADR-0054): a label on a file of an
    out-of-scope type is a problem."""
    try:
        text = extract_json(answer)
    except KitError as exc:
        return Result("", entry.repo, "fail", (str(exc),))
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        return Result("", entry.repo, "fail", (f"the JSON block does not parse: {exc}",))
    problems = []
    if isinstance(raw, dict):
        if raw.get("corpus") != CORPUS:
            problems.append(f'"corpus" must be "{CORPUS}", not {json.dumps(raw.get("corpus"))}')
        if raw.get("repo") != entry.repo:
            problems.append(f'"repo" must be "{entry.repo}", not {json.dumps(raw.get("repo"))}')
        labels = raw.get("labels") if scoped else None
        for lab in labels if isinstance(labels, list) else []:
            if isinstance(lab, dict) and label_scope.out_of_scope(str(lab.get("file", ""))):
                problems.append(
                    f"{lab.get('id')}: {lab.get('file')} is out of scope (ADR-0054): files of "
                    "this type are never labelled, not even as negatives; remove this label"
                )
    if problems:
        return Result("", entry.repo, "fail", tuple(problems))
    if changes:
        well_formed = isinstance(raw.get("labels"), list) and all(
            isinstance(lab, dict) and {"id", "polarity"} <= lab.keys() for lab in raw["labels"]
        )
        if not well_formed:
            raise KitError(f"{RELABEL}: decisions name labels of a malformed answer ({entry.repo})")
        text = apply_changes(text, list(changes))
    bench = staging / "bench"
    path = bench / CORPUS / entry.repo.replace("/", "__") / "labels.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(manifest, bench / CORPUS / "manifest.yaml")
    path.write_text(text, encoding="utf-8")
    try:
        lf = load_label_file(path)
    except LabelError as exc:
        message = str(exc).replace(f"{path}: ", "")
        return Result("", entry.repo, "fail", tuple(message.split("; ")))
    anchor_problems = tuple(p.removeprefix(f"{CORPUS}:") for p in check_anchors(lf))
    counts = {
        p: sum(1 for lab in lf.labels if lab.polarity == p)
        for p in ("positive", "negative", "uncertain")
    }
    return Result(
        "",
        entry.repo,
        "fail" if anchor_problems else "pass",
        anchor_problems,
        counts["positive"],
        counts["negative"],
        counts["uncertain"],
        len(changes),
        text,
    )


def stop_count(results: list[Result]) -> tuple[int, int, int]:
    """(repositories counted, positive labels, repositories with a positive), in walk order up
    to the first repository that has not passed (A2: none may be passed over)."""
    counted = positives = repos = 0
    for r in results:
        if r.status != "pass":
            break
        counted += 1
        positives += r.positives
        repos += 1 if r.positives else 0
    return counted, positives, repos


def render_status(results: list[Result], min_positives: int, min_repos: int) -> str:
    rows = [
        "# Fresh-set labelling status",
        "",
        "Generated by `scripts/fresh_kit.py check`. Do not edit by hand.",
        "",
        "| NN | repo | positives | negatives | uncertain | check |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        nn = r.folder.split("-", 1)[0]
        if r.status == "pending":
            rows.append(f"| {nn} | {r.repo} | | | | pending (no answer.md) |")
        elif r.status == "pass":
            check = f"pass ({r.changes} architect changes)" if r.changes else "pass"
            rows.append(
                f"| {nn} | {r.repo} | {r.positives} | {r.negatives} | {r.uncertain} | {check} |"
            )
        else:
            rows.append(f"| {nn} | {r.repo} | | | | fail ({len(r.problems)} errors) |")
    counted, positives, repos = stop_count(results)
    met = positives >= min_positives and repos >= min_repos
    rows += [
        "",
        f"Stop rule (counted in walk order up to the first repository not yet passed): "
        f"{counted} repositories counted, {positives} positive labels, {repos} repositories "
        f"with a positive. Needed: at least {min_positives} positive labels in at least "
        f"{min_repos} repositories. {'Met.' if met else 'Not met.'}",
        "",
    ]
    return "\n".join(rows)


def fix_message(r: Result) -> str:
    """A short message for the labeller, listing the exact errors."""
    lines = [
        f"Your labels for {r.repo} failed the mechanical check. Fix only these problems, rerun "
        "the self-check, and send the whole answer again in the same format:",
        "",
    ]
    lines += [f"- {p}" for p in r.problems]
    return "\n".join(lines) + "\n"


def run_check(
    entries: list[Entry],
    out: Path,
    staging: Path,
    manifest: Path,
    changes: Sequence[Change] = (),
    labels_out: Path | None = None,
) -> list[Result]:
    """Check every folder in walk order. With ``labels_out`` (``bench/fresh``), each passing
    repository's checked block is written there as ``labels.yaml``, with ``labeller_report.md``
    a copy of its ``answer.md``; a failing one has both removed."""
    names = {folder_name(i, e.repo)[:2]: folder_name(i, e.repo) for i, e in enumerate(entries, 1)}
    for c in changes:
        if c.folder not in names or not (out / names[c.folder] / "answer.md").is_file():
            raise KitError(f"{RELABEL}: {c.folder} {c.label}: folder {c.folder} has no answer")
    results = []
    for i, entry in enumerate(entries, start=1):
        name = folder_name(i, entry.repo)
        folder = out / name
        if not folder.is_dir():
            break
        answer = folder / "answer.md"
        if not answer.is_file():
            results.append(Result(name, entry.repo, "pending"))
            continue
        mine = [c for c in changes if c.folder == name[:2]]
        meta = folder / "labeller.json"
        scoped = meta.is_file() and json.loads(meta.read_text("utf-8")).get("scope") == (
            label_scope.ADR
        )
        text = answer.read_text(encoding="utf-8")
        r = check_answer(entry, text, staging / name, manifest, mine, scoped)
        r = replace(r, folder=name)
        results.append(r)
        repo_dir = labels_out / entry.repo.replace("/", "__") if labels_out else None
        if r.status == "pass":
            (folder / "check.txt").write_text("pass\n", encoding="utf-8")
            (folder / "labels.json").write_text(r.text, encoding="utf-8")
            if repo_dir is not None:
                repo_dir.mkdir(parents=True, exist_ok=True)
                (repo_dir / "labels.yaml").write_text(r.text, encoding="utf-8")
                shutil.copyfile(answer, repo_dir / "labeller_report.md")
        else:
            (folder / "check.txt").write_text(fix_message(r), encoding="utf-8")
            (folder / "labels.json").unlink(missing_ok=True)
            if repo_dir is not None:
                (repo_dir / "labels.yaml").unlink(missing_ok=True)
                (repo_dir / "labeller_report.md").unlink(missing_ok=True)
    return results


def main(argv: list[str] | None = None) -> int:
    from select_fresh import MIN_POSITIVE_REPOS, MIN_POSITIVES

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("kit", "check"))
    parser.add_argument("--first", type=int, default=15)
    parser.add_argument("--out", type=Path, default=Path.home() / "orthrus-labelling")
    args = parser.parse_args(argv)
    try:
        entries = load_manifest(CORPUS, BENCH)
        if args.command == "kit":
            args.out.mkdir(parents=True, exist_ok=True)
            template = TEMPLATE.read_text(encoding="utf-8")
            for name in make_kit(entries[: args.first], args.out, cache_dir(), template):
                print(f"made {name}")
            return 0
        staging = cache_dir() / "fresh-check"
        relabel = BENCH / CORPUS / RELABEL
        changes = parse_relabel(relabel.read_text(encoding="utf-8")) if relabel.is_file() else []
        results = run_check(
            entries,
            args.out,
            staging,
            BENCH / CORPUS / "manifest.yaml",
            changes,
            BENCH / CORPUS,
        )
        (args.out / "status.md").write_text(
            render_status(results, MIN_POSITIVES, MIN_POSITIVE_REPOS), encoding="utf-8"
        )
        for r in results:
            if r.status == "fail":
                print(f"== {r.folder}\n{fix_message(r)}")
        failed = sum(1 for r in results if r.status == "fail")
        print(f"checked: {sum(1 for r in results if r.status != 'pending')}, failed: {failed}")
        return 1 if failed else 0
    except KitError as exc:
        print(f"fresh_kit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
