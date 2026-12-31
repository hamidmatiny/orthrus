"""K2 MCP client configuration detector (ADR-0010 O4).

Secret values are never kept: an env/header value only sets ``inline_secret_present`` when it is
a literal rather than a reference. Names of referenced variables are kept.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from orthrus.discover.static.finding import CredentialRef, StaticFinding, ToolRef, anchor_text
from orthrus.errors import ParseError
from orthrus.identity.fragments import digest
from orthrus.policy.loader import PolicySet
from orthrus.risk.classify import package_names
from orthrus.safety.limits import Limits, check_file_size, load_json

_REF = re.compile(
    r"\$\{(?:env:)?([A-Za-z_][A-Za-z0-9_]*)(?::-[^}]*)?\}|\$([A-Za-z_][A-Za-z0-9_]*)|%([A-Za-z_][A-Za-z0-9_]*)%"
)
_INPUT_REF = re.compile(r"\$\{input:[^}]+\}")


@dataclass(frozen=True)
class ClientSpec:
    id: str
    framework: str
    path: str
    format: str
    servers_key: str
    disabled_field: str | None = None
    disabled_value: bool | None = None

    def matches(self, relpath: str) -> bool:
        return relpath == self.path or relpath.endswith("/" + self.path)


def load_clients(policy: PolicySet) -> tuple[ClientSpec, ...]:
    return tuple(
        ClientSpec(
            id=e["id"],
            framework=e["framework"],
            path=e["path"],
            format=e["format"],
            servers_key=e["servers_key"],
            disabled_field=e.get("disabled_field"),
            disabled_value=e.get("disabled_value"),
        )
        for e in policy.get("surfaces/mcp_clients.yaml").entries
    )


# ---------------------------------------------------------------- JSONC with key positions
def strip_jsonc(text: str) -> str:
    """Blank out // and /* */ comments and trailing commas, keeping every newline and offset."""
    out = list(text)
    i, n = 0, len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
            continue
        elif c == ",":
            j = i + 1
            while j < n and out[j] in " \t\r\n":
                j += 1
            if j < n and out[j] in "}]":
                out[i] = " "
        i += 1
    return "".join(out)


def key_lines(text: str) -> dict[tuple[str, ...], int]:
    """Map each object key path (e.g. ("mcpServers", "github")) to its 1-based line."""
    lines: dict[tuple[str, ...], int] = {}
    stack: list[list[Any]] = []  # [type, current key]
    i, n, line = 0, len(text), 1
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
        elif c == '"':
            j, start_line = i + 1, line
            buf = []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    buf.append(text[j : j + 2])
                    j += 2
                    continue
                if text[j] == "\n":
                    line += 1
                buf.append(text[j])
                j += 1
            k = j + 1
            while k < n and text[k] in " \t\r\n":
                k += 1
            if stack and stack[-1][0] == "{" and k < n and text[k] == ":":
                try:
                    import json

                    key = json.loads('"' + "".join(buf) + '"')
                except ValueError:
                    key = "".join(buf)
                stack[-1][1] = key
                path = tuple(str(s[1]) for s in stack if s[0] == "{" and s[1] is not None)
                lines.setdefault(path, start_line)
            i = j
        elif c in "{[":
            stack.append([c, None])
        elif c in "}]" and stack:
            stack.pop()
        i += 1
    return lines


# ---------------------------------------------------------------- server records
def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def referenced_names(value: Any) -> set[str]:
    names: set[str] = set()
    for s in _strings(value):
        for m in _REF.finditer(s):
            names.add(next(g for g in m.groups() if g))
    return names


def is_reference(value: Any) -> bool:
    """True if a string value is wholly a variable/input reference (or empty)."""
    if not isinstance(value, str):
        return True
    rest = _INPUT_REF.sub("", _REF.sub("", value)).strip()
    return rest == "" or rest.lower() in ("bearer", "token")


def credentials_of(server: Mapping[str, Any]) -> tuple[CredentialRef, ...]:
    creds: dict[str, CredentialRef] = {}
    env = server.get("env")
    if isinstance(env, Mapping):
        for name, value in env.items():
            literal = not is_reference(value)
            creds[str(name)] = CredentialRef(str(name), "env", literal)
    for name in server.get("env_vars", []) if isinstance(server.get("env_vars"), list) else []:
        if isinstance(name, str):
            creds.setdefault(name, CredentialRef(name, "env"))
    bearer = server.get("bearer_token_env_var")
    if isinstance(bearer, str):
        creds.setdefault(bearer, CredentialRef(bearer, "env"))
    env_headers = server.get("env_http_headers")
    if isinstance(env_headers, Mapping):
        for value in env_headers.values():
            if isinstance(value, str):
                creds.setdefault(value, CredentialRef(value, "env"))
    for name in sorted(referenced_names({k: v for k, v in server.items() if k != "env"})):
        creds.setdefault(name, CredentialRef(name, "env"))
    headers = server.get("headers") or server.get("http_headers")
    if isinstance(headers, Mapping):
        for hname, value in headers.items():
            if not is_reference(value):
                ref = f"header.{hname}"
                creds[ref] = CredentialRef(ref, "other", True)
    return tuple(creds[k] for k in sorted(creds))


