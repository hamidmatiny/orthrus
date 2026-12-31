"""ADR-0009: isolated copies, parallel pool, deterministic order, changed-break selection."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType

import pytest

from tests.conftest import REPO


def _load(name: str) -> ModuleType:
    if name in sys.modules and getattr(sys.modules[name], "__file__", "").startswith(str(REPO)):
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


mutation = _load("mutation")
evidence = _load("test_evidence")


def _m(
    mid: str,
    file: str = "f.py",
    find: str = "x = 1",
    replace: str = "x = 2",
    tests: tuple[str, ...] = ("tests",),
) -> object:
    return mutation.Mutation(mid, "", "test", file, find, replace, tests)


def _git_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text("ignored.txt\n")
    (root / "f.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.invalid",
            "commit",
            "-qm",
            "init",
        ],
        check=True,
    )
    (root / "untracked.py").write_text("y = 1\n")
    (root / "ignored.txt").write_text("secret-ish\n")
    return root


# ---------------------------------------------------------------- copies
def test_copy_holds_what_the_tests_see(tmp_path: Path) -> None:
    root = _git_repo(tmp_path / "repo")
    dest = tmp_path / "copy"
    mutation.make_copy(root, dest)
    assert (dest / "f.py").read_text() == "x = 1\n"
    assert (dest / "untracked.py").exists()
    assert not (dest / "ignored.txt").exists()
    assert (dest / ".git" / "HEAD").exists()
    status = subprocess.run(
        ["git", "-C", str(dest), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert status == "?? untracked.py\n"


def test_real_copy_imports_from_itself(tmp_path: Path) -> None:
    dest = tmp_path / "copy"
    mutation.make_copy(REPO, dest)
    mutation.verify_copy(dest)


def test_copy_that_imports_from_outside_is_refused(tmp_path: Path) -> None:
    """No src/ in the copy: orthrus would come from the editable install, outside the copy."""
    for pkg in ("bench", "tests"):
        (tmp_path / pkg).mkdir()
        (tmp_path / pkg / "__init__.py").write_text("")
    with pytest.raises(mutation.HarnessError, match="not isolated"):
        mutation.verify_copy(tmp_path)


# ---------------------------------------------------------------- pool
@pytest.fixture
def light_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    """Copies are plain git-tracked trees; skip the import probe (no orthrus in a toy repo)."""
    monkeypatch.setattr(mutation, "verify_copy", lambda _copy: None)


def test_results_come_back_in_natural_order(tmp_path: Path, light_pool: None) -> None:
    root = _git_repo(tmp_path / "repo")
    seen: set[Path] = set()
    lock = threading.Lock()

    def slow_first(m: object, copy: Path) -> str:
        with lock:
            seen.add(copy)
        time.sleep({"M1": 0.3, "M2": 0.2, "M10": 0.0}[m.id])  # type: ignore[attr-defined]
        return m.id  # type: ignore[attr-defined]

    out = mutation.Pool(3, root=root).map(slow_first, [_m("M10"), _m("M2"), _m("M1")])
    assert out == ["M1", "M2", "M10"]
    assert len(seen) == 3 and root not in seen


def test_breaks_are_applied_in_the_copy_never_the_working_tree(
    tmp_path: Path, light_pool: None
) -> None:
    root = _git_repo(tmp_path / "repo")

    def apply_and_look(m: object, copy: Path) -> tuple[str, str]:
        with mutation.applied(m, copy):
            return (copy / "f.py").read_text(), (root / "f.py").read_text()

    [(in_copy, in_tree)] = mutation.Pool(2, root=root).map(apply_and_look, [_m("M1")])
    assert (in_copy, in_tree) == ("x = 2\n", "x = 1\n")
    assert (root / "f.py").read_text() == "x = 1\n"


def test_working_tree_change_fails_the_run(tmp_path: Path, light_pool: None) -> None:
    root = _git_repo(tmp_path / "repo")

    def vandal(_m: object, _copy: Path) -> None:
        (root / "f.py").write_text("x = 666\n")

    with pytest.raises(mutation.HarnessError, match="WORKING TREE CHANGED"):
        mutation.Pool(1, root=root).map(vandal, [_m("M1")])


def test_progress_every_n_items_and_at_the_end(tmp_path: Path, light_pool: None) -> None:
    """A long run reports done/total every `every` items, and once at the end."""
    root = _git_repo(tmp_path / "repo")
    seen: list[tuple[int, int]] = []
    items = [_m(f"M{n}") for n in range(1, 8)]
    pool = mutation.Pool(3, root=root, progress=lambda d, n: seen.append((d, n)), every=3)
    pool.map(lambda _m, _copy: None, items)
    assert seen == [(3, 7), (6, 7), (7, 7)]
    assert mutation.PROGRESS_EVERY == 50
    with pytest.raises(mutation.HarnessError, match="progress interval"):
        mutation.Pool(1, every=0)


def test_evidence_logs_progress_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The evidence harness prints `progress: done/total breaks, N s elapsed`, flushed."""
    calls: list[object] = []

    class FakePool:
        def __init__(self, jobs: int, progress: object = None) -> None:
            calls.append(progress)
            self.progress = progress

        def map(self, fn: object, items: list[object]) -> list[object]:
            if self.progress is None:
                return [(0, [], {})]
            for done in range(1, len(items) + 1):
                if done % 2 == 0 or done == len(items):
                    self.progress(done, len(items))  # type: ignore[operator]
            raise mutation.HarnessError("stop after progress")

    monkeypatch.setattr(evidence, "Pool", FakePool)
    monkeypatch.setattr(evidence, "missing_selections", lambda _b: [])
    assert evidence.main(["--phase", "x", "--whole-suite"]) == 2
    out = capsys.readouterr().out.splitlines()
    assert calls[0] is None and callable(calls[1])  # the baseline run logs no progress
    assert out and all(line.startswith("progress: ") for line in out)
    done, total = out[-1].split()[1].split("/")
    assert done == total and int(total) > 0
    assert out[-1].startswith(f"progress: {total}/{total} breaks, ")
    assert out[-1].endswith(" s elapsed")


