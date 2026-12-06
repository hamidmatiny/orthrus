"""Typed errors. Each carries the CLI exit code it maps to (docs/cli.md)."""

from __future__ import annotations

EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_LIMIT = 3


class OrthrusError(Exception):
    """Base class. ``exit_code`` is what the CLI returns when this escapes."""

    exit_code: int = EXIT_USAGE


class UsageError(OrthrusError):
    exit_code = EXIT_USAGE


class PolicyError(OrthrusError):
    """A policy file is missing, invalid, unsourced or has no schema. Fail closed."""

    exit_code = EXIT_USAGE


class CanonicalJSONError(OrthrusError):
    """A value cannot be canonicalised (non-integer number, lone surrogate, bad type)."""

    exit_code = EXIT_USAGE


class LimitExceeded(OrthrusError):
    """A safety limit from policy/limits.yaml was hit."""

    exit_code = EXIT_LIMIT

    def __init__(self, limit_id: str, detail: str) -> None:
        super().__init__(f"safety limit {limit_id} exceeded: {detail}")
        self.limit_id = limit_id


class PathEscape(OrthrusError):
    """A path resolves outside the root it must stay within."""

    exit_code = EXIT_LIMIT


class ParseError(OrthrusError):
    """Untrusted input could not be parsed safely (syntax error, duplicate key, bad alias)."""

    exit_code = EXIT_USAGE
