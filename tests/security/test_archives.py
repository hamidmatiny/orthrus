"""S5 archive limits and S2 archive path checks (BUILD_PROMPT §0.8, ADR-0005)."""

from __future__ import annotations

import io
import stat
import tarfile
import zipfile
from pathlib import Path

import pytest

from orthrus.errors import LimitExceeded, ParseError, PathEscape
from orthrus.safety.archives import safe_extract
from tests.conftest import small

ROOMY = small(max_file_bytes=10**7, max_total_bytes=10**8, max_file_count=100)


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def _tar(path: Path, members: list[tarfile.TarInfo], data: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as tf:
        for info in members:
            payload = data.get(info.name)
            if payload is not None:
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
            else:
                tf.addfile(info)
    return path


def test_normal_zip_extracts_sorted(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "ok.zip", {"b/two.txt": b"2" * 50, "a.txt": b"1" * 50})
    out = tmp_path / "out"
    assert safe_extract(archive, out, ROOMY) == ["a.txt", "b/two.txt"]
    assert (out / "b" / "two.txt").read_bytes() == b"2" * 50


@pytest.mark.parametrize("name", ["../evil.txt", "a/../../evil.txt", "..\\evil.txt"])
def test_zip_slip_rejected(tmp_path: Path, name: str) -> None:
    archive = _zip(tmp_path / "slip.zip", {name: b"x"})
    with pytest.raises(PathEscape):
        safe_extract(archive, tmp_path / "out", ROOMY)
    assert not (tmp_path / "evil.txt").exists()


def test_zip_absolute_member_rejected(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "abs.zip", {"/etc/evil": b"x"})
    with pytest.raises(PathEscape):
        safe_extract(archive, tmp_path / "out", ROOMY)


def test_zip_symlink_member_rejected(tmp_path: Path) -> None:
    path = tmp_path / "link.zip"
    with zipfile.ZipFile(path, "w") as zf:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "../../etc/passwd")
    with pytest.raises(PathEscape):
        safe_extract(path, tmp_path / "out", ROOMY)


def test_tar_symlink_escaping_rejected(tmp_path: Path) -> None:
    link = tarfile.TarInfo("dir/link")
    link.type = tarfile.SYMTYPE
    link.linkname = "../../outside"
    archive = _tar(tmp_path / "t.tar.gz", [link], {})
    with pytest.raises(PathEscape):
        safe_extract(archive, tmp_path / "out", ROOMY)


def test_tar_absolute_link_rejected(tmp_path: Path) -> None:
    link = tarfile.TarInfo("link")
    link.type = tarfile.SYMTYPE
    link.linkname = "/etc/passwd"
    archive = _tar(tmp_path / "t.tar.gz", [link], {})
    with pytest.raises(PathEscape):
        safe_extract(archive, tmp_path / "out", ROOMY)


def test_tar_internal_symlink_is_skipped_not_extracted(tmp_path: Path) -> None:
    f = tarfile.TarInfo("dir/real.txt")
    link = tarfile.TarInfo("dir/sub/link")
    link.type = tarfile.SYMTYPE
    link.linkname = "../real.txt"
    archive = _tar(tmp_path / "t.tar.gz", [f, link], {"dir/real.txt": b"r" * 40})
    out = tmp_path / "out"
    assert safe_extract(archive, out, ROOMY) == ["dir/real.txt"]
    assert not (out / "dir" / "sub" / "link").exists()


def test_tar_traversal_member_rejected(tmp_path: Path) -> None:
    f = tarfile.TarInfo("../evil.txt")
    archive = _tar(tmp_path / "t.tar.gz", [f], {"../evil.txt": b"x"})
    with pytest.raises(PathEscape):
        safe_extract(archive, tmp_path / "out", ROOMY)


def test_zip_bomb_refused_by_ratio(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "bomb.zip", {"zeros": b"\0" * 2_000_000})
    assert archive.stat().st_size * 100 < 2_000_000  # it really is > 100x
    with pytest.raises(LimitExceeded) as exc:
        safe_extract(archive, tmp_path / "out", ROOMY)
    assert exc.value.limit_id == "max_decompression_ratio"


def test_total_bytes_limit_applies_to_extraction(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "big.zip", {"a": b"\0" * 6000})
    limits = small(max_total_bytes=5000, max_decompression_ratio=10**6, max_file_bytes=10**6)
    with pytest.raises(LimitExceeded) as exc:
        safe_extract(archive, tmp_path / "out", limits)
    assert exc.value.limit_id == "max_total_bytes"


def test_member_count_limit(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "many.zip", {f"f{i}": b"x" for i in range(4)})
    with pytest.raises(LimitExceeded) as exc:
        safe_extract(archive, tmp_path / "out", small(max_file_count=3))
    assert exc.value.limit_id == "max_file_count"


def _nested(tmp_path: Path, levels: int) -> Path:
    data = b"payload " * 10
    name = "leaf.txt"
    for level in range(levels):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(name, data)
        data, name = buf.getvalue(), f"level{level}.zip"
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_nesting_at_limit_extracts(tmp_path: Path) -> None:
    archive = _nested(tmp_path, 2)  # outer zip holding a zip holding leaf.txt
    out = tmp_path / "out"
    assert safe_extract(archive, out, small(max_archive_nesting=2, max_file_bytes=10**6)) == [
        "level0.zip",
        "level0.zip.d/leaf.txt",
    ]


def test_nesting_past_limit_refused(tmp_path: Path) -> None:
    archive = _nested(tmp_path, 3)
    with pytest.raises(LimitExceeded) as exc:
        safe_extract(archive, tmp_path / "out", small(max_archive_nesting=2, max_file_bytes=10**6))
    assert exc.value.limit_id == "max_archive_nesting"


def test_not_an_archive(tmp_path: Path) -> None:
    junk = tmp_path / "junk.zip"
    junk.write_bytes(b"not an archive")
    with pytest.raises(ParseError):
        safe_extract(junk, tmp_path / "out", ROOMY)
