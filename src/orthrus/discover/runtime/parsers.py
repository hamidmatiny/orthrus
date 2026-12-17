"""Runtime log parsers (BUILD_PROMPT §5.6, ADR-0032 O5, ADR-0033 O1, O2, O7).

Each parser turns lines of one format into ``Contact`` records: the line number, the time (a
``Decimal`` of epoch seconds, or None when the format has none), the client address and the
contacted name as logged. A line that does not parse is counted, never guessed at.

Formats follow the output recorded from real Squid 6.13, Zeek 9.0.2, Envoy 1.40.2 and CoreDNS
1.15.0 (``docs/log-format-evidence/2026-12-15/``).
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from orthrus.errors import LimitExceeded, OrthrusError, UsageError
from orthrus.safety.limits import Limits, load_json

FORMATS = ("squid", "envoy", "zeek", "coredns")

# ADR-0032 O5: Envoy JSON keys are named after their command operators, in lower case.
ENVOY_KEYS: Mapping[str, str] = {
    "time": "start_time",
    "source": "downstream_remote_address",
    "host": "authority",
}

_SQUID_TS = re.compile(r"^\d{1,12}(\.\d{1,6})?$")
_COREDNS = re.compile(
    r'^\[INFO\] (?P<remote>\S+) - \d+ "(?P<type>\S+) (?P<class>\S+) (?P<name>\S+) '
    r'(?P<proto>\S+) \d+ \S+ \d+" \S+ \S+ \d+ \S+$'
)


@dataclass(frozen=True)
class Contact:
    line: int
    ts: Decimal | None
    source: str
    host: str


@dataclass
class ParsedLog:
    format: str
    lines: int = 0
    lines_unparsed: int = 0
    lines_too_long: int = 0
    timestamps: bool = True
    contacts: list[Contact] = field(default_factory=list)


# ---------------------------------------------------------------- reading
def read_lines(path: Path, limits: Limits) -> Iterator[tuple[int, str | None]]:
    """Yield (line number, text) for each line; text is None for an over-long line (skipped).

    Raises LimitExceeded for a file over max_log_file_bytes or with more than max_log_lines.
    """
    size = path.stat().st_size
    if size > limits.max_log_file_bytes:
        raise LimitExceeded("max_log_file_bytes", f"{size} > {limits.max_log_file_bytes}")
    cap = limits.max_log_line_bytes
    number = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.readline(cap + 2)
            if not chunk:
                return
            too_long = False
            while not chunk.endswith(b"\n") and len(chunk) > cap:
                too_long = True
                rest = fh.readline(cap + 2)
                if not rest:
                    break
                chunk = rest
            number += 1
            if number > limits.max_log_lines:
                raise LimitExceeded("max_log_lines", f"more than {limits.max_log_lines} lines")
            body = chunk.rstrip(b"\r\n")
            if too_long or len(body) > cap:
                yield number, None
                continue
            yield number, body.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- helpers
def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation:
            return None
    return None


def _rfc3339(value: Any) -> Decimal | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.utcoffset() is None:
        return None
    whole = calendar.timegm(dt.utctimetuple())
    return Decimal(whole) + Decimal(dt.microsecond) / Decimal(1_000_000)


def _json_line(text: str, limits: Limits) -> dict[str, Any] | None:
    try:
        doc = load_json(text.encode("utf-8"), limits)
    except LimitExceeded:
        raise
    except OrthrusError:
        return None
    return doc if isinstance(doc, dict) else None


# ---------------------------------------------------------------- squid
def _squid_host(method: str, url: str) -> str | None:
    if method == "CONNECT":
        return url
    if "://" in url:
        try:
            return urlsplit(url).netloc.rsplit("@", 1)[-1] or None
        except ValueError:
            return None
    return None


def parse_squid(lines: Iterator[tuple[int, str | None]], out: ParsedLog) -> None:
    for number, text in lines:
        out.lines = number
        if text is None:
            out.lines_too_long += 1
            continue
        if not text.strip():
            continue
        f = text.split()
        if len(f) < 10 or not _SQUID_TS.match(f[0]) or "/" not in f[3]:
            out.lines_unparsed += 1
            continue
        host = _squid_host(f[5], f[6])
        if host is None:
            continue  # a well-formed line with no host (for example error:invalid-request)
        out.contacts.append(Contact(number, Decimal(f[0]), f[2], host))


# ---------------------------------------------------------------- envoy
def parse_envoy(
    lines: Iterator[tuple[int, str | None]],
    out: ParsedLog,
    limits: Limits,
    keys: Mapping[str, str] = ENVOY_KEYS,
) -> None:
    for number, text in lines:
        out.lines = number
        if text is None:
            out.lines_too_long += 1
            continue
        if not text.strip():
            continue
        doc = _json_line(text, limits)
        if doc is None:
            out.lines_unparsed += 1
            continue
        source, host = doc.get(keys["source"]), doc.get(keys["host"])
        ts = _rfc3339(doc.get(keys["time"]))
        if not isinstance(source, str) or ts is None:
            out.lines_unparsed += 1
            continue
        if isinstance(host, str):
            out.contacts.append(Contact(number, ts, source, host))


# ---------------------------------------------------------------- zeek
_ZEEK_HOST_FIELD = {"dns": "query", "http": "host", "ssl": "server_name"}


def _zeek_kind(doc: Mapping[str, Any]) -> str | None:
    if "query" in doc or "qtype_name" in doc:
        return "dns"
    if "trans_depth" in doc or "method" in doc or "status_code" in doc:
        return "http"
    if "ssl_history" in doc or "cipher" in doc or "server_name" in doc:
        return "ssl"
    return None


def parse_zeek(lines: Iterator[tuple[int, str | None]], out: ParsedLog, limits: Limits) -> None:
    sep = "\t"
    unset = "-"
    fields: list[str] | None = None
    path: str | None = None
    for number, text in lines:
        out.lines = number
        if text is None:
            out.lines_too_long += 1
            continue
        if not text.strip():
            continue
        if text.startswith("#"):
            if text.startswith("#separator "):
                sep = text[len("#separator ") :].encode("ascii", "replace").decode("unicode_escape")
                continue
            name, _, value = text[1:].partition(sep)
            if name == "unset_field":
                unset = value
            elif name == "fields":
                fields = value.split(sep)
            elif name == "path":
                path = value
            continue
        if text.startswith("{"):
            doc = _json_line(text, limits)
            if doc is None:
                out.lines_unparsed += 1
                continue
            kind = _zeek_kind(doc)
        else:
            values = text.split(sep)
            if fields is None or len(values) != len(fields):
                out.lines_unparsed += 1
                continue
            doc = {k: v for k, v in zip(fields, values, strict=True) if v != unset}
            kind = path if path in _ZEEK_HOST_FIELD else _zeek_kind(doc)
        ts = _decimal(doc.get("ts"))
        source = doc.get("id.orig_h")
        if kind is None or ts is None or not isinstance(source, str):
            out.lines_unparsed += 1
            continue
        host = doc.get(_ZEEK_HOST_FIELD[kind])
        if isinstance(host, str):
            out.contacts.append(Contact(number, ts, source, host))


# ---------------------------------------------------------------- coredns
def parse_coredns(lines: Iterator[tuple[int, str | None]], out: ParsedLog) -> None:
    out.timestamps = False
    for number, text in lines:
        out.lines = number
        if text is None:
            out.lines_too_long += 1
            continue
        if not text.strip():
            continue
        m = _COREDNS.match(text)
        if m is None:
            out.lines_unparsed += 1
            continue
        out.contacts.append(Contact(number, None, m.group("remote"), m.group("name")))


# ---------------------------------------------------------------- dispatch
def detect_format(path: Path, limits: Limits) -> str:
    """The format of a log from its first non-empty lines (ADR-0033 O2); refuse to guess."""
    for _, text in read_lines(path, limits):
        if text is None or not text.strip():
            continue
        if text.startswith("#separator"):
            return "zeek"
        if text.startswith("{"):
            doc = _json_line(text, limits)
            if doc is not None and "id.orig_h" in doc:
                return "zeek"
            if doc is not None and ENVOY_KEYS["source"] in doc:
                return "envoy"
            break
        if text.startswith("[INFO] "):
            return "coredns"
        f = text.split()
        if len(f) >= 10 and _SQUID_TS.match(f[0]) and "/" in f[3]:
            return "squid"
        break
    raise UsageError(f"{path.name}: log format not recognised; give --format")


def parse_log(path: Path, fmt: str, limits: Limits) -> ParsedLog:
    if fmt not in FORMATS:
        raise UsageError(f"unknown log format {fmt!r}; one of {', '.join(FORMATS)}")
    out = ParsedLog(format=fmt)
    lines = read_lines(path, limits)
    if fmt == "squid":
        parse_squid(lines, out)
    elif fmt == "envoy":
        parse_envoy(lines, out, limits)
    elif fmt == "zeek":
        parse_zeek(lines, out, limits)
    else:
        parse_coredns(lines, out)
    return out
