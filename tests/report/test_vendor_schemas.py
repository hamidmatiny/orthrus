"""Vendored official schemas: pinned by SHA-256, complete, and resolved offline (ADR-0023 O5)."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from orthrus.errors import OrthrusError
from orthrus.report import schemas
from orthrus.report.schemas import VendorSchemaError, check_pins
from tests.conftest import REPO

VENDOR = REPO / "schemas" / "vendor"


def _copy(tmp_path: Path) -> Path:
    dest = tmp_path / "vendor"
    shutil.copytree(VENDOR, dest)
    return dest


def test_every_committed_file_matches_its_pin_and_is_listed() -> None:
    pins = json.loads((VENDOR / "vendor.json").read_text(encoding="utf-8"))["files"]
    on_disk = sorted(p.name for p in VENDOR.iterdir() if p.name != "vendor.json")
    assert sorted(p["file"] for p in pins) == on_disk
    for pin in pins:
        assert hashlib.sha256((VENDOR / pin["file"]).read_bytes()).hexdigest() == pin["sha256"]
        assert pin["url"].startswith("https://") and pin["accessed"] and pin["licence"]
    assert set(check_pins(VENDOR)) == set(on_disk)


def test_a_changed_byte_is_refused(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    p = d / schemas.SARIF
    p.write_bytes(p.read_bytes().replace(b'"2.1.0"', b'"2.1.1"', 1))
    with pytest.raises(VendorSchemaError, match="does not match its SHA-256 pin"):
        check_pins(d)
    with pytest.raises(VendorSchemaError):
        schemas.validate_sarif({}, d)


def test_an_unlisted_or_missing_file_is_refused(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    (d / "extra.schema.json").write_text("{}", encoding="utf-8")
    with pytest.raises(VendorSchemaError, match="without a pin"):
        check_pins(d)
    (d / "extra.schema.json").unlink()
    (d / schemas.CYCLONEDX).unlink()
    with pytest.raises(VendorSchemaError, match="missing"):
        check_pins(d)


def test_refusal_is_a_usage_exit() -> None:
    assert VendorSchemaError("x").exit_code == 2


def test_sibling_refs_resolve_from_vendored_files_only() -> None:
    # A licence id is checked through spdx.schema.json, a sibling $ref: valid and invalid ids.
    def bom(lic: str) -> dict[str, object]:
        return {
            "bomFormat": "CycloneDX",
            "specVersion": "1.7",
            "components": [
                {"type": "library", "name": "x", "licenses": [{"license": {"id": lic}}]}
            ],
        }

    schemas.validate_cyclonedx(bom("Apache-2.0"))
    with pytest.raises(OrthrusError, match="official schema"):
        schemas.validate_cyclonedx(bom("Not-A-Licence-Id"))
