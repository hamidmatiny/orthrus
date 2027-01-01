"""Official schemas vendored under ``schemas/vendor/`` and pinned by SHA-256 (ADR-0023 O5).

Every pin is checked before a schema is used; a mismatch, a missing file or an unlisted file
refuses the run (exit 2). ``$ref`` resolves only against the vendored files, registered under
their own ``$id``: nothing is ever fetched.
"""

from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft4Validator, Draft7Validator
from jsonschema.protocols import Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT4, DRAFT7

from orthrus.errors import OrthrusError
from orthrus.resources import schemas_dir
from orthrus.safety.validators import local_validator

PIN_FILE = "vendor.json"
CYCLONEDX = "bom-1.7.schema.json"
CYCLONEDX_SIBLINGS = ("spdx.schema.json", "jsf-0.82.schema.json", "cryptography-defs.schema.json")
SARIF = "sarif-schema-2.1.0.json"


class VendorSchemaError(OrthrusError):
    """A vendored schema is missing, unlisted or does not match its pin."""


def vendor_dir() -> Path:
    return schemas_dir() / "vendor"


def check_pins(directory: Path) -> dict[str, bytes]:
    """Return every pinned file's bytes after checking its SHA-256; refuse any surprise."""
    pins = json.loads((directory / PIN_FILE).read_text(encoding="utf-8"))["files"]
    listed = {p["file"] for p in pins}
    present = {p.name for p in directory.iterdir() if p.is_file() and p.name != PIN_FILE}
    if unlisted := sorted(present - listed):
        raise VendorSchemaError(f"vendored files without a pin: {unlisted}")
    out: dict[str, bytes] = {}
    for pin in pins:
        path = directory / pin["file"]
        if not path.is_file():
            raise VendorSchemaError(f"pinned vendored file missing: {pin['file']}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != pin["sha256"]:
            raise VendorSchemaError(f"vendored file does not match its SHA-256 pin: {pin['file']}")
        out[pin["file"]] = data
    return out


def _load(files: dict[str, bytes], name: str) -> dict[str, Any]:
    doc = json.loads(files[name])
    if not isinstance(doc, dict):
        raise VendorSchemaError(f"vendored schema is not an object: {name}")
    return doc


@functools.cache
def _validators(directory: Path) -> tuple[Validator, Validator]:
    files = check_pins(directory)
    cdx = _load(files, CYCLONEDX)
    registry: Registry[Any] = Registry()
    for name in (CYCLONEDX, *CYCLONEDX_SIBLINGS):
        doc = _load(files, name)
        registry = registry.with_resource(doc["$id"], Resource.from_contents(doc, DRAFT7))
    sarif = _load(files, SARIF)
    sarif_registry: Registry[Any] = Registry().with_resource(
        sarif["id"], Resource.from_contents(sarif, DRAFT4)
    )
    return (
        local_validator(cdx, Draft7Validator, registry=registry),
        local_validator(sarif, Draft4Validator, registry=sarif_registry),
    )


def _check(validator: Validator, doc: Any, what: str) -> None:
    errors = sorted(validator.iter_errors(doc), key=lambda e: [str(p) for p in e.absolute_path])
    if errors:
        loc = "/".join(str(p) for p in errors[0].absolute_path) or "(root)"
        raise OrthrusError(f"{what} fails the official schema at {loc}: {errors[0].message}")


def validate_cyclonedx(doc: Any, directory: Path | None = None) -> None:
    _check(_validators(directory or vendor_dir())[0], doc, "CycloneDX export")


def validate_sarif(doc: Any, directory: Path | None = None) -> None:
    _check(_validators(directory or vendor_dir())[1], doc, "SARIF export")
