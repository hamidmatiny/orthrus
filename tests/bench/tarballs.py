"""Deterministic test tarballs (ADR-0009 O3).

`tarfile.open(mode="w:gz")` writes the current time into the gzip header, so the tarball's
SHA-256, and every cache path named after it, changed from run to run and leaked into the evidence
file. Members carry mtime 0 and the gzip header carries mtime 0, so equal members give equal bytes.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import tarfile


def gz_tarball(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return gzip.compress(buf.getvalue(), mtime=0)


def tree_sha256(members: dict[str, bytes]) -> str:
    """ADR-0012 O12 tree hash of ``members`` (``top/path`` -> bytes), computed independently.

    JCS of a list of [str, str] pairs is the compact JSON spelling for these plain paths.
    """
    pairs = sorted([n.split("/", 1)[1], hashlib.sha256(d).hexdigest()] for n, d in members.items())
    return hashlib.sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest()
