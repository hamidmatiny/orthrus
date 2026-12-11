#!/usr/bin/env python3
"""Draw a label review sample (ADR-0002 D8; dev-2: ADR-0013 O7).

    uv run python scripts/sample_labels.py --seed "$(cat bench/oss_holdout/review_seed.txt)"
    uv run python scripts/sample_labels.py --set dev2 --seed <SHA of the dev-2 bench(labels) commit>

oss_holdout (D8): 20 labels: 4 per stratum; in each stratum at least 1 negative and an uncertain
label wherever the stratum has one; at most 2 per repository; at least 3 made by the agent-CLI rule.

dev2 (O7): 10 labels: 2 per stratum, at least 1 of them positive; across the sample at least 2
negatives, an uncertain label if the set has any, at least 1 agent-CLI label if the set has any, and
at most 1 per repository.

Attempt n orders each stratum by SHA-256("<seed>:<n>:<repo>:<id>"); the first attempt meeting every
constraint is the sample. Reads labels and the manifest only: no detector, scanner or scorer runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from orthrus.safety.limits import BOOTSTRAP, load_yaml  # noqa: E402

HOLDOUT = REPO / "bench" / "oss_holdout"
SETS = {"oss_holdout": HOLDOUT, "dev2": REPO / "bench" / "dev2"}
STRATA = ("python", "ts_js", "go", "jvm_dotnet", "config_only")
PER_STRATUM = 4
PER_REPO = 2
MIN_NEW_RULE = 3
NEW_RULE_MARK = "agent-CLI rule"
MAX_ATTEMPTS = 100_000
DEV2_PER_STRATUM = 2
DEV2_PER_REPO = 1
DEV2_MIN_NEGATIVE = 2


class SampleError(Exception):
    pass


@dataclass(frozen=True)
class Item:
    repo: str
    stratum: str
    id: str
    polarity: str
    new_rule: bool
    label: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)
    commit: str = ""


def _key(seed: str, attempt: int, item: Item) -> str:
    return hashlib.sha256(f"{seed}:{attempt}:{item.repo}:{item.id}".encode()).hexdigest()


def _stratum_pick(items: Sequence[Item], seed: str, attempt: int) -> list[Item]:
    order = sorted(items, key=lambda it: _key(seed, attempt, it))
    chosen: list[Item] = []
    unc = [it for it in order if it.polarity == "uncertain"]
    if unc:
        chosen.append(unc[0])
    neg = [it for it in order if it.polarity == "negative" and it not in chosen]
    if not neg:
        raise SampleError(f"stratum {items[0].stratum if items else '?'} has no negative label")
    chosen.append(neg[0])
    for it in order:
        if len(chosen) == PER_STRATUM:
            break
        if it not in chosen:
            chosen.append(it)
    if len(chosen) < PER_STRATUM:
        raise SampleError(f"stratum {items[0].stratum} has fewer than {PER_STRATUM} labels")
    return chosen


def acceptable(sample: Sequence[Item]) -> bool:
    per_repo = Counter(it.repo for it in sample)
    return max(per_repo.values()) <= PER_REPO and sum(it.new_rule for it in sample) >= MIN_NEW_RULE


def _dev2_stratum_pick(items: Sequence[Item], seed: str, attempt: int) -> list[Item]:
    order = sorted(items, key=lambda it: _key(seed, attempt, it))
    pos = [it for it in order if it.polarity == "positive"]
    if not pos:
        raise SampleError(f"stratum {items[0].stratum if items else '?'} has no positive label")
    chosen = [pos[0]]
    for it in order:
        if len(chosen) == DEV2_PER_STRATUM:
            break
        if it not in chosen:
            chosen.append(it)
    if len(chosen) < DEV2_PER_STRATUM:
        raise SampleError(f"stratum {items[0].stratum} has fewer than {DEV2_PER_STRATUM} labels")
    return chosen


def dev2_acceptable(sample: Sequence[Item], population: Sequence[Item]) -> bool:
    if max(Counter(it.repo for it in sample).values()) > DEV2_PER_REPO:
        return False
    if sum(it.polarity == "negative" for it in sample) < DEV2_MIN_NEGATIVE:
        return False
    if any(it.polarity == "uncertain" for it in population) and not any(
        it.polarity == "uncertain" for it in sample
    ):
        return False
    return not (any(it.new_rule for it in population) and not any(it.new_rule for it in sample))


def draw(
    population: Sequence[Item],
    seed: str,
    *,
    max_attempts: int = MAX_ATTEMPTS,
    profile: str = "oss_holdout",
) -> tuple[int, list[Item]]:
    """Return (accepted attempt, sample in stratum order).

    ``profile`` is ``oss_holdout`` (ADR-0002 D8) or ``dev2`` (ADR-0013 O7). ``max_attempts``
    exists so tests of the give-up path stay fast; the CLI always uses ``MAX_ATTEMPTS``.
    """
    if not seed:
        raise SampleError("a committed seed is required")
    if profile not in SETS:
        raise SampleError(f"unknown profile {profile!r}")
    by_stratum = {s: [it for it in population if it.stratum == s] for s in STRATA}
    for attempt in range(max_attempts):
        if profile == "dev2":
            sample = [it for s in STRATA for it in _dev2_stratum_pick(by_stratum[s], seed, attempt)]
            if dev2_acceptable(sample, population):
                return attempt, sample
            continue
        sample = [it for s in STRATA for it in _stratum_pick(by_stratum[s], seed, attempt)]
        if acceptable(sample):
            return attempt, sample
    raise SampleError(f"no sample meets the constraints within {max_attempts} attempts")


def load_population(holdout: Path = HOLDOUT) -> list[Item]:
    manifest = load_yaml((holdout / "manifest.yaml").read_bytes(), BOOTSTRAP)
    pins = {e["repo"]: (e["stratum"], e["commit"]) for e in manifest["repos"]}
    items = []
    for path in sorted(holdout.glob("*/labels.yaml")):
        doc = load_yaml(path.read_bytes(), BOOTSTRAP)
        stratum, commit = pins[doc["repo"]]
        for lab in doc["labels"]:
            items.append(
                Item(
                    repo=doc["repo"],
                    stratum=stratum,
                    id=lab["id"],
                    polarity=lab["polarity"],
                    new_rule=NEW_RULE_MARK in lab.get("note", ""),
                    label=lab,
                    commit=commit,
                )
            )
    return items


def render(attempt: int, sample: Sequence[Item]) -> str:
    lines = []
    for n, it in enumerate(sample, 1):
        lab = it.label
        url = (
            f"https://github.com/{it.repo}/blob/{it.commit}/{lab['file']}"
            f"#L{lab['line_start']}-L{lab['line_end']}"
        )
        attrs = json.dumps(lab.get("attributes", {}), sort_keys=True, ensure_ascii=False)
        lines += [
            f"{n:>2}. {it.id} {it.repo} [{it.stratum}] {it.polarity} {lab['kind']} "
            f"rule={lab['rule']}{' agent-CLI-rule' if it.new_rule else ''}",
            f"    {url}",
            f"    anchor: {lab['anchor']}",
            f"    attributes: {attrs}",
        ]
        if lab.get("note"):
            lines.append(f"    note: {lab['note']}")
    lines.append(f"accepted attempt: {attempt}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", required=True, help="the committed seed (review_seed.txt)")
    ap.add_argument("--set", default="oss_holdout", choices=sorted(SETS), help="label set")
    args = ap.parse_args(argv)
    try:
        attempt, sample = draw(load_population(SETS[args.set]), args.seed.strip(), profile=args.set)
    except SampleError as exc:
        print(f"sample_labels: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(render(attempt, sample))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
