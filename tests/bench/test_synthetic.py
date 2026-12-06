"""The synthetic holdout is exactly what the committed seed and templates generate (ADR-0008)."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from bench.labels import load_label_file
from bench.synthetic_holdout.generate import INSTANCES_PER_TEMPLATE, build, read_seed, write
from bench.synthetic_holdout.templates import TEMPLATES, Picker
from tests.conftest import REPO

SYN = REPO / "bench" / "synthetic_holdout"


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_regeneration_is_byte_identical(tmp_path: Path) -> None:
    write(tmp_path, read_seed())
    assert (tmp_path / "labels.yaml").read_bytes() == (SYN / "labels.yaml").read_bytes()
    assert _tree(tmp_path / "corpus") == _tree(SYN / "corpus")


def test_seed_is_committed_digits() -> None:
    assert re.fullmatch(r"[0-9]+\n", (SYN / "seed.txt").read_text("utf-8"))


def test_picker_draws_are_pinned() -> None:
    """SHA-256 draws: stable across Python versions (ADR-0008 O6)."""
    p = Picker("731406", "golden")
    assert [p._next() for _ in range(3)] == [
        2516030563114889389,
        12376372822031988411,
        476864610326535578,
    ]
    q = Picker("1", "x")
    assert (q.pick(list(range(100))), q.between(5, 9), q.sample(list("abcdef"), 3)) == (
        42,
        7,
        ["d", "b", "f"],
    )


def test_every_template_is_instantiated() -> None:
    files, _ = build(read_seed())
    projects = {path.split("/", 1)[0] for path in files}
    assert len(projects) == len(TEMPLATES) * INSTANCES_PER_TEMPLATE


def test_generator_uses_no_random_module() -> None:
    for name in ("generate.py", "templates.py"):
        text = (SYN / name).read_text("utf-8")
        assert not re.search(r"^\s*(import random|from random import)", text, re.MULTILINE), name


@pytest.mark.parametrize("language", ["python", "ts_js", "go", "java", "csharp", "config_only"])
def test_each_language_has_positives_and_negatives(language: str) -> None:
    lf = load_label_file(SYN / "labels.yaml")
    counts = Counter(lab.polarity for lab in lf.labels if lab.language == language)
    assert counts["positive"] > 0
    assert counts["negative"] > 0


def test_project_numbers_do_not_follow_template_order() -> None:
    """Instances are shuffled before numbering, so pNNN reveals neither template nor polarity."""
    seed = read_seed()
    unshuffled: list[str] = []
    for name in sorted(TEMPLATES):
        for i in range(INSTANCES_PER_TEMPLATE):
            unshuffled.append(min(TEMPLATES[name](Picker(seed, f"{name}#{i}")).files))
    files, _ = build(seed)
    first_file: dict[str, str] = {}
    for path in files:
        project, rel = path.split("/", 1)
        first_file.setdefault(project, rel)
    generated = [first_file[p] for p in sorted(first_file)]
    assert sorted(generated) == sorted(unshuffled)
    assert generated != unshuffled
