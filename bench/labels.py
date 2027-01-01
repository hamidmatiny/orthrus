"""Load and check benchmark label files (ADR-0002 D3 to D5, ADR-0007).

This module only reads labels and the corpus files they point at. It contains no scoring logic:
labels can be validated, and anchors checked, before any scorer or detector exists.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from orthrus.errors import OrthrusError
from orthrus.safety.limits import BOOTSTRAP, Limits, check_file_size, load_yaml
from orthrus.safety.paths import resolve_within
from orthrus.safety.validators import local_validator

BENCH = Path(__file__).resolve().parent
SCHEMA_PATH = BENCH / "scorer" / "labels.schema.json"

WINDOW = 3  # ADR-0002 O3 / ADR-0007 O3: anchor within anchor_line ± 3 lines
UNCERTAIN_CAP = Fraction(1, 10)  # ADR-0002 D3: more than 10% uncertain means revise the rules
CORPUS_LIMITS = replace(BOOTSTRAP, max_yaml_expanded_nodes=1_000_000)
# ADR-0012 O8: labels record ground truth, so anchors may sit in files larger than the scan limit.
ANCHOR_LIMITS = replace(CORPUS_LIMITS, max_file_bytes=16 * 1024 * 1024)

KIND_RULE = {
    "framework_agent": "D1.K1",
    "mcp_server_config": "D1.K2",
    "ci_agent": "D1.K3",
    "k8s_workload": "D1.K4",
    "managed_cloud_agent": "D1.K5",
    "runtime_observed": "D1.K6",  # ADR-0032 O2
    "wellknown_card": "D1.K7",  # ADR-0032 O3
}
RUNTIME_ATTRIBUTES = ("endpoint_class", "endpoints", "source")  # ADR-0032 O2

LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".ipynb": "python",
    ".ts": "ts_js",
    ".tsx": "ts_js",
    ".js": "ts_js",
    ".jsx": "ts_js",
    ".mjs": "ts_js",
    ".cjs": "ts_js",
    ".mts": "ts_js",
    ".cts": "ts_js",
    ".go": "go",
    ".java": "java",
    ".kt": "java",
    ".cs": "csharp",
}


class LabelError(OrthrusError):
    exit_code = 2


def language_of(path: str) -> str:
    """ADR-0007 O2: language stratum from the file extension; everything else is config_only."""
    return LANGUAGE_BY_SUFFIX.get(Path(path).suffix.lower(), "config_only")


@dataclass(frozen=True)
class Label:
    id: str
    file: str
    line_start: int
    line_end: int
    anchor_line: int
    anchor: str
    polarity: str
    kind: str
    rule: str
    attributes: Mapping[str, Any] = field(default_factory=dict)
    note: str = ""

    @property
    def language(self) -> str:
        return language_of(self.file)


@dataclass(frozen=True)
class LabelFile:
    path: Path
    root: Path
    corpus: str
    clean: bool
    labels: tuple[Label, ...]
    sha256: str


def _schema_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return local_validator(schema)


# dev2: ADR-0013; author_dev, author_holdout: ADR-0026; dev3: ADR-0039; fresh: ADR-0037 O5
REMOTE_SETS = ("oss_holdout", "clean", "dev2", "author_dev", "author_holdout", "dev3", "fresh")


def corpus_root(labels_path: Path, corpus: str, repo: str | None = None) -> Path:
    """ADR-0008: synthetic paths are relative to corpus/; others to the labels' directory.

    ADR-0012 O8: OSS holdout and clean paths are relative to the fetched, verified tree in the
    cache (``make fetch-corpora``), found through the set's manifest.
    """
    if corpus == "synthetic_holdout":
        return labels_path.parent / "corpus"
    if corpus in REMOTE_SETS:
        from bench.corpora import FetchError, cache_dir, entry_for, extracted_root

        try:
            entry = entry_for(corpus, str(repo), labels_path.parent.parent.parent)
        except FetchError as exc:
            raise LabelError(f"{labels_path}: {exc}") from None
        return extracted_root(entry, cache_dir())
    return labels_path.parent


def check_semantics(raw: Mapping[str, Any], where: str, path: Path | None = None) -> list[str]:
    """Rules the JSON Schema cannot express. Returns a list of problems (empty when valid)."""
    problems: list[str] = []
    seen: set[str] = set()
    corpus = raw.get("corpus")
    if corpus in REMOTE_SETS:
        repo = raw.get("repo")
        if not repo:
            problems.append(f"{where}: {corpus} labels must name their repo")
        elif path is not None and path.parent.name != repo.replace("/", "__"):
            problems.append(f"{where}: directory must be {repo.replace('/', '__')}")
        if bool(raw.get("clean", False)) != (corpus == "clean"):
            problems.append(f"{where}: clean: true is required in clean and only there")
    for item in raw.get("labels", []):
        lid = item.get("id", "?")
        here = f"{where}:{lid}"
        if lid in seen:
            problems.append(f"{here}: duplicate id")
        seen.add(lid)
        if item["line_end"] < item["line_start"]:
            problems.append(f"{here}: line_end before line_start")
        elif not item["line_start"] <= item["anchor_line"] <= item["line_end"]:
            problems.append(f"{here}: anchor_line outside line_start..line_end")
        polarity, kind, rule = item["polarity"], item["kind"], item["rule"]
        attrs = item.get("attributes")
        note = item.get("note", "")
        if polarity == "positive":
            if rule != KIND_RULE[kind]:
                problems.append(f"{here}: positive {kind} must cite {KIND_RULE[kind]}, not {rule}")
            if attrs is None:
                problems.append(f"{here}: positive label needs attributes")
            elif kind == "mcp_server_config" and "enabled" not in attrs:
                problems.append(f"{here}: mcp_server_config needs attributes.enabled")
            if attrs is not None and kind != "mcp_server_config" and "enabled" in attrs:
                problems.append(f"{here}: attributes.enabled is only for mcp_server_config")
            if attrs is not None and kind == "runtime_observed":
                missing = [k for k in RUNTIME_ATTRIBUTES if k not in attrs]
                if missing:
                    problems.append(f"{here}: runtime_observed needs attributes {missing}")
            if attrs is not None and kind != "runtime_observed":
                extra = sorted(k for k in RUNTIME_ATTRIBUTES if k in attrs)
                if extra:
                    problems.append(f"{here}: attributes {extra} are only for runtime_observed")
        else:
            if attrs is not None:
                problems.append(f"{here}: only positive labels carry attributes")
            expected = "D2" if polarity == "negative" else "D3"
            if rule != expected:
                problems.append(f"{here}: {polarity} label must cite {expected}, not {rule}")
            if not note:
                problems.append(f"{here}: {polarity} label needs a note")
        if attrs:
            for key in ("tools", "credential_refs", "permission_classes", "endpoints"):
                values = attrs.get(key)
                if values is not None and list(values) != sorted(values):
                    problems.append(f"{here}: attributes.{key} must be sorted")
    return problems


def anchor_lines(label: Label, lines: Sequence[str], window: int = WINDOW) -> list[int]:
    """1-based lines within [anchor_line - window, anchor_line + window] containing the anchor.

    The window is centred on the single declared anchor_line, never on the whole span, so a
    multi-line label gets no more slack than a single-line one (ADR-0007 O3).
    """
    lo = max(1, label.anchor_line - window)
    hi = min(len(lines), label.anchor_line + window)
    return [n for n in range(lo, hi + 1) if label.anchor in lines[n - 1]]


def resolve_anchor(label: Label, lines: Sequence[str], window: int = WINDOW) -> int | None:
    """The one line the anchor is tied to, or None if it is missing or ambiguous in the window."""
    hits = anchor_lines(label, lines, window)
    return hits[0] if len(hits) == 1 else None


def read_lines(root: Path, relpath: str, limits: Limits = CORPUS_LIMITS) -> list[str]:
    path = resolve_within(root, relpath)
    data = path.read_bytes()
    check_file_size(len(data), limits)
    return data.decode("utf-8").split("\n")


def check_anchors(lf: LabelFile, window: int = WINDOW) -> list[str]:
    """ADR-0002 D4 / ADR-0007 O3: each anchor occurs exactly once within anchor_line ± window."""
    if lf.labels and not lf.root.is_dir():
        return [f"{lf.corpus}: corpus tree not found at {lf.root} (run make fetch-corpora)"]
    problems: list[str] = []
    cache: dict[str, list[str]] = {}
    for label in lf.labels:
        if label.file not in cache:
            try:
                cache[label.file] = read_lines(lf.root, label.file, ANCHOR_LIMITS)
            except (OSError, OrthrusError, UnicodeDecodeError) as exc:
                problems.append(f"{lf.corpus}:{label.id}: cannot read {label.file}: {exc}")
                cache[label.file] = []
                continue
        lines = cache[label.file]
        if not lines:
            continue
        hits = anchor_lines(label, lines, window)
        if not hits:
            problems.append(
                f"{lf.corpus}:{label.id}: anchor {label.anchor!r} not found in "
                f"{label.file}:{label.anchor_line} ± {window}"
            )
        elif len(hits) > 1:
            problems.append(
                f"{lf.corpus}:{label.id}: anchor {label.anchor!r} is ambiguous in "
                f"{label.file}:{label.anchor_line} ± {window} (lines {hits})"
            )
    return problems


def uncertain_share(labels: Sequence[Label]) -> Fraction:
    if not labels:
        return Fraction(0)
    return Fraction(sum(1 for lab in labels if lab.polarity == "uncertain"), len(labels))


def load_label_file(path: Path) -> LabelFile:
    """Load, schema-validate and semantically check one labels.yaml. Raises LabelError."""
    data = path.read_bytes()
    raw = load_yaml(data, CORPUS_LIMITS)
    errors = sorted(_schema_validator().iter_errors(raw), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        loc = "/".join(str(p) for p in first.absolute_path) or "(root)"
        raise LabelError(f"{path}: schema violation at {loc}: {first.message}")
    problems = check_semantics(raw, raw["corpus"], path)
    if problems:
        raise LabelError(f"{path}: " + "; ".join(problems))
    labels = tuple(
        Label(
            id=item["id"],
            file=item["file"],
            line_start=item["line_start"],
            line_end=item["line_end"],
            anchor_line=item["anchor_line"],
            anchor=item["anchor"],
            polarity=item["polarity"],
            kind=item["kind"],
            rule=item["rule"],
            attributes=dict(item.get("attributes", {})),
            note=item.get("note", ""),
        )
        for item in raw["labels"]
    )
    share = uncertain_share(labels)
    # ADR-0012 O8: per-repo OSS files are capped as a set (set_uncertain_problems), not singly.
    if raw["corpus"] not in REMOTE_SETS and share > UNCERTAIN_CAP:
        raise LabelError(
            f"{path}: {share.numerator}/{share.denominator} uncertain is over the 10% cap "
            "(ADR-0002 D3): revise the rules before scoring"
        )
    return LabelFile(
        path=path,
        root=corpus_root(path, raw["corpus"], raw.get("repo")),
        corpus=raw["corpus"],
        clean=bool(raw.get("clean", False)),
        labels=labels,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def label_files(bench: Path = BENCH) -> list[Path]:
    """Every committed corpus labels file, in a fixed order."""
    files = sorted((bench / "dev").glob("*/labels.yaml"))
    files += sorted(p for p in [bench / "synthetic_holdout" / "labels.yaml"] if p.exists())
    for set_name in REMOTE_SETS:
        files += sorted((bench / set_name).glob("*/labels.yaml"))
    files += sorted((bench / "runtime").glob("*/labels.yaml"))  # ADR-0032
    return files


def set_uncertain_problems(files: Sequence[LabelFile]) -> list[str]:
    """ADR-0002 D3 / ADR-0012 O8: the 10% uncertain cap over each remote set as a whole."""
    problems = []
    for set_name in REMOTE_SETS:
        labels = [lab for lf in files if lf.corpus == set_name for lab in lf.labels]
        share = uncertain_share(labels)
        if share > UNCERTAIN_CAP:
            problems.append(
                f"{set_name}: {share.numerator}/{share.denominator} uncertain is over the 10% cap"
            )
    return problems
