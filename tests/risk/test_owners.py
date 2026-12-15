"""CODEOWNERS resolution, per GitHub's documented rules (ADR-0029 O6)."""

from __future__ import annotations

from pathlib import Path

import pytest

from orthrus.discover.static.scan import build_inventory, scan
from orthrus.risk.owners import LOCATIONS, owners_of, parse
from tests.risk.helpers import policy

RULES = """
# comment
*                     @acme/everyone
*.py                  @acme/python  # trailing comment
/agents/              @acme/agents
docs/**               docs@example.com
**/mcp.json           @acme/devex
/agents/legacy/
!/agents/keep.py      @nobody
/agents/[ab].py       @nobody
/agents/x.py          not-an-owner
"""


@pytest.mark.parametrize(
    ("path", "owners"),
    [
        ("README.md", ("@acme/everyone",)),
        ("src/app.py", ("@acme/python",)),  # unanchored: any depth
        ("agents/bot.py", ("@acme/agents",)),  # the last match wins
        ("agents/legacy/old.py", ()),  # a matching pattern with no owners: no owner
        ("agents/keep.py", ("@acme/agents",)),  # `!` is unsupported: the line is skipped
        ("agents/a.py", ("@acme/agents",)),  # `[ ]` is unsupported: the line is skipped
        ("agents/x.py", ("@acme/agents",)),  # an invalid owner: the line is skipped
        ("docs/guide/setup.md", ("docs@example.com",)),
        ("tools/.cursor/mcp.json", ("@acme/devex",)),
        ("other/agents/bot.py", ("@acme/python",)),  # /agents/ is anchored at the root
    ],
)
def test_last_matching_pattern_wins(path: str, owners: tuple[str, ...]) -> None:
    assert owners_of(parse(RULES), path) == owners


def test_star_does_not_cross_directories_but_double_star_does() -> None:
    rules = parse("/src/*.py @a\n/lib/**/x.py @b\n")
    assert owners_of(rules, "src/a.py") == ("@a",)
    assert owners_of(rules, "src/deep/a.py") == ()
    assert owners_of(rules, "lib/x.py") == ("@b",)
    assert owners_of(rules, "lib/a/b/x.py") == ("@b",)


def _repo(tmp: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (tmp / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp / name).write_text(text)
    return tmp


MCP = (
    '{"mcpServers": {"fs": {"command": "npx", '
    '"args": ["@modelcontextprotocol/server-filesystem"]}}}'
)


def test_github_uses_the_first_location_found(tmp_path: Path) -> None:
    assert LOCATIONS == (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")
    root = _repo(
        tmp_path,
        {
            ".cursor/mcp.json": MCP,
            "CODEOWNERS": "* @root\n",
            "docs/CODEOWNERS": "* @docs\n",
            ".github/CODEOWNERS": "* @github\n",
        },
    )
    inv = build_inventory(scan(root, policy()), policy(), "r", "2026-12-14").to_dict()
    assert [a["owner"] for a in inv["agents"]] == [{"value": "@github", "source": "codeowners"}]
    (root / ".github" / "CODEOWNERS").unlink()
    inv = build_inventory(scan(root, policy()), policy(), "r", "2026-12-14").to_dict()
    assert [a["owner"]["value"] for a in inv["agents"]] == ["@root"]


def test_no_codeowners_means_no_owner_and_a_higher_score(tmp_path: Path) -> None:
    root = _repo(tmp_path, {".cursor/mcp.json": MCP})
    unowned = build_inventory(scan(root, policy()), policy(), "r", "2026-12-14").to_dict()[
        "agents"
    ][0]
    (root / "CODEOWNERS").write_text("* @acme/a @acme/b\n")
    owned = build_inventory(scan(root, policy()), policy(), "r", "2026-12-14").to_dict()["agents"][
        0
    ]
    assert unowned["owner"] == {"value": "unresolved", "source": "none"}
    assert owned["owner"] == {"value": "@acme/a @acme/b", "source": "codeowners"}
    assert float(owned["risk"]["score"]) < float(unowned["risk"]["score"])
