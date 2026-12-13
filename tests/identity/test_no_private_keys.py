"""ADR-0025 O5: no PEM private key anywhere in the repository tree (tracked or untracked)."""

from __future__ import annotations

import subprocess

from orthrus.identity.keys import contains_private_key
from tests.conftest import REPO


def test_no_pem_private_key_in_the_tree() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        capture_output=True,
        check=True,
    ).stdout.split(b"\0")
    hits = []
    for name in sorted(n.decode() for n in listed if n):
        path = REPO / name
        if path.is_file() and not path.is_symlink() and contains_private_key(path.read_bytes()):
            hits.append(name)
    assert hits == []
