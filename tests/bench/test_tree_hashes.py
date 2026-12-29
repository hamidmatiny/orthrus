"""ADR-0012 O12: pinning tree_sha256 in manifests, and carrying it through re-selection."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from bench.corpora import Entry, FetchError
from tests.bench.tarballs import gz_tarball, tree_sha256
from tests.conftest import REPO


def _load(name: str) -> ModuleType:
    scripts = str(REPO / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


th = _load("tree_hashes")
sel = _load("select_holdout")

A, B = "a" * 64, "b" * 64
MANIFEST = """# header
set: "oss_holdout"
reserves:
  python: ["acme/spare"]
repos:
  - repo: "acme/one"
    stratum: "python"
    tarball_bytes: 10
  - repo: "acme/two"
    stratum: "go"
    tarball_bytes: 20
"""


def test_tree_hash_goes_after_tarball_bytes_and_is_idempotent() -> None:
    out = th.insert_tree_hashes(MANIFEST, {"acme/one": A, "acme/two": B})
    assert out == MANIFEST.replace(
        "tarball_bytes: 10\n", f'tarball_bytes: 10\n    tree_sha256: "{A}"\n'
    ).replace("tarball_bytes: 20\n", f'tarball_bytes: 20\n    tree_sha256: "{B}"\n')
    assert th.insert_tree_hashes(out, {"acme/one": A, "acme/two": B}) == out
    assert th.insert_tree_hashes(out, {}) == out  # an existing pin is kept


def test_a_changed_pin_is_refused() -> None:
    pinned = th.insert_tree_hashes(MANIFEST, {"acme/one": A})
    with pytest.raises(FetchError, match="never changed silently"):
        th.insert_tree_hashes(pinned, {"acme/one": B})


def test_an_entry_without_tarball_bytes_is_an_error() -> None:
    with pytest.raises(FetchError, match="no tarball_bytes line for acme/spare"):
        th.insert_tree_hashes(MANIFEST, {"acme/spare": A})


def _entry(blob: bytes, **kw: object) -> Entry:
    fields: dict[str, object] = {
        "set_name": "oss_holdout",
        "repo": "acme/one",
        "stratum": "python",
        "commit": "c" * 40,
        "tarball_url": "https://codeload.github.com/acme/one/tar.gz/" + "c" * 40,
        "tarball_sha256": hashlib.sha256(blob).hexdigest(),
        "tarball_bytes": len(blob),
        "tree_sha256": "",
    }
    fields.update(kw)
    return Entry(**fields)  # type: ignore[arg-type]


def test_only_a_tarball_matching_its_pin_is_hashed(tmp_path: Path) -> None:
    blob = gz_tarball({"one-c/app.py": b"x"})
    entry = _entry(blob)
    path = tmp_path / f"{entry.tarball_sha256}.tar.gz"
    path.write_bytes(blob)
    assert th.pinned_tarball(entry, tmp_path) == path
    corrupted = bytearray(blob)
    corrupted[-1] ^= 0xFF  # same size, different bytes
    path.write_bytes(bytes(corrupted))
    with pytest.raises(FetchError, match="no cached tarball matches"):
        th.pinned_tarball(entry, tmp_path)
    regenerated = gz_tarball({"renamed-c/app.py": b"x"})  # same tree, different bytes
    path.write_bytes(regenerated)
    with pytest.raises(FetchError, match="no cached tarball matches"):
        th.pinned_tarball(entry, tmp_path)
    path.unlink()
    with pytest.raises(FetchError, match="no cached tarball matches"):
        th.pinned_tarball(entry, tmp_path)


def test_tarball_flag_prints_the_tree_hash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    members = {"top/a.py": b"a", "top/b/c.txt": b"c"}
    (tmp_path / "x.tar.gz").write_bytes(gz_tarball(members))
    assert th.main(["--tarball", str(tmp_path / "x.tar.gz")]) == 0
    assert capsys.readouterr().out == tree_sha256(members) + "\n"


def test_committed_manifests_pin_every_entry_once() -> None:
    # ADR-0037: the fresh manifest exists only once the walk has pinned its first batch.
    walked = (REPO / "bench" / "fresh" / "manifest.yaml").is_file()
    for set_name in (s for s in th.REMOTE_SETS if s != "fresh" or walked):
        text = (REPO / "bench" / set_name / "manifest.yaml").read_text(encoding="utf-8")
        assert text.count("    tree_sha256: ") == text.count("    tarball_bytes: ")
        trees = {e.repo: e.tree_sha256 for e in th._entries(set_name)}
        assert th.insert_tree_hashes(text, trees) == text


def test_reselection_carries_a_pin_only_at_the_same_commit() -> None:
    previous = {"repos": [{"repo": "acme/one", "commit": "c1", "tree_sha256": A}]}
    entries = [
        {"repo": "acme/one", "commit": "c1", "tarball_bytes": 1},
        {"repo": "acme/two", "commit": "c2", "tarball_bytes": 2},
    ]
    out = sel.carry_tree_hashes(entries, previous)
    assert out[0] == {"repo": "acme/one", "commit": "c1", "tarball_bytes": 1, "tree_sha256": A}
    assert "tree_sha256" not in out[1]
    moved = [{"repo": "acme/one", "commit": "c9", "tarball_bytes": 1}]
    assert "tree_sha256" not in sel.carry_tree_hashes(moved, previous)[0]
    assert sel.carry_tree_hashes(entries, None) == entries
