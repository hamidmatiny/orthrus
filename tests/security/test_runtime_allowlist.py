"""S2: `runtime ingest` reads only allowlisted logs inside the root (BUILD_PROMPT §9, ADR-0033 O6).

The check is the cut-off allowlist check (ADR-0030 O4); M13 skips it in the ingest command."""

from __future__ import annotations

from pathlib import Path

import pytest

from orthrus import cli
from orthrus.errors import EXIT_LIMIT, EXIT_USAGE

LINE = (
    "1796115601.120    812 10.0.1.15 TCP_TUNNEL/200 4821 CONNECT api.openai.com:443 - "
    "HIER_DIRECT/198.51.100.10 -\n"
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    logs = tmp_path / "logs"
    (logs / "squid").mkdir(parents=True)
    (logs / "squid" / "a.log").write_text(LINE * 2)
    (logs / "squid" / "b.log").write_text(LINE * 2)
    (tmp_path / "outside.log").write_text(LINE * 2)
    return tmp_path


def ingest(root: Path, files: str, *logs: str) -> int:
    (root / "allow.yaml").write_text(f'schema_version: "1"\nfiles: {files}\n')
    return cli.main(
        [
            "runtime",
            "ingest",
            "--root",
            str(root / "logs"),
            "--allow",
            str(root / "allow.yaml"),
            "--out",
            str(root / "out.json"),
            *logs,
        ]
    )


def test_an_allowlisted_log_is_read(root: Path) -> None:
    assert ingest(root, "[squid/a.log]", "squid/a.log") == 1


def test_a_log_not_in_the_allowlist_is_refused(root: Path) -> None:
    assert ingest(root, "[squid/a.log]", "squid/b.log") == EXIT_USAGE
    assert not (root / "out.json").exists()


def test_an_empty_allowlist_denies_everything(root: Path) -> None:
    assert ingest(root, "[]", "squid/a.log") == EXIT_USAGE


def test_one_unlisted_log_refuses_the_whole_run(root: Path) -> None:
    assert ingest(root, "[squid/a.log]", "squid/a.log", "squid/b.log") == EXIT_USAGE
    assert not (root / "out.json").exists()


def test_parent_references_are_refused(root: Path) -> None:
    assert ingest(root, "[../outside.log]", "../outside.log") == EXIT_LIMIT


def test_absolute_paths_are_refused(root: Path) -> None:
    target = str(root / "outside.log")
    assert ingest(root, f"['{target}']", target) == EXIT_LIMIT


def test_a_symlink_escaping_the_root_is_refused(root: Path) -> None:
    (root / "logs" / "squid" / "link.log").symlink_to(root / "outside.log")
    assert ingest(root, "[squid/link.log]", "squid/link.log") == EXIT_LIMIT


def test_a_symlink_inside_the_root_is_refused_too(root: Path) -> None:
    (root / "logs" / "squid" / "link.log").symlink_to(root / "logs" / "squid" / "a.log")
    assert ingest(root, "[squid/link.log]", "squid/link.log") in (EXIT_USAGE, EXIT_LIMIT)


def test_wildcards_in_the_allowlist_are_refused(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ingest(root, "['squid/*.log']", "squid/a.log") == EXIT_USAGE
    assert "wildcards" in capsys.readouterr().err
