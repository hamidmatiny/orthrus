"""`orthrus probe wellknown`: allowlisted GETs for well-known agent cards (ADR-0034 O3, O4).

Deny by default (§0.10): only exact origins listed under ``hosts:`` in the allowlist are
requested. GET only, a fixed set of headers (no ``Authorization``, no ``Cookie``, no proxy),
a timeout, a body cap, a minimum interval between requests, and redirects followed only to
allowlisted origins. The clock is never read here: the caller injects ``sleep``.
"""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import ssl
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from orthrus.discover.runtime.endpoints import normalise_host
from orthrus.errors import LimitExceeded, OrthrusError, PolicyError, UsageError
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import Limits, load_json
from orthrus.safety.validators import local_validator

SCHEMA_VERSION = "1"
PATHS_FILE = "wellknown/paths.yaml"
PROBE_FILE = "wellknown/probe.yaml"
WILDCARDS = ("*", "?")  # a "[" must enclose an IPv6 literal, or the entry is no origin
DEFAULT_PORTS = {"http": 80, "https": 443}
REDIRECTS = frozenset({301, 302, 303, 307, 308})
ECHO_MAX = 200  # longest card name or version echoed into the output


@dataclass(frozen=True, order=True)
class Origin:
    scheme: str
    host: str  # lower-case A-label name, or canonical IP literal without brackets
    port: int

    def __str__(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        default = DEFAULT_PORTS[self.scheme] == self.port
        return f"{self.scheme}://{host}" if default else f"{self.scheme}://{host}:{self.port}"

    @property
    def host_header(self) -> str:
        return str(self).split("://", 1)[1]


def _host(raw: str) -> str | None:
    value = raw[:-1] if raw.endswith(".") else raw
    try:
        return ipaddress.ip_address(value).compressed
    except ValueError:
        return normalise_host(value) if value else None


def parse_origin(text: str) -> Origin | None:
    """``scheme://host[:port]`` with nothing else, normalised; None if it is anything else."""
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in DEFAULT_PORTS or parts.username is not None or parts.password:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment or "@" in parts.netloc:
        return None
    host = _host(parts.hostname or "")
    if host is None:
        return None
    return Origin(parts.scheme, host, port if port is not None else DEFAULT_PORTS[parts.scheme])


@dataclass(frozen=True)
class HostAllowlist:
    origins: tuple[Origin, ...]

    @classmethod
    def from_doc(cls, doc: Mapping[str, Any]) -> HostAllowlist:
        entries = [str(h) for h in doc.get("hosts", []) or []]
        if any(w in e for e in entries for w in WILDCARDS):
            raise UsageError("allowlist host entries must be exact origins: no wildcards")
        origins = []
        for entry in entries:
            origin = parse_origin(entry)
            if origin is None:
                raise UsageError(f"allowlist host entry is not an origin: {entry!r}")
            origins.append(origin)
        if not origins:
            raise UsageError("the allowlist names no hosts: deny by default, nothing was probed")
        return cls(tuple(sorted(set(origins))))

    def allows(self, origin: Origin | None) -> bool:
        return origin is not None and origin in self.origins


@dataclass(frozen=True)
class WellKnownPath:
    id: str
    path: str
    kind: str
    status: str
    validator: Draft202012Validator | None


@dataclass(frozen=True)
class ProbeConfig:
    paths: tuple[WellKnownPath, ...]
    timeout_seconds: int
    max_body_bytes: int
    min_interval_ms: int
    max_redirects: int


def load_config(policy: PolicySet) -> ProbeConfig:
    paths = []
    for entry in policy.get(PATHS_FILE).entries:
        validator = None
        if entry["kind"] == "agent_card":
            try:
                Draft202012Validator.check_schema(entry["card_schema"])
            except SchemaError as exc:
                raise PolicyError(
                    f"{PATHS_FILE}: {entry['id']}: card_schema: {exc.message}"
                ) from exc
            validator = local_validator(entry["card_schema"])
        paths.append(
            WellKnownPath(entry["id"], entry["path"], entry["kind"], entry["status"], validator)
        )
    values = {e["id"]: int(e["value"]) for e in policy.get(PROBE_FILE).entries}
    return ProbeConfig(
        paths=tuple(sorted(paths, key=lambda p: p.path)),
        timeout_seconds=values["timeout_seconds"],
        max_body_bytes=values["max_body_bytes"],
        min_interval_ms=values["min_interval_ms"],
        max_redirects=values["max_redirects"],
    )


@dataclass(frozen=True)
class Response:
    status: int
    location: str | None
    body: bytes  # at most max_body_bytes + 1 bytes


Fetch = Callable[[Origin, str, int, int, str], Response]


def http_fetch(origin: Origin, target: str, timeout: int, cap: int, agent: str) -> Response:
    """One GET with exactly three headers and no proxy; TLS verification on for https."""
    conn: http.client.HTTPConnection
    if origin.scheme == "https":
        context = ssl.create_default_context()
        conn = http.client.HTTPSConnection(
            origin.host, origin.port, timeout=timeout, context=context
        )
    else:
        conn = http.client.HTTPConnection(origin.host, origin.port, timeout=timeout)
    try:
        conn.putrequest("GET", target, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", origin.host_header)
        conn.putheader("User-Agent", agent)
        conn.putheader("Accept", "application/json")
        conn.endheaders()
        resp = conn.getresponse()
        return Response(resp.status, resp.getheader("Location"), resp.read(cap + 1))
    finally:
        conn.close()


@dataclass
class _Pacer:
    sleep: Callable[[float], None]
    interval: float
    started: bool = field(default=False)

    def before_request(self) -> None:
        if self.started:
            self.sleep(self.interval)
        self.started = True


def _echo(value: Any) -> str | None:
    if isinstance(value, str) and len(value) <= ECHO_MAX and value.isprintable():
        return value
    return None


def _classify(path: WellKnownPath, resp: Response, limits: Limits, cap: int) -> dict[str, Any]:
    if resp.status == 404:
        return {"outcome": "not_found"}
    if resp.status != 200:
        return {"outcome": "http_status"}
    if len(resp.body) > cap:
        return {"outcome": "too_large"}
    try:
        doc = load_json(resp.body, limits)
    except LimitExceeded:
        return {"outcome": "limit_exceeded"}
    except OrthrusError:
        return {"outcome": "not_json"}
    if path.validator is None:  # ai_catalog: presence only, entries not followed
        return {"outcome": "catalog_present" if isinstance(doc, dict) else "not_catalog"}
    if not path.validator.is_valid(doc):
        return {"outcome": "not_card"}
    return {
        "outcome": "card",
        "card": {
            "name": _echo(doc.get("name")),
            "version": _echo(doc.get("version")),
            "sha256": hashlib.sha256(resp.body).hexdigest(),
        },
    }


def probe_one(
    origin: Origin,
    path: WellKnownPath,
    allow: HostAllowlist,
    config: ProbeConfig,
    limits: Limits,
    pacer: _Pacer,
    fetch: Fetch,
    agent: str,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "origin": str(origin),
        "path": path.path,
        "kind": path.kind,
        "status": None,
        "redirects": 0,
        "card": None,
    }
    current, target = origin, path.path
    while True:
        pacer.before_request()
        try:
            resp = fetch(current, target, config.timeout_seconds, config.max_body_bytes, agent)
        except TimeoutError:
            return {**result, "outcome": "timeout"}
        except (OSError, http.client.HTTPException, ValueError):
            return {**result, "outcome": "error"}
        result["status"] = resp.status
        if resp.status not in REDIRECTS or resp.location is None:
            return {**result, **_classify(path, resp, limits, config.max_body_bytes)}
        url = urljoin(f"{current}{target}", resp.location)
        nxt = parse_origin(f"{urlsplit(url).scheme}://{urlsplit(url).netloc}")
        if not allow.allows(nxt):
            return {**result, "outcome": "redirect_off_allowlist"}
        if result["redirects"] >= config.max_redirects:
            return {**result, "outcome": "too_many_redirects"}
        assert nxt is not None
        parts = urlsplit(url)
        current = nxt
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        result["redirects"] += 1


def probe(
    allow: HostAllowlist,
    config: ProbeConfig,
    limits: Limits,
    *,
    sleep: Callable[[float], None],
    experimental: bool,
    tool_version: str,
    policy_versions: Mapping[str, str],
    fetch: Fetch = http_fetch,
) -> dict[str, Any]:
    pacer = _Pacer(sleep, config.min_interval_ms / 1000)
    paths: Sequence[WellKnownPath] = [
        p for p in config.paths if p.status == "stable" or experimental
    ]
    results = [
        probe_one(origin, path, allow, config, limits, pacer, fetch, f"orthrus/{tool_version}")
        for origin in allow.origins
        for path in paths
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": tool_version,
        "policy_versions": dict(sorted(policy_versions.items())),
        "experimental": experimental,
        "results": sorted(results, key=lambda r: (r["origin"], r["path"])),
    }
