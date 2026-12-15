"""Owners from CODEOWNERS, following GitHub's documented rules (ADR-0029 O6).

- The file is the first of ``.github/CODEOWNERS``, ``CODEOWNERS`` and ``docs/CODEOWNERS``.
- Patterns follow most gitignore rules; ``!`` negation and ``[ ]`` ranges are not supported, and
  a line that cannot be parsed is skipped.
- The last matching pattern wins. A matching pattern with no owners means no owner.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LOCATIONS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")
_OWNER = re.compile(r"^(@[A-Za-z0-9][A-Za-z0-9-]*(/[A-Za-z0-9._-]+)?|[^@\s]+@[^@\s]+\.[^@\s]+)$")


@dataclass(frozen=True)
class Rule:
    regex: re.Pattern[str]
    owners: tuple[str, ...]


def _translate(pattern: str) -> re.Pattern[str] | None:
    if pattern.startswith("!") or "[" in pattern or "]" in pattern or "\\" in pattern:
        return None  # unsupported by GitHub: the line is skipped
    anchored = pattern.startswith("/") or "/" in pattern.rstrip("/")
    body = pattern.strip("/")
    if not body:
        return None
    directory = pattern.endswith("/")
    out = []
    i = 0
    while i < len(body):
        if body.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif body.startswith("/**", i) and i + 3 == len(body):
            out.append("(?:/.*)?")
            i += 3
        elif body.startswith("**", i):
            out.append(".*")
            i += 2
        elif body[i] == "*":
            out.append("[^/]*")
            i += 1
        elif body[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(body[i]))
            i += 1
    prefix = "^" if anchored else "^(?:.*/)?"
    suffix = "/.*$" if directory else "(?:/.*)?$"
    return re.compile(prefix + "".join(out) + suffix)


def parse(text: str) -> tuple[Rule, ...]:
    rules = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("#", 1)[0].split()
        if not parts:
            continue
        regex = _translate(parts[0])
        owners = tuple(parts[1:])
        if regex is None or not all(_OWNER.match(o) for o in owners):
            continue
        rules.append(Rule(regex, owners))
    return tuple(rules)


def owners_of(rules: tuple[Rule, ...], path: str) -> tuple[str, ...]:
    """The owners of ``path`` (repository-relative, POSIX): the last matching rule's."""
    found: tuple[str, ...] = ()
    for rule in rules:
        if rule.regex.match(path):
            found = rule.owners
    return tuple(sorted(found))