def test_jobs_must_be_positive() -> None:
    with pytest.raises(mutation.HarnessError, match="at least 1"):
        mutation.Pool(0)


def test_mutation_exit_status_and_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    outcomes = [
        mutation.Outcome("M1", "caught", "M1 caught"),
        mutation.Outcome("M2", "SURVIVED", "M2 SURVIVED"),
    ]
    monkeypatch.setattr(mutation, "load", lambda _p: [_m("M1"), _m("M2")])
    monkeypatch.setattr(mutation.Pool, "map", lambda self, fn, items: outcomes)
    assert mutation.main(["--jobs", "2"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "mutations: 1/2 caught"
    assert lines[-2].startswith("wall-clock: ") and lines[-2].endswith(" s (jobs=2)")
    monkeypatch.setattr(mutation.Pool, "map", lambda self, fn, items: outcomes[:1])
    monkeypatch.setattr(mutation, "load", lambda _p: [_m("M1")])
    assert mutation.main([]) == 0


def test_evidence_fails_when_a_test_never_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_map(self: object, fn: object, items: list[object]) -> list[object]:
        if fn is evidence.run_baseline:
            return [(0, ["tests/a.py::t1", "tests/a.py::t2"], {})]
        return [(b, {"tests/a.py::t1": "boom"}) for b in items]

    written: list[object] = []
    monkeypatch.setattr(evidence, "load", lambda p: [_m("E1")] if "mutations" in str(p) else [])
    monkeypatch.setattr(evidence.Pool, "map", fake_map)
    monkeypatch.setattr(evidence, "write_evidence", lambda *a: written.append(a))
    assert evidence.main(["--phase", "9", "--jobs", "1"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert "  never failed: tests/a.py::t2" in out
    assert out[-1] == "evidence: 1/2 tests shown to fail"
    assert out[-2].startswith("wall-clock: ")
    assert len(written) == 1


# ---------------------------------------------------------------- evidence-changed selection (O5)
def test_changed_files_since_a_base_include_committed_changes(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path / "r")
    (repo / "g.py").write_text("z = 1\n")
    subprocess.run(["git", "-C", str(repo), "add", "g.py"], check=True)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "-C", str(repo), *who, "commit", "-qm", "fix"], check=True)
    assert evidence.changed_files("HEAD", repo) == {"untracked.py"}
    assert evidence.changed_files("HEAD~1", repo) == {"g.py", "untracked.py"}


def test_select_changed() -> None:
    e1 = _m("E1", file="src/a.py")
    e2 = _m("E2", file="src/b.py")
    e3 = _m("E3", file="src/c.py", tests=("tests/unit/test_c.py",))
    e4 = _m("E4", file="src/d.py")
    e5 = _m("E5", file="src/e.py")
    head = {b.id: b for b in (e1, e2, e3, e4)}  # E5 is new
    kills = {"tests/unit/test_d.py::test_x": ["E4"], "tests/unit/test_q.py::test_y": ["E2"]}
    changed = {"src/a.py", "tests/unit/test_c.py", "tests/unit/test_d.py"}
    got = [b.id for b in evidence.select_changed([e5, e4, e3, e2, e1], changed, head, kills)]
    assert got == ["E1", "E3", "E4", "E5"]
    edited = _m("E2", file="src/b.py", replace="x = 3")
    assert [b.id for b in evidence.select_changed([edited], set(), head, {})] == ["E2"]
    assert evidence.select_changed([e2], set(), head, {}) == []


def test_whole_suite_selection_alone_does_not_select() -> None:
    b = _m("E1", file="src/a.py", tests=("tests",))
    assert evidence.select_changed([b], {"tests/unit/test_z.py"}, {"E1": b}, {}) == []


def test_previous_kills_parses_the_evidence_table(tmp_path: Path) -> None:
    doc = tmp_path / "phase-9.md"
    doc.write_text(
        "| Test | Failed under |\n|---|---|\n"
        "| `tests/a.py::t1` | M01, E07 |\n| `tests/a.py::t\\|2` | **none** |\n",
        encoding="utf-8",
    )
    assert evidence.previous_kills(doc) == {"tests/a.py::t1": ["M01", "E07"], "tests/a.py::t|2": []}
    assert evidence.previous_kills(tmp_path / "absent.md") == {}


def test_evidence_messages_carry_no_run_specific_paths(tmp_path: Path) -> None:
    """ADR-0009 O3: the same failure reads the same whichever copy or pytest tmp dir it ran in."""
    copies = [
        Path(f"/private/var/folders/c_/x1/T/orthrus-breaks-{s}/w{n}")
        for s, n in (("ab", 0), ("cd", 7))
    ]
    pytest_tmp = [
        "/private/var/folders/c_/x1/T/pytest-of-u/pytest-12/",
        "/tmp/pytest-of-u/pytest-907/",  # noqa: S108 - a string to normalise, never opened
    ]
    seen = {
        evidence.normalise(f"LabelError: {c}/bench/dev/ci/labels.yaml and {t}test_a0/f.json", [c])
        for c, t in zip(copies, pytest_tmp, strict=True)
    }
    assert seen == {"LabelError: <repo>/bench/dev/ci/labels.yaml and <tmp>/test_a0/f.json"}


def test_evidence_messages_mask_run_specific_hashes() -> None:
    """ADR-0009 O3: a break that injects nondeterminism yields the same row on every run.

    The two messages are E18's first failure from two real phase-3 runs.
    """
    runs = [
        "AssertionError: assert '78196c056798...ec969579278f6' == '181e258ce5a1...317b833d963d5'",
        "AssertionError: assert '23efb408e47f...a43c04f3eed3c' == 'b329e9a15953...4dd5b4d16bd2a'",
    ]
    assert {evidence.normalise(m) for m in runs} == {
        "AssertionError: assert '<hex>...<hex>' == '<hex>...<hex>'"
    }
    kept = "assert 'deadbeef' == 'facade' and 56 == 0xff"
    assert evidence.normalise(kept) == kept


def test_evidence_messages_mask_object_addresses() -> None:
    """ADR-0009 O3: E365's first failure from the committed run and from the operator's run."""
    runs = [
        "assert [<function ru... 0x1066b0540>] == [<function ru... 0x1066b05e0>]",
        "assert [<function ru... 0x10ac5cb80>] == [<function ru... 0x10ac5cc20>]",
    ]
    assert {evidence.normalise(m) for m in runs} == {
        "assert [<function ru... 0x<addr>>] == [<function ru... 0x<addr>>]"
    }
    kept = "assert 56 == 0xff and 0x1234 != 0"
    assert evidence.normalise(kept) == kept


def test_test_tarballs_are_byte_identical_across_runs() -> None:
    """ADR-0009 O3: no clock time in a test tarball, so cache paths named by its hash repeat."""
    from tests.bench.tarballs import gz_tarball

    blob = gz_tarball({"top/a.py": b"x = 1\n"})
    # gzip header MTIME (RFC 1952). A fixed message: the clock bytes must not reach the evidence.
    assert blob[4:8] == b"\x00\x00\x00\x00", "gzip header carries a clock time"
    out = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from tests.bench.tarballs import gz_tarball; "
            "sys.stdout.buffer.write(gz_tarball({'top/a.py': b'x = 1\\n'}))",
        ],
        cwd=REPO,
        capture_output=True,
        check=True,
    ).stdout
    assert out == blob


