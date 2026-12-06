"""Stable, vendor-agnostic agent IDs (ADR-0001 O3)."""

from __future__ import annotations

import hashlib
import re

from orthrus.report.canonical_json import canonicalize

_SCOPE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


def agent_id(scope: str, kind: str, repo_or_host: str, path: str, declared_name: str) -> str:
    """``urn:orthrus:agent:<scope>:<first 16 hex of SHA-256(JCS(identity tuple))>``.

    The identity tuple is (kind, repo-or-host, path, declared name). Line numbers are not part
    of it, so the ID survives code moving within a file.
    """
    if not _SCOPE_RE.match(scope):
        raise ValueError(f"invalid scope {scope!r}: use [a-z0-9-], at most 63 characters")
    digest = hashlib.sha256(canonicalize([kind, repo_or_host, path, declared_name])).hexdigest()
    return f"urn:orthrus:agent:{scope}:{digest[:16]}"
