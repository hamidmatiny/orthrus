"""Locate the bundled ``policy/`` and ``schemas/`` directories.

In a wheel they are force-included as ``orthrus/_data/`` (ADR-0004 O3). In an editable
checkout they live at the repository root.
"""

from __future__ import annotations

from pathlib import Path

_PKG = Path(__file__).resolve().parent


def _data_root() -> Path:
    bundled = _PKG / "_data"
    if (bundled / "policy").is_dir():
        return bundled
    repo_root = _PKG.parents[1]
    if (repo_root / "policy").is_dir() and (repo_root / "schemas").is_dir():
        return repo_root
    raise FileNotFoundError("cannot locate bundled policy/ and schemas/ directories")


def default_policy_dir() -> Path:
    return _data_root() / "policy"


def schemas_dir() -> Path:
    return _data_root() / "schemas"