# ---------------------------------------------------------------- declared selections (A1)
def test_breaks_run_their_declared_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, ...]] = []

    def fake_suite(
        root: Path | None = None, selection: tuple[str, ...] = ("tests",)
    ) -> tuple[int, list[str], dict[str, str]]:
        seen.append(selection)
        return 1, [], {}

    copy = _git_repo(tmp_path / "copy")
    monkeypatch.setattr(evidence, "run_suite", fake_suite)
    narrow = _m("E1", tests=("tests/unit/test_a.py", "tests/unit/test_b.py"))
    evidence.run_break(narrow, copy)
    evidence.run_break_whole(narrow, copy)
    assert seen == [("tests/unit/test_a.py", "tests/unit/test_b.py"), ("tests",)]


def test_whole_suite_flag_picks_the_cross_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    used: list[object] = []

    def fake_map(self: object, fn: object, items: list[object]) -> list[object]:
        if fn is evidence.run_baseline:
            return [(0, ["tests/a.py::t1"], {})]
        used.append(fn)
        return [(b, {"tests/a.py::t1": "boom"}) for b in items]

    written: list[tuple[object, ...]] = []
    monkeypatch.setattr(evidence, "load", lambda p: [_m("E1")] if "mutations" in str(p) else [])
    monkeypatch.setattr(evidence.Pool, "map", fake_map)
    monkeypatch.setattr(evidence, "write_evidence", lambda *a: written.append(a))
    assert evidence.main(["--phase", "9", "--jobs", "1"]) == 0
    assert evidence.main(["--phase", "9", "--jobs", "1", "--whole-suite"]) == 0
    assert used == [evidence.run_break, evidence.run_break_whole]
    assert [w[3] for w in written] == [False, True]
    assert capsys.readouterr().out.splitlines()[-1] == "evidence: 1/1 tests shown to fail"