def _args(server: Mapping[str, Any]) -> list[object]:
    args = server.get("args")
    return list(args) if isinstance(args, list) else []


def transport_note(server: Mapping[str, Any]) -> str:
    url = server.get("url") or server.get("httpUrl") or server.get("serverUrl")
    if isinstance(url, str):
        host = re.sub(r"^[a-z]+://", "", url).split("/", 1)[0].split("@")[-1]
        return f"transport: {server.get('type', 'http')} {host}"
    cmd = server.get("command")
    return f"transport: stdio {cmd}" if isinstance(cmd, str) else "transport: unknown"


def _servers(
    spec: ClientSpec, text: str, limits: Limits
) -> tuple[Mapping[str, Any], dict[str, int]]:
    if spec.format == "toml":
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise ParseError(f"invalid TOML: {exc}") from exc
        servers = data.get(spec.servers_key)
        lines: dict[str, int] = {}
        src = text.split("\n")
        if isinstance(servers, Mapping):
            for name in servers:
                pat = re.compile(
                    rf'^\s*\[\s*{re.escape(spec.servers_key)}\s*\.\s*("?){re.escape(str(name))}\1\s*\]'
                    rf'|^\s*("?){re.escape(str(name))}\2\s*=\s*\{{'
                )
                lines[str(name)] = next((i + 1 for i, ln in enumerate(src) if pat.search(ln)), 1)
        return (servers if isinstance(servers, Mapping) else {}), lines
    stripped = strip_jsonc(text)
    data = load_json(stripped.encode("utf-8"), limits)
    servers = data.get(spec.servers_key) if isinstance(data, Mapping) else None
    kl = key_lines(stripped)
    lines = {str(name): kl.get((spec.servers_key, str(name)), 1) for name in (servers or {})}
    return (servers if isinstance(servers, Mapping) else {}), lines


def server_token(spec: ClientSpec, name: str, src: list[str], line: int) -> str:
    """The verbatim key token for a server on its line: '"name"' (JSON) or the TOML header."""
    text = src[line - 1] if 0 < line <= len(src) else ""
    if spec.format == "toml":
        m = re.search(r"\[[^\]]*\]|\S+\s*=", text)
        return m.group(0) if m else name
    return f'"{name}"' if f'"{name}"' in text else name


def detect_mcp(
    relpath: str,
    data: bytes,
    specs: Sequence[ClientSpec],
    limits: Limits,
    *,
    cred: Callable[[str], bool],
) -> list[StaticFinding]:
    spec = next((s for s in specs if s.matches(relpath)), None)
    if spec is None:
        return []
    return detect_mcp_as(relpath, data, spec, limits, cred=cred)


def detect_mcp_as(
    relpath: str,
    data: bytes,
    spec: ClientSpec,
    limits: Limits,
    *,
    cred: Callable[[str], bool],
) -> list[StaticFinding]:
    """Server entries of ``data`` read as ``spec``'s config, wherever the file sits (ADR-0046)."""
    check_file_size(len(data), limits)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ParseError("config is not valid UTF-8") from exc
    servers, lines = _servers(spec, text, limits)
    src = text.split("\n")
    out = []
    for name in sorted(servers):
        server = servers[name]
        if not isinstance(server, Mapping):
            continue
        enabled = True
        if (
            spec.disabled_field is not None
            and server.get(spec.disabled_field) == spec.disabled_value
        ):
            enabled = False
        line = lines.get(str(name), 1)
        out.append(
            StaticFinding(
                kind="mcp_server_config",
                file=relpath,
                line_start=line,
                line_end=line,
                anchor=anchor_text(src, line, server_token(spec, str(name), src, line)),
                declared_name=str(name),
                framework=spec.framework,
                tools=(
                    ToolRef(
                        str(name),
                        "mcp_server",
                        packages=package_names([server.get("command"), *_args(server)]),
                        remote=isinstance(
                            server.get("url") or server.get("httpUrl") or server.get("serverUrl"),
                            str,
                        ),
                    ),
                ),
                credentials=credentials_of(server),
                enabled=enabled,
                signature=spec.id,
                notes=(transport_note(server),) + (() if enabled else ("disabled in config",)),
                config_sha256=digest("mcp_server_config", server, cred),
            )
        )
    return out
