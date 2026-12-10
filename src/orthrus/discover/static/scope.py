"""Scope rules and inference tables from ``policy/surfaces/scope.yaml`` (ADR-0010 O3, O6)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from orthrus.policy.loader import PolicySet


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
        )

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
