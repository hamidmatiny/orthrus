"""S2: `cutoff --apply` changes only allowlisted files inside the root (BUILD_PROMPT §9;
ADR-0030 O4). M02 inverts the membership check; M03 skips symlink resolution."""

from __future__ import annotations

import os
import unicodedata
from pathlib import Path

import pytest
from jsonschema import ValidationError

from orthrus.errors import OrthrusError, PathEscape, UsageError
from orthrus.identity.manifest import validate
from orthrus.resources import schemas_dir
from orthrus.risk.cutoff import Allowlist, allowed

CONFIG = ".cursor/mcp.json"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / ".cursor").mkdir(parents=True)
    (repo / CONFIG).write_text("{}")
    (repo / "other.json").write_text("{}")
    (tmp_path / "outside.json").write_text("{}")
    return repo


def test_an_allowlisted_file_is_allowed(root: Path) -> None:
    assert allowed(root, Allowlist((CONFIG,)), CONFIG) == (root / CONFIG).resolve()


def test_a_file_not_in_the_allowlist_is_refused(root: Path) -> None:
    with pytest.raises(UsageError, match="not in the allowlist"):
        allowed(root, Allowlist((CONFIG,)), "other.json")


def test_an_empty_allowlist_denies_everything(root: Path) -> None:
    with pytest.raises(UsageError, match="names no files"):
        allowed(root, Allowlist(()), CONFIG)


@pytest.mark.parametrize("target", ["../outside.json", "/etc/hosts", ".cursor/../../outside.json"])
def test_traversal_and_absolute_targets_are_refused(root: Path, target: str) -> None:
    with pytest.raises(PathEscape):
        allowed(root, Allowlist((CONFIG, target)), target)


def test_an_allowlist_entry_outside_the_root_matches_nothing(root: Path) -> None:
    with pytest.raises(UsageError, match="not in the allowlist"):
        allowed(root, Allowlist(("../outside.json",)), CONFIG)


def test_a_symlink_escaping_the_root_is_refused(root: Path) -> None:
    (root / "link.json").symlink_to(root.parent / "outside.json")
    with pytest.raises(PathEscape):
        allowed(root, Allowlist(("link.json",)), "link.json")


def test_a_symlinked_directory_escaping_the_root_is_refused(root: Path) -> None:
    (root.parent / "elsewhere").mkdir()
    (root.parent / "elsewhere" / "mcp.json").write_text("{}")
    (root / "dir").symlink_to(root.parent / "elsewhere")
    with pytest.raises(PathEscape):
        allowed(root, Allowlist(("dir/mcp.json",)), "dir/mcp.json")


def test_a_symlink_inside_the_root_is_not_edited_through(root: Path) -> None:
    (root / "alias.json").symlink_to(root / CONFIG)
    with pytest.raises(PathEscape, match="not a regular file"):
        allowed(root, Allowlist(("alias.json",)), "alias.json")


def test_an_allowlist_entry_that_is_a_symlink_does_not_count(root: Path) -> None:
    (root / "alias.json").symlink_to(root / CONFIG)
    with pytest.raises(UsageError, match="not in the allowlist"):
        allowed(root, Allowlist(("alias.json",)), CONFIG)


def test_case_tricks_follow_the_file_system_not_the_text(root: Path) -> None:
    """Allowed only when both names are the same file on this file system."""
    upper = ".CURSOR/MCP.JSON"
    same = (root / upper).exists() and (root / upper).samefile(root / CONFIG)
    if same:
        assert allowed(root, Allowlist((upper,)), CONFIG) == (root / CONFIG).resolve()
    else:
        with pytest.raises(UsageError):
            allowed(root, Allowlist((upper,)), CONFIG)
    # A different file whose name differs only in case is never allowed by text alone.
    with pytest.raises((UsageError, PathEscape)):
        allowed(root, Allowlist(("Other.json",)), CONFIG)


def test_unicode_normal_forms_follow_the_file_system(root: Path) -> None:
    nfc = unicodedata.normalize("NFC", "café.json")
    nfd = unicodedata.normalize("NFD", "café.json")
    (root / nfc).write_text("{}")
    same = (root / nfd).exists() and (root / nfd).samefile(root / nfc)
    if same:
        assert allowed(root, Allowlist((nfd,)), nfc) == (root / nfc).resolve()
    else:
        with pytest.raises(UsageError):
            allowed(root, Allowlist((nfd,)), nfc)


@pytest.mark.parametrize("entry", ["*.json", ".cursor/*", "mcp.json?", "[m]cp.json", "**"])
def test_wildcards_invalidate_the_allowlist(entry: str) -> None:
    with pytest.raises(UsageError, match="wildcards"):
        Allowlist.from_doc({"schema_version": "1", "files": [CONFIG, entry]})


def test_a_trailing_dot_is_a_different_name(root: Path) -> None:
    with pytest.raises((UsageError, PathEscape)):
        allowed(root, Allowlist((CONFIG + ".",)), CONFIG)


@pytest.mark.parametrize(
    "doc",
    [
        {"schema_version": "1", "files": [CONFIG], "hosts": [443]},
        {"schema_version": "1", "files": [CONFIG, CONFIG]},
        {"schema_version": "1", "files": CONFIG},
        {"schema_version": "2", "files": []},
    ],
    ids=["hosts-not-strings", "duplicates", "files-not-a-list", "version"],
)
def test_the_allowlist_schema_refuses_malformed_files(doc: dict[str, object]) -> None:
    with pytest.raises((OrthrusError, ValidationError)):
        validate(doc, schemas_dir(), "allow-v1.schema.json")


def test_a_hosts_only_allowlist_names_no_files(root: Path) -> None:
    """ADR-0034 O3: `files:` is optional in the schema, but cutoff and ingest still deny."""
    doc = {"schema_version": "1", "hosts": ["https://api.example.com"]}
    validate(doc, schemas_dir(), "allow-v1.schema.json")
    with pytest.raises(UsageError, match="names no files"):
        allowed(root, Allowlist.from_doc(doc), CONFIG)


def test_a_nul_byte_is_refused(root: Path) -> None:
    with pytest.raises(PathEscape):
        allowed(root, Allowlist((CONFIG,)), CONFIG + "\x00x")


def test_hard_links_are_the_same_file(root: Path) -> None:
    """A hard link inside the root is the allowlisted file itself, so editing it is allowed."""
    os.link(root / CONFIG, root / "hard.json")
    assert allowed(root, Allowlist((CONFIG,)), "hard.json") == (root / "hard.json").resolve()