def test_missing_declared_selection_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    gone = _m("E1", tests=("tests/unit/test_gone.py::test_x",))
    assert evidence.missing_selections([gone, _m("E2")]) == ["E1: tests/unit/test_gone.py::test_x"]
    monkeypatch.setattr(evidence, "load", lambda p: [gone] if "mutations" in str(p) else [])
    assert evidence.main(["--phase", "9", "--jobs", "1"]) == 2
    assert "missing paths" in capsys.readouterr().err


def test_a_directory_selection_is_not_missing() -> None:
    """A selection may name a test directory as well as a file (ADR-0009)."""
    assert evidence.missing_selections([_m("E1", tests=("tests/meta",))]) == []


def test_committed_selections_all_exist() -> None:
    breaks = [b for name in evidence.BREAK_FILES for b in evidence.load(REPO / name)]
    assert evidence.missing_selections(breaks) == []


def test_whole_suite_evidence_goes_to_its_own_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(evidence, "REPO", tmp_path)
    narrow = evidence.write_evidence("9", [], {"tests/a.py::t": ["E1"]})
    whole = evidence.write_evidence("9", [], {"tests/a.py::t": ["E1"]}, True)
    assert (narrow.name, whole.name) == ("phase-9.md", "phase-9-whole-suite.md")
    assert "declared in its YAML entry" in narrow.read_text(encoding="utf-8")
    assert "the whole suite was run" in whole.read_text(encoding="utf-8")
