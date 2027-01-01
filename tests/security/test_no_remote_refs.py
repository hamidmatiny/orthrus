"""No JSON Schema validator fetches a remote ``$ref`` (ADR-0051 H2).

``jsonschema``'s default registry retrieves an unknown ``$ref`` with ``urllib.request.urlopen``.
Every validator is built by ``orthrus.safety.validators.local_validator``, whose registry refuses
every URI, so a remote reference fails validation and nothing is fetched.
"""

from __future__ import annotations

import re
import shutil
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from orthrus.discover.runtime.wellknown import load_config
from orthrus.policy.loader import load_policy
from orthrus.resources import default_policy_dir
from orthrus.safety.validators import local_validator
from tests.conftest import REPO

REMOTE = {"$ref": "https://example.invalid/remote.json"}


@pytest.fixture
def fetched(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    calls: list[Any] = []

    def record(request: Any, *args: Any, **kwargs: Any) -> Any:
        calls.append(request)
        raise OSError("no network in tests")

    monkeypatch.setattr(urllib.request, "urlopen", record)
    return calls


def test_a_remote_ref_is_never_fetched(fetched: list[Any]) -> None:
    with pytest.raises(Exception, match=r"remote\.json"):
        list(local_validator(REMOTE).iter_errors({}))
    assert fetched == []


def test_a_local_ref_still_resolves() -> None:
    schema = {"$defs": {"n": {"type": "integer"}}, "$ref": "#/$defs/n"}
    assert [e.message for e in local_validator(schema).iter_errors("x")] == [
        "'x' is not of type 'integer'"
    ]


def test_a_remote_ref_in_a_policy_card_schema_is_never_fetched(
    tmp_path: Path, fetched: list[Any]
) -> None:
    shutil.copytree(default_policy_dir(), tmp_path / "policy")
    paths = tmp_path / "policy" / "wellknown" / "paths.yaml"
    text = paths.read_text(encoding="utf-8")
    paths.write_text(
        text.replace("      type: object\n", f"      $ref: {REMOTE['$ref']}\n", 1), encoding="utf-8"
    )
    config = load_config(load_policy(tmp_path / "policy"))
    validators = [p.validator for p in config.paths if p.validator is not None]
    assert validators
    with pytest.raises(Exception, match=r"remote\.json"):
        for v in validators:
            list(v.iter_errors({}))
    assert fetched == []


CONSTRUCT = re.compile(r"\b(?:Draft\d+Validator|validator_for)\(|\bjsonschema\.validate\(")


def test_every_validator_is_built_by_the_local_helper() -> None:
    hits = []
    for top in ("src", "bench", "scripts"):
        for path in sorted((REPO / top).rglob("*.py")):
            if path.name == "validators.py" and path.parent.name == "safety":
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if CONSTRUCT.search(line.replace(".check_schema(", "")):
                    hits.append(f"{path.relative_to(REPO)}:{n}")
    assert hits == []
