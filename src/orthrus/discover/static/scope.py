"""Scope rules and inference tables from ``policy/surfaces/scope.yaml`` (ADR-0010 O3, O6)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from orthrus.discover.static.ir import Call
from orthrus.policy.loader import PolicySet

# ADR-0050 rule 1: where a model client's construction writes its base URL. A keyword or object
# key (``OpenAI(base_url=...)``, ``new OpenAI({ baseURL })``) or a setter call whose first
# argument is the URL (``option.WithBaseURL("...")``, ``.baseUrl("...")``).
BASE_URL_KEYS = ("base_url", "baseURL", "baseUrl")
BASE_URL_CALLS = ("WithBaseURL", "baseUrl")


@dataclass(frozen=True)
class BaseUrl:
    """What a file says about its model clients' base URLs (ADR-0050 rules 1 and 2)."""

    present: bool = False  # some client sets a base URL, literal or not (rule 2 then never applies)
    provider: str | None = None  # the one vendor whose listed host the literal URLs name (rule 1)


def url_host(url: str) -> str | None:
    """The lower-case host of an absolute URL literal, without a trailing dot; else None."""
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname
    except ValueError:
        return None
    if not parts.scheme or not host:
        return None
    return host.rstrip(".")


@dataclass(frozen=True)
class ToolFactory:
    """A call that creates a tool, and where it keeps the tool's declared name (ADR-0021)."""

    call: str  # dotted tail of the callee, e.g. "functiontool.New"
    name_key: str | None = None
    name_arg: int | None = None
    func_key: str | None = None
    func_arg: int | None = None


