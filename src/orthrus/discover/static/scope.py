"""Scope rules and inference tables from ``policy/surfaces/scope.yaml`` (ADR-0010 O3, O6)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from orthrus.policy.loader import PolicySet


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
                    ((e["prefix"], e["provider"]) for e in of("provider_model_prefix")),
                    key=lambda m: (-len(m[0]), m[0]),
                )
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

    def provider_for_model(self, model: str) -> str | None:
        for prefix, provider in self.provider_prefixes:
            if model.lower().startswith(prefix):
                return provider
        return None

    def host_provider(self, modules: set[str], callees: set[str]) -> str | None:
        """The provider of a hosting client the file imports or calls (ADR-0021), if any."""
        for prefix, provider in self.host_modules:
            if any(m == prefix or m.startswith((prefix + ".", prefix + "/")) for m in modules):
                return provider
        for call, provider in self.host_calls:
            if call in callees:
                return provider
        return None
