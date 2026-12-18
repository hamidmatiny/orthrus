"""Host normalisation and endpoint matching (ADR-0032 O2, ADR-0033 O3, O4)."""

from __future__ import annotations

import functools
import re
import shutil
from pathlib import Path

import pytest

from orthrus.discover.runtime.endpoints import (
    Matcher,
    build_matcher,
    load_matcher,
    normalise_host,
    normalise_source,
)
from orthrus.errors import PolicyError
from orthrus.policy.loader import PolicySet, load_policy
from tests.conftest import REPO


@functools.cache
def policy() -> PolicySet:
    """Loaded on first use, so a broken loader fails tests, not collection."""
    return load_policy(REPO / "policy")


@functools.cache
def matcher() -> Matcher:
    return load_matcher(policy())


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("api.openai.com", "api.openai.com"),
        ("API.OpenAI.com", "api.openai.com"),
        ("api.openai.com.", "api.openai.com"),
        ("api.openai.com:443", "api.openai.com"),
        ("[api.openai.com]:443", "api.openai.com"),
        ("\u0430pi.openai.com", "xn--pi-6kc.openai.com"),  # Cyrillic a: a different A-label
        ("xn--pi-6kc.openai.com", "xn--pi-6kc.openai.com"),
    ],
)
def test_hosts_are_normalised(raw: str, expected: str) -> None:
    assert normalise_host(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "-",
        "198.51.100.7",
        "198.51.100.7:443",
        "2001:db8::1",
        "[2001:db8::1]:443",
        "a..b",
        "under_score.example.com",
    ],
)
def test_ip_literals_and_bad_names_are_not_hosts(raw: str) -> None:
    assert normalise_host(raw) is None


def test_sources_drop_brackets_and_ports_and_compress_ipv6() -> None:
    assert normalise_source("[2001:DB8:0:0::14]:50911") == "2001:db8::14"
    assert normalise_source("10.6.0.4:41234") == "10.6.0.4"
    assert normalise_source("10.6.0.4") == "10.6.0.4"


@pytest.mark.parametrize(
    ("host", "cls"),
    [
        ("api.openai.com", "llm"),
        ("bedrock-runtime.eu-west-3.amazonaws.com", "llm"),
        ("myres.openai.azure.com", "llm"),
        ("europe-west4-aiplatform.googleapis.com", "llm"),
        ("ws1.ap-southeast-1.maas.aliyuncs.com", "llm"),
        ("mcp.linear.app", "mcp"),
        ("docs.mcp.cloudflare.com", "mcp"),
    ],
)
def test_documented_hosts_and_patterns_match(host: str, cls: str) -> None:
    hit = matcher().classify(host)
    assert hit is not None and hit.endpoint_class == cls


LOOKALIKES = [
    "api.openai.com.example.net",  # provider name as a subdomain
    "openai.com.evil.example",
    "api-openai.com",  # typosquat
    "xn--pi-6kc.openai.com",  # internationalised lookalike
    "platform.openai.com",  # console, not the API
    "docs.anthropic.com",  # documentation
    "x.y.openai.azure.com",  # a pattern placeholder spans one label only
    "bedrock-runtime.amazonaws.com",  # a placeholder needs at least one character
    "mcp.linear.app.cdn.example",
    "myres.openai.azure.com.example.net",  # a pattern is anchored at the end
    "huggingface.co",  # shared host, excluded (ADR-0033 O4)
]


def test_lookalikes_and_non_api_hosts_do_not_match() -> None:
    matched = [host for host in LOOKALIKES if matcher().classify(host) is not None]
    assert matched == []


def test_a_host_listed_twice_is_refused() -> None:
    entry = {"id": "a", "class": "llm", "provider": "A", "hosts": ["x.example"]}
    with pytest.raises(ValueError, match="listed twice"):
        build_matcher([entry, {**entry, "id": "b"}])


def test_every_policy_host_is_recorded_in_adr_0001_appendix_a6() -> None:
    """ADR-0001 A.6: no policy entry for a host that the appendix does not record."""
    adr = (REPO / "docs" / "adr" / "0001-architecture.md").read_text(encoding="utf-8")
    recorded = set(re.findall(r"`([a-z0-9{}.-]+\.[a-z]{2,})`", adr))
    missing = []
    for rel in ("endpoints/llm_api.yaml", "endpoints/mcp_remote.yaml"):
        for entry in policy().get(rel).entries:
            for host in [*entry.get("hosts", []), *entry.get("patterns", [])]:
                if host not in recorded:
                    missing.append(host)
    assert missing == []


def test_an_entry_in_the_wrong_class_file_is_refused(tmp_path: Path) -> None:
    """The class comes from the file (ADR-0033 O4): the schema fails closed on a mismatch."""
    shutil.copytree(REPO / "policy", tmp_path / "policy")
    llm = tmp_path / "policy" / "endpoints" / "llm_api.yaml"
    llm.write_text(llm.read_text().replace("class: llm", "class: mcp", 1))
    with pytest.raises(PolicyError, match="llm_api"):
        load_policy(tmp_path / "policy")
