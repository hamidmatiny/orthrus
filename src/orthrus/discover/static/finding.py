"""A static detector's output, before it becomes an inventory Agent (ADR-0010 O6).

Never holds a secret value: credentials are names plus an ``inline_secret_present`` flag.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CredentialRef:
    ref: str
    ref_kind: str  # env | ci_secret | k8s_secret | file | other
    inline_secret_present: bool = False


@dataclass(frozen=True)
class ToolRef:
    name: str
    source: str  # mcp_server | function | builtin
    # ADR-0029 O4: (class, evidence) pairs, filled by orthrus.risk.classify at scan time.
    permissions: tuple[tuple[str, str], ...] = ()
    # MCP entries only: package names from command/args (matching only, never output: S1), and
    # whether the server is reached over HTTP.
    packages: tuple[str, ...] = ()
    remote: bool = False


@dataclass(frozen=True)
class StaticFinding:
    kind: str  # framework_agent | mcp_server_config | ci_agent | k8s_workload | managed_cloud_agent
    file: str
    line_start: int
    line_end: int
    anchor: str  # the anchor line's text, stripped, at most 120 characters
    declared_name: str
    framework: str | None = None
    provider: str = "unknown"
    model_id: str = "unknown"
    tools: tuple[ToolRef, ...] = ()
    credentials: tuple[CredentialRef, ...] = ()
    autonomy: str = "interactive"  # interactive | triggered | continuous
    enabled: bool | None = None  # MCP entries only
    signature: str = ""  # policy entry id that produced the finding
    notes: tuple[str, ...] = field(
        default_factory=tuple
    )  # e.g. ci permissions, k8s service account
    # ADR-0025 O4: SHA-256 of the masked configuration fragment. Structured detectors set it where
    # they build the finding, so the fragment (which can hold secrets) never leaves them; the scan
    # fills it from the source span for code kinds.
    config_sha256: str = ""
    # ADR-0029 O5: approval gates found, as "<signature id>:<tool or *>".
    gates: tuple[str, ...] = ()


def anchor_text(lines: list[str], line: int, token: str) -> str:
    """The anchor: the line's text up to and including ``token``, never past it (S1).

    A value written after the matched token on the same line (an inline API key, an env value,
    a header) can never reach the output. A prefix that holds a string literal is dropped too,
    leaving the token alone. If the token is not on the line, the token itself.
    """
    text = lines[line - 1] if 0 < line <= len(lines) else ""
    at = text.find(token) if token else -1
    if at < 0 or any(q in text[:at] for q in _QUOTES):
        return token.strip()[:120]
    return text[: at + len(token)].strip()[-120:]


_QUOTES = ('"', "'", "`")
