"""Host normalisation and endpoint matching (ADR-0032 O2, ADR-0033 O3, O4).

Matching is exact, or by a documented pattern whose ``{name}`` placeholders stand for one or more
of ``[a-z0-9-]`` inside a single DNS label, anchored at both ends. There is no suffix test, so a
provider name used as a subdomain of another domain never matches.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from orthrus.policy.loader import PolicySet

ENDPOINT_FILES = ("endpoints/llm_api.yaml", "endpoints/mcp_remote.yaml")
_PLACEHOLDER = re.compile(r"\{[a-z]+\}")
_LABEL = re.compile(r"^[a-z0-9-]{1,63}$")


def _strip_port(value: str) -> str:
    """``[v6]:p`` -> ``v6``; ``host:p`` -> ``host``; a bare IPv6 literal is kept whole."""
    if value.startswith("["):
        end = value.find("]")
        return value[1:end] if end > 0 else value
    if value.count(":") == 1:
        head, _, tail = value.partition(":")
        if tail.isdigit() or tail == "":
            return head
    return value


def normalise_host(raw: str) -> str | None:
    """Lower-case A-label host without port or trailing dot; None if it is not a usable name.

    IP literals return None: an address alone cannot be attributed to a provider (ADR-0032 D3).
    """
    value = _strip_port(raw.strip())
    if value.endswith("."):
        value = value[:-1]
    if value == "-":
        return None
    try:
        ipaddress.ip_address(value)
        return None
    except ValueError:
        pass
    labels: list[str] = []
    for label in value.split("."):  # an empty label fails _LABEL below
        if label.isascii():
            label = label.lower()
        else:
            try:
                label = label.encode("idna").decode("ascii").lower()
            except UnicodeError:
                return None
        if not _LABEL.match(label):
            return None
        labels.append(label)
    return ".".join(labels)


def normalise_source(raw: str) -> str:
    """Client address as a canonical IP string where possible (brackets and port removed)."""
    value = _strip_port(raw.strip())
    try:
        return ipaddress.ip_address(value).compressed
    except ValueError:
        return value.lower()


def _compile(pattern: str) -> re.Pattern[str]:
    parts = _PLACEHOLDER.split(pattern)
    body = "[a-z0-9-]+".join(re.escape(p) for p in parts)
    return re.compile(rf"^{body}$")


@dataclass(frozen=True)
class Endpoint:
    entry_id: str
    endpoint_class: str  # llm | mcp
    provider: str


@dataclass(frozen=True)
class Matcher:
    exact: Mapping[str, Endpoint]
    patterns: Sequence[tuple[re.Pattern[str], Endpoint]]

    def classify(self, host: str) -> Endpoint | None:
        """The endpoint a *normalised* host belongs to, or None."""
        hit = self.exact.get(host)
        if hit is not None:
            return hit
        for regex, endpoint in self.patterns:
            if regex.match(host):
                return endpoint
        return None


def build_matcher(entries: Sequence[Mapping[str, object]]) -> Matcher:
    exact: dict[str, Endpoint] = {}
    patterns: list[tuple[re.Pattern[str], Endpoint]] = []
    for entry in entries:
        endpoint = Endpoint(str(entry["id"]), str(entry["class"]), str(entry["provider"]))
        for host in entry.get("hosts", []) or []:  # type: ignore[attr-defined]
            if host in exact:
                raise ValueError(f"endpoint host {host!r} is listed twice")
            exact[str(host)] = endpoint
        for pattern in entry.get("patterns", []) or []:  # type: ignore[attr-defined]
            patterns.append((_compile(str(pattern)), endpoint))
    patterns.sort(key=lambda item: item[0].pattern)
    return Matcher(exact=exact, patterns=tuple(patterns))


def load_matcher(policy: PolicySet) -> Matcher:
    entries: list[Mapping[str, object]] = []
    for relpath in ENDPOINT_FILES:
        entries.extend(policy.get(relpath).entries)
    return build_matcher(entries)
