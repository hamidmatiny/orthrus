"""S10: GitHub Actions pinned by full commit SHA; base images pinned by digest (§0.9)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.conftest import REPO

USES = re.compile(r"^\s*-?\s*uses:\s*['\"]?([^'\"\s#]+)['\"]?\s*(#.*)?$")
SHA_REF = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
DOCKER_REF = re.compile(r"^docker://[^@\s]+@sha256:[0-9a-f]{64}$")
VERSION_COMMENT = re.compile(r"^#\s*v?\d")
FROM = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)(?:\s+AS\s+(\S+))?", re.IGNORECASE)
COPY_FROM = re.compile(r"^\s*COPY\s+(?:--\S+\s+)*?--from=(\S+)", re.IGNORECASE)
SYNTAX = re.compile(r"^#\s*syntax\s*=\s*(\S+)", re.IGNORECASE)
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
SKIP_DIRS = {".git", ".venv", "node_modules"}


def unpinned_uses(text: str) -> list[str]:
    """Every `uses:` must be local (./), a digest-pinned docker:// ref, or owner/repo@<40 hex>
    followed by a version comment."""
    bad = []
    for line in text.splitlines():
        m = USES.match(line)
        if not m:
            continue
        ref, comment = m.group(1), (m.group(2) or "")
        if ref.startswith("./") or DOCKER_REF.match(ref):
            continue
        if not SHA_REF.match(ref) or not VERSION_COMMENT.match(comment):
            bad.append(ref)
    return bad


def unpinned_from(text: str) -> list[str]:
    """Every image a Dockerfile pulls must be digest-pinned (ADR-0036 O2): each FROM, each
    `COPY --from=` that names an image rather than an earlier stage, and a `# syntax=` frontend.
    `scratch` and earlier build stages are not pulls."""
    stages: set[str] = set()
    bad = []
    for line in text.splitlines():
        syntax = SYNTAX.match(line)
        if syntax and not DIGEST.search(syntax.group(1)):
            bad.append(syntax.group(1))
        copy = COPY_FROM.match(line)
        if copy:
            source = copy.group(1)
            if not (source.lower() in stages or source.isdigit() or DIGEST.search(source)):
                bad.append(source)
            continue
        m = FROM.match(line)
        if not m:
            continue
        image, alias = m.group(1), m.group(2)
        if not (image == "scratch" or image.lower() in stages or DIGEST.search(image)):
            bad.append(image)
        if alias:
            stages.add(alias.lower())
    return bad


def _repo_files(pattern: str) -> list[Path]:
    return sorted(p for p in REPO.rglob(pattern) if not SKIP_DIRS & set(p.relative_to(REPO).parts))


def workflow_files() -> list[Path]:
    files = sorted((REPO / ".github" / "workflows").glob("*.y*ml"))
    files += [p for p in [REPO / "action.yml", REPO / "action.yaml"] if p.exists()]
    return files


def test_repo_workflows_exist_and_are_pinned() -> None:
    files = workflow_files()
    assert files
    assert {f.name: unpinned_uses(f.read_text("utf-8")) for f in files} == {
        f.name: [] for f in files
    }


def test_fixture_workflow_is_fully_pinned() -> None:
    text = (REPO / "tests" / "fixtures" / "workflows" / "pinned.yml").read_text(encoding="utf-8")
    assert unpinned_uses(text) == []


def test_dockerfiles_are_digest_pinned() -> None:
    files = _repo_files("Dockerfile*")
    assert REPO / "tests" / "fixtures" / "Dockerfile.pinned" in files
    assert REPO / "Dockerfile" in files
    assert {f.name: unpinned_from(f.read_text("utf-8")) for f in files} == {
        f.name: [] for f in files
    }


@pytest.mark.parametrize(
    "line",
    [
        "- uses: actions/checkout@v4",
        "- uses: actions/checkout@main",
        "- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b",  # 39 hex
        "- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",  # no comment
        "  uses: 'docker://alpine:3.20'",
        "- uses: owner/repo/path@v1 # v1",
    ],
    ids=["tag-M33", "branch-M33", "39hex-M33", "no-comment-M34", "docker-tag-M35", "path-tag-M33"],
)
def test_unpinned_uses_detected(line: str) -> None:
    assert unpinned_uses(line) != []


def test_pinned_forms_accepted() -> None:
    text = "\n".join(
        [
            "- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
            "  uses: owner/repo/sub@3d3c42e5aac5ba805825da76410c181273ba90b1 # v2",
            "- uses: ./.github/actions/local",
        ]
    )
    assert unpinned_uses(text) == []


def test_from_checks() -> None:
    good = "FROM python:3.12-slim@sha256:" + "a" * 64 + " AS build\nFROM build\nFROM scratch\n"
    assert unpinned_from(good) == []
    assert unpinned_from("FROM python:3.12-slim\n") == ["python:3.12-slim"]
    assert unpinned_from("FROM --platform=linux/amd64 alpine:latest\n") == ["alpine:latest"]


def test_copy_from_and_syntax_checks() -> None:
    pinned = "@sha256:" + "b" * 64
    good = (
        f"# syntax=docker/dockerfile:1{pinned}\n"
        f"FROM python:3.12-slim{pinned} AS build\n"
        f"COPY --from=ghcr.io/astral-sh/uv:0.11.26{pinned} /uv /usr/local/bin/uv\n"
        "FROM scratch\nCOPY --from=build /opt /opt\nCOPY --from=0 /a /a\n"
        "COPY --chown=1:1 --from=build /b /b\n"
    )
    assert unpinned_from(good) == []
    assert unpinned_from("COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /uv\n") == [
        "ghcr.io/astral-sh/uv:0.11.26"
    ]
    assert unpinned_from("COPY --link --from=alpine /a /a\n") == ["alpine"]
    assert unpinned_from("# syntax=docker/dockerfile:1\nFROM scratch\n") == ["docker/dockerfile:1"]
