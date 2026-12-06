"""The mutation harness itself (ADR-0004 O4): natural order, exact-once find, verified restore."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.conftest import REPO


def _harness() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mutation", REPO / "scripts" / "mutation.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["mutation"] = module
    spec.loader.exec_module(module)
    return module


mutation = _harness()


def _m(file: str, find: str, replace: str) -> object:
    return mutation.Mutation("M99", "", "test", file, find, replace, ("tests",))


def test_natural_order() -> None:
    ids = ["M10", "M2", "M01", "M11", "M9", "E3"]
    assert sorted(ids, key=mutation.natural_key) == ["E3", "M01", "M2", "M9", "M10", "M11"]


def test_applied_restores_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mutation, "REPO", tmp_path)
    monkeypatch.setattr(mutation, "PYCACHE_ROOTS", ())
    target = tmp_path / "f.py"
    target.write_bytes(b"x = 1\r\ny = 2\n")
    with mutation.applied(_m("f.py", "x = 1", "x = 9")):
        assert target.read_bytes() == b"x = 9\r\ny = 2\n"
    assert target.read_bytes() == b"x = 1\r\ny = 2\n"


@pytest.mark.parametrize("text", ["nothing here\n", "x = 1\nx = 1\n"])
def test_find_must_occur_exactly_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    monkeypatch.setattr(mutation, "REPO", tmp_path)
    (tmp_path / "f.py").write_text(text)
    with (
        pytest.raises(mutation.HarnessError, match="exactly 1"),
        mutation.applied(_m("f.py", "x = 1", "x = 2")),
    ):
        pass


def test_mutant_must_be_valid_python(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mutation, "REPO", tmp_path)
    target = tmp_path / "f.py"
    target.write_text("x = 1\n")
    with (
        pytest.raises(mutation.HarnessError, match="not valid Python"),
        mutation.applied(_m("f.py", "x = 1", "x = 1\\n_y = 2")),
    ):
        pass
    assert target.read_text() == "x = 1\n"


def test_restore_mismatch_is_loud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mutation, "REPO", tmp_path)
    monkeypatch.setattr(mutation, "PYCACHE_ROOTS", ())
    monkeypatch.setattr(mutation, "sha256", lambda _p: "0" * 64)
    (tmp_path / "f.py").write_text("x = 1\n")
    with (
        pytest.raises(mutation.HarnessError, match="RESTORE FAILED"),
        mutation.applied(_m("f.py", "x = 1", "x = 2")),
    ):
        pass


def test_mutations_file_loads_in_natural_order() -> None:
    ids = [m.id for m in mutation.load(REPO / "scripts" / "mutations.yaml")]
    assert ids == sorted(ids, key=mutation.natural_key)
    assert len(ids) == len(set(ids))
