"""The K6 ``runtime_observed`` detector (ADR-0032 O2, ADR-0033 O5).

Within one log file, contacts are grouped by (source, endpoint class). A group is positive when
``min_contacts`` of its contacts fall within ``window_seconds`` of each other. A file without
timestamps is one window. Times are Decimals, compared exactly; a difference equal to the window
is inside it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from orthrus.discover.runtime.endpoints import Matcher, normalise_host, normalise_source
from orthrus.discover.runtime.parsers import Contact
from orthrus.errors import PolicyError
from orthrus.policy.loader import PolicySet

K6_FILE = "runtime/k6.yaml"


@dataclass(frozen=True)
class K6Rule:
    min_contacts: int
    window_seconds: int


def load_rule(policy: PolicySet) -> K6Rule:
    values = {str(e["id"]): int(e["value"]) for e in policy.get(K6_FILE).entries}
    try:
        return K6Rule(values["min_contacts"], values["window_seconds"])
    except KeyError as exc:
        raise PolicyError(f"{K6_FILE}: missing {exc.args[0]}") from None


@dataclass(frozen=True)
class Group:
    source: str
    endpoint_class: str
    first_line: int
    contacts: int
    endpoints: tuple[str, ...]
    providers: tuple[str, ...]
    positive: bool


def _within_window(times: Sequence[Decimal], rule: K6Rule) -> bool:
    ordered = sorted(times)
    span = rule.min_contacts - 1
    window = Decimal(rule.window_seconds)
    return any(ordered[i + span] - ordered[i] <= window for i in range(len(ordered) - span))


def detect(contacts: Sequence[Contact], matcher: Matcher, rule: K6Rule) -> list[Group]:
    """Every (source, class) group with at least one contact, positive or not, sorted."""
    members: dict[tuple[str, str], list[tuple[Contact, str, str]]] = {}
    for contact in contacts:
        host = normalise_host(contact.host)
        if host is None:
            continue
        endpoint = matcher.classify(host)
        if endpoint is None:
            continue
        key = (normalise_source(contact.source), endpoint.endpoint_class)
        members.setdefault(key, []).append((contact, host, endpoint.provider))
    groups: list[Group] = []
    for (source, cls), items in members.items():
        times = [c.ts for c, _, _ in items]
        if len(items) < rule.min_contacts:
            positive = False
        elif any(t is None for t in times):
            positive = True  # no timestamps: the whole file is one window (ADR-0032 O5)
        else:
            positive = _within_window([t for t in times if t is not None], rule)
        groups.append(
            Group(
                source=source,
                endpoint_class=cls,
                first_line=min(c.line for c, _, _ in items),
                contacts=len(items),
                endpoints=tuple(sorted({h for _, h, _ in items})),
                providers=tuple(sorted({p for _, _, p in items})),
                positive=positive,
            )
        )
    groups.sort(key=lambda g: (g.first_line, g.source, g.endpoint_class))
    return groups


def group_doc(group: Group, file: str) -> Mapping[str, object]:
    return {
        "file": file,
        "line": group.first_line,
        "source": group.source,
        "endpoint_class": group.endpoint_class,
        "endpoints": list(group.endpoints),
        "providers": list(group.providers),
        "contacts": group.contacts,
    }