@dataclass(frozen=True)
class Scope:
    test_dirs: frozenset[str]
    test_suffixes: tuple[str, ...]
    test_names: frozenset[str]
    test_prefixes: tuple[tuple[str, str], ...]  # (prefix, extension)
    vendored_dirs: frozenset[str]
    credential_suffixes: tuple[str, ...]
    provider_modules: tuple[tuple[str, str], ...]  # (module prefix, provider), longest first
    provider_prefixes: tuple[tuple[str, str], ...]  # (model string prefix, provider)
    # ADR-0050: rule 2's prefixes, used only when the file sets no base URL at all.
    bare_prefixes: tuple[tuple[str, str], ...] = ()
    base_url_hosts: tuple[tuple[str, str], ...] = ()  # ADR-0050 rule 1: (exact host, provider)
    base_url_patterns: tuple[tuple[re.Pattern[str], str], ...] = ()  # (anchored host, provider)
    host_modules: tuple[tuple[str, str], ...] = ()  # ADR-0021: (module prefix, provider)
    host_calls: tuple[tuple[str, str], ...] = ()  # ADR-0021: (callee last segment, provider)
    tool_factories: tuple[ToolFactory, ...] = ()  # ADR-0021
    # ADR-0048 F15: (language, type name) of collection constructors; with no arguments and no
    # elements they are an empty tools value.
    collections: frozenset[tuple[str, str]] = frozenset()

    @classmethod
    def from_policy(cls, policy: PolicySet) -> Scope:
        entries = policy.get("surfaces/scope.yaml").entries

        def of(t: str) -> list[Mapping[str, Any]]:
            return [e for e in entries if e["type"] == t]

        tests = of("test_path")
        return cls(
            test_dirs=frozenset(e["dir"] for e in tests if "dir" in e),
            test_suffixes=tuple(sorted(e["suffix"] for e in tests if "suffix" in e)),
            test_names=frozenset(e["name"] for e in tests if "name" in e),
            test_prefixes=tuple(sorted((e["prefix"], e["ext"]) for e in tests if "prefix" in e)),
            vendored_dirs=frozenset(e["dir"] for e in of("vendored_dir")),
            credential_suffixes=tuple(sorted(e["suffix"] for e in of("credential_name"))),
            provider_modules=tuple(
                sorted(
                    ((e["module"], e["provider"]) for e in of("provider_module")),
                    key=lambda m: (-len(m[0]), m[0]),
                )
            ),
            provider_prefixes=tuple(
                sorted(
                    (
                        (e["prefix"], e["provider"])
                        for e in of("provider_model_prefix")
                        if not e.get("without_base_url")
                    ),
                    key=lambda m: (-len(m[0]), m[0]),
                )
            ),
            bare_prefixes=tuple(
                sorted(
                    (
                        (e["prefix"], e["provider"])
                        for e in of("provider_model_prefix")
                        if e.get("without_base_url")
                    ),
                    key=lambda m: (-len(m[0]), m[0]),
                )
            ),
            base_url_hosts=tuple(
                sorted(
                    (e["host"], e["provider"]) for e in of("provider_base_url_host") if "host" in e
                )
            ),
            base_url_patterns=tuple(
                (re.compile(e["pattern"]), e["provider"])
                for e in sorted(of("provider_base_url_host"), key=lambda e: e["id"])
                if "pattern" in e
            ),
            host_modules=tuple(
                sorted(
                    ((e["module"], e["provider"]) for e in of("provider_host") if "module" in e),
                    key=lambda m: (-len(m[0]), m[0]),
                )
            ),
            host_calls=tuple(
                sorted((e["call"], e["provider"]) for e in of("provider_host") if "call" in e)
            ),
            tool_factories=tuple(
                ToolFactory(
                    call=e["call"],
                    name_key=e.get("name_key"),
                    name_arg=e.get("name_arg"),
                    func_key=e.get("func_key"),
                    func_arg=e.get("func_arg"),
                )
                for e in of("tool_factory")
            ),
            collections=frozenset((e["language"], e["name"]) for e in of("collection_constructor")),
        )

    def empty_collections(self, language: str) -> frozenset[str]:
        """ADR-0048 F15: the collection type names of ``language``."""
        return frozenset(name for lang, name in self.collections if lang == language)

    def is_test(self, relpath: str) -> bool:
        p = PurePosixPath(relpath)
        if any(part in self.test_dirs for part in p.parts[:-1]):
            return True
        name = p.name
        if name in self.test_names or name.endswith(self.test_suffixes):
            return True
        return any(name.startswith(pre) and name.endswith(ext) for pre, ext in self.test_prefixes)

    def is_vendored(self, relpath: str) -> bool:
        return any(part in self.vendored_dirs for part in PurePosixPath(relpath).parts[:-1])

    def is_credential(self, name: str) -> bool:
        return name.upper() == name and name.endswith(self.credential_suffixes)

    def is_credential_key(self, key: str) -> bool:
        """A config key holding a secret: ``api_key``, ``password``, ``X-API-KEY`` (ADR-0025)."""
        return ("_" + key.upper().replace("-", "_")).endswith(self.credential_suffixes)

    def provider_for_module(self, modules: set[str]) -> str | None:
        for prefix, provider in self.provider_modules:
            if any(m == prefix or m.startswith((prefix + ".", prefix + "/")) for m in modules):
                return provider
        return None

    def provider_for_model(self, model: str, *, base_url: bool = False) -> str | None:
        """The provider a model name's prefix names. ADR-0050 rule 2: the ``without_base_url``
        prefixes apply only when the file sets no base URL, so a model name never overrides an
        explicit base URL."""
        tables = self.provider_prefixes if base_url else self.provider_prefixes + self.bare_prefixes
        for prefix, provider in sorted(tables, key=lambda m: (-len(m[0]), m[0])):
            if model.lower().startswith(prefix):
                return provider
        return None

    def provider_for_host(self, host: str) -> str | None:
        """ADR-0050 rule 4: a listed host matched exactly, or an anchored pattern matched whole."""
        for listed, provider in self.base_url_hosts:
            if host == listed:
                return provider
        for pattern, provider in self.base_url_patterns:
            if pattern.fullmatch(host):
                return provider
        return None

    def base_url(self, calls: Iterable[Call]) -> BaseUrl:
        """ADR-0050 rules 1 and 2 for one file: whether any client sets a base URL, and the vendor
        its literal URLs name when they all name one. A URL read from the environment counts as
        present but names no vendor (rule 5): its value is not in the code."""
        present = False
        urls: list[str] = []
        for call in calls:
            for key in BASE_URL_KEYS:
                value = call.keys.get(key)
                if value is not None:
                    present = True
                    urls.extend(value.strings)
            if call.last in BASE_URL_CALLS and call.args:
                present = True
                urls.extend(call.args[0].strings)
        providers = set()
        for url in urls:
            host = url_host(url)
            provider = self.provider_for_host(host) if host else None
            providers.add(provider)
        named = providers - {None}
        return BaseUrl(present, next(iter(named)) if len(providers) == 1 and named else None)

    def host_provider(self, modules: set[str], callees: set[str]) -> str | None:
        """The provider of a hosting client the file imports or calls (ADR-0021), if any."""
        for prefix, provider in self.host_modules:
            if any(m == prefix or m.startswith((prefix + ".", prefix + "/")) for m in modules):
                return provider
        for call, provider in self.host_calls:
            if call in callees:
                return provider
        return None
