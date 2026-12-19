"""ORTHRUS command-line entry point. Exit codes: docs/cli.md.

This module and the log sidecar entry point are the only callers of ``orthrus.clock``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

import typer

from orthrus import __version__
from orthrus.errors import (
    EXIT_CLEAN,
    EXIT_FINDINGS,
    EXIT_LIMIT,
    EXIT_USAGE,
    OrthrusError,
    ParseError,
    UsageError,
)
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.resources import default_policy_dir

_DATE = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$")

app = typer.Typer(
    add_completion=False,
    help="Discover, verify, log and cut off AI agents. "
    "Aligned with H.R. 10362 (119th), as introduced.",
)


def _load(policy: Path | None) -> PolicySet:
    return load_policy(policy if policy is not None else default_policy_dir())


def version_text(policy: PolicySet) -> str:
    lines = [f"orthrus {__version__}"]
    lines += [f"policy {path} {ver}" for path, ver in policy.versions().items()]
    return "\n".join(lines)


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    version: Annotated[
        bool, typer.Option("--version", help="Print the version and policy versions, then exit.")
    ] = False,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    if version:
        typer.echo(version_text(_load(policy)))
        raise typer.Exit(EXIT_CLEAN)
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit(EXIT_USAGE)


@app.command()
def scan(
    path: Annotated[Path, typer.Argument(help="Directory to scan (read only).")],
    out: Annotated[
        Path, typer.Option("--out", help="Output directory for inventory.json.")
    ] = Path(),
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
    as_of: Annotated[
        str | None, typer.Option("--as-of", help="Inventory date YYYY-MM-DD (default: today, UTC).")
    ] = None,
    repo: Annotated[
        str, typer.Option("--repo", help="Repository name used in agent IDs (ADR-0010 O6).")
    ] = "local",
    continue_on_limit: Annotated[
        bool,
        typer.Option(
            "--continue-on-limit",
            help="Skip a file that hits a parse limit; still write the inventory; exit 3 "
            "(ADR-0011).",
        ),
    ] = False,
    formats: Annotated[
        str,
        typer.Option(
            "--format",
            help="Comma-separated outputs: json, cdx, sarif, html, md (ADR-0023, ADR-0024).",
        ),
    ] = "json",
    sarif_threshold: Annotated[
        str,
        typer.Option(
            "--sarif-threshold",
            help="Lowest risk band reported in SARIF: low, medium, high, critical. "
            "Unscored agents are always reported (ADR-0023 O4).",
        ),
    ] = "low",
    fail_on: Annotated[
        str | None,
        typer.Option(
            "--fail-on",
            help="Exit 1 when any agent's risk band is at or above this band (ADR-0029 O7).",
        ),
    ] = None,
) -> None:
    """Static discovery: write a schema-valid, deterministic inventory and reports."""
    from orthrus import clock
    from orthrus.discover.static.scan import build_inventory, validate_inventory
    from orthrus.discover.static.scan import scan as run_scan
    from orthrus.report.outputs import parse_formats, render_outputs
    from orthrus.resources import schemas_dir

    if not path.is_dir():
        raise UsageError(f"not a directory: {path}")
    if as_of is None:
        as_of = clock.today_utc().isoformat()
    elif not _DATE.match(as_of):
        raise UsageError("--as-of must be YYYY-MM-DD")
    wanted = parse_formats(formats)
    _band(fail_on)
    policy_set = _load(policy)
    result = run_scan(path, policy_set, continue_on_limit=continue_on_limit)
    inventory = build_inventory(result, policy_set, repo, as_of)
    doc = inventory.to_dict()
    validate_inventory(doc, schemas_dir() / "inventory-v1.schema.json")
    rendered = render_outputs(doc, wanted, sarif_threshold)  # all validated before any write
    out.mkdir(parents=True, exist_ok=True)
    for name, data in rendered:
        (out / name).write_bytes(data)
    typer.echo(f"agents: {len(inventory.agents)}; files skipped: {len(result.skipped)}")
    if result.limit_skipped:
        # ADR-0011: the inventory is incomplete, so the run still ends with the limit exit code.
        typer.echo(
            f"orthrus: {result.limit_skipped} file(s) skipped by safety limits; "
            "inventory written but incomplete",
            err=True,
        )
        raise typer.Exit(EXIT_LIMIT)
    if fail_on is not None and _over(doc["agents"], fail_on):
        raise typer.Exit(EXIT_FINDINGS)


_BANDS = ("low", "medium", "high", "critical")


def _band(value: str | None) -> None:
    if value is not None and value not in _BANDS:
        raise UsageError(f"unknown risk band {value!r}: use one of {', '.join(_BANDS)}")


def _over(agents: list[dict[str, Any]], threshold: str) -> int:
    return sum(
        1
        for a in agents
        if a["risk"] and _BANDS.index(a["risk"]["band"]) >= _BANDS.index(threshold)
    )


@app.command("diff")
def diff_cmd(
    old: Annotated[Path, typer.Argument(help="The earlier inventory.json.")],
    new: Annotated[Path, typer.Argument(help="The later inventory.json.")],
    fmt: Annotated[
        str, typer.Option("--format", help="json (canonical, the default) or md.")
    ] = "json",
    out: Annotated[
        Path | None, typer.Option("--out", help="Write here instead of standard output.")
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Added, removed and changed agents, and permission changes (ADR-0024)."""
    from orthrus.report.diff import diff, diff_bytes, read_inventory, render_diff_markdown
    from orthrus.report.outputs import validate_diff
    from orthrus.resources import schemas_dir

    if fmt not in ("json", "md"):
        raise UsageError("--format must be json or md")
    limits = _load(policy).limits()
    schema = schemas_dir() / "inventory-v1.schema.json"
    d = diff(read_inventory(old, limits, schema), read_inventory(new, limits, schema))
    validate_diff(d)
    data = diff_bytes(d) + b"\n" if fmt == "json" else render_diff_markdown(d).encode("utf-8")
    if out is None:
        typer.echo(data.decode("utf-8"), nl=False)
    else:
        out.write_bytes(data)


manifest_app = typer.Typer(
    help="Signed agent manifests: keygen, init, sign, verify (ADR-0025).", no_args_is_help=True
)
app.add_typer(manifest_app, name="manifest")


def _as_of(as_of: str | None) -> str:
    from orthrus import clock

    if as_of is None:
        return clock.today_utc().isoformat()
    if not _DATE.match(as_of):
        raise UsageError("--as-of must be YYYY-MM-DD")
    return as_of


@manifest_app.command("keygen")
def manifest_keygen(
    private: Annotated[
        Path,
        typer.Option(
            "--private",
            help="Where to create the private key (PEM, mode 0600). Never inside a git work tree.",
        ),
    ],
    trust_out: Annotated[
        Path, typer.Option("--trust-out", help="Where to write the trust file with the public key.")
    ],
    name: Annotated[
        str, typer.Option("--name", help="A label for the key in the trust file.")
    ] = "orthrus",
    not_before: Annotated[
        str, typer.Option("--not-before", help="First valid day, YYYY-MM-DD (default: today, UTC).")
    ] = "",
    not_after: Annotated[str, typer.Option("--not-after", help="Last valid day, YYYY-MM-DD.")] = "",
    passphrase_env: Annotated[
        str | None,
        typer.Option(
            "--passphrase-env",
            help="Encrypt the key with the passphrase in this environment variable.",
        ),
    ] = None,
) -> None:
    """Create a local Ed25519 key pair (ADR-0025 O5)."""
    from orthrus.identity.keys import keygen

    start = _as_of(not_before or None)
    if not not_after or not _DATE.match(not_after):
        raise UsageError("--not-after YYYY-MM-DD is required")
    kid = keygen(private, trust_out, name, start, not_after, passphrase_env)
    typer.echo(f"key: {kid}")


@manifest_app.command("init")
def manifest_init(
    path: Annotated[Path, typer.Argument(help="Directory to scan (read only).")],
    out: Annotated[Path, typer.Option("--out", help="Directory for the unsigned manifests.")],
    agent: Annotated[str | None, typer.Option("--agent", help="Only this agent ID.")] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
    as_of: Annotated[
        str | None, typer.Option("--as-of", help="Date YYYY-MM-DD (default: today, UTC).")
    ] = None,
    repo: Annotated[
        str, typer.Option("--repo", help="Repository name used in agent IDs (ADR-0010 O6).")
    ] = "local",
) -> None:
    """Write one unsigned manifest per agent, pre-filled from a scan; edit, then sign."""
    from orthrus.discover.static.scan import scan as run_scan
    from orthrus.identity.manifest import (
        file_name,
        manifest_bytes,
        manifest_of,
        observed_agents,
        validate,
    )
    from orthrus.resources import schemas_dir

    if not path.is_dir():
        raise UsageError(f"not a directory: {path}")
    day = _as_of(as_of)
    policy_set = _load(policy)
    agents = observed_agents(run_scan(path, policy_set), policy_set, repo, day)
    if agent is not None:
        if agent not in agents:
            raise UsageError(f"no agent {agent} in {path}")
        agents = {agent: agents[agent]}
    rendered = []
    for aid in sorted(agents):
        m = manifest_of(agents[aid])
        validate(m, schemas_dir(), "manifest-v1.schema.json")
        rendered.append((file_name(aid), manifest_bytes(m)))
    out.mkdir(parents=True, exist_ok=True)
    for fname, data in rendered:
        (out / fname).write_bytes(data)
    typer.echo(f"manifests: {len(rendered)}")


@manifest_app.command("sign")
def manifest_sign(
    manifest: Annotated[Path, typer.Argument(help="An unsigned manifest (JSON).")],
    key: Annotated[Path, typer.Option("--key", help="The Ed25519 private key (PEM).")],
    out: Annotated[Path, typer.Option("--out", help="Where to write the DSSE envelope.")],
    passphrase_env: Annotated[
        str | None,
        typer.Option("--passphrase-env", help="Environment variable holding the key's passphrase."),
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Validate a manifest and sign it into a DSSE envelope (ADR-0025 O2)."""
    from orthrus.identity.envelope import sign
    from orthrus.identity.keys import load_private
    from orthrus.identity.manifest import read_json_file, validate
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir

    doc = read_json_file(manifest, _load(policy).limits())
    validate(doc, schemas_dir(), "manifest-v1.schema.json")
    envelope = sign(doc, load_private(key, passphrase_env))
    out.write_bytes(canonicalize(envelope) + b"\n")
    typer.echo(f"signed: {doc['agent_id']}")


@manifest_app.command("verify")
def manifest_verify(
    envelope: Annotated[Path, typer.Argument(help="A signed manifest (DSSE envelope).")],
    trust: Annotated[
        Path, typer.Option("--trust", help="Trust file listing the keys allowed to sign.")
    ],
    path: Annotated[
        Path, typer.Option("--path", help="Directory to re-scan for what is deployed now.")
    ],
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
    as_of: Annotated[
        str | None,
        typer.Option("--as-of", help="Date for key validity, YYYY-MM-DD (default: today, UTC)."),
    ] = None,
    repo: Annotated[
        str, typer.Option("--repo", help="Repository name used in agent IDs (ADR-0010 O6).")
    ] = "local",
    out: Annotated[
        Path | None, typer.Option("--out", help="Write the result here instead of standard output.")
    ] = None,
) -> None:
    """Check the signature and compare the manifest with a fresh scan; exit 1 on any failure."""
    from orthrus.discover.static.scan import scan as run_scan
    from orthrus.identity.keys import parse_trust
    from orthrus.identity.manifest import observed_agents, read_json_file, validate, verify
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir

    if not path.is_dir():
        raise UsageError(f"not a directory: {path}")
    day = _as_of(as_of)
    policy_set = _load(policy)
    limits = policy_set.limits()
    trust_doc = read_json_file(trust, limits)
    validate(trust_doc, schemas_dir(), "trust-v1.schema.json")
    trusted = parse_trust(trust_doc)
    try:
        env: object = read_json_file(envelope, limits)
    except ParseError:
        env = None  # not JSON at all: reported as envelope_invalid, like any other bad envelope
    agents = observed_agents(run_scan(path, policy_set), policy_set, repo, day)
    result = verify(env, trusted, agents, day, policy_set.versions(), schemas_dir(), limits)
    data = canonicalize(result) + b"\n"
    if out is None:
        typer.echo(data.decode("utf-8"), nl=False)
    else:
        out.write_bytes(data)
    typer.echo(
        f"{result['result']}: {result['agent_id'] or '-'}"
        + (f" ({', '.join(result['codes'])})" if result["codes"] else ""),
        err=True,
    )
    if result["result"] != "verified":
        raise typer.Exit(EXIT_FINDINGS)


log_app = typer.Typer(
    help="Tamper-evident log: init, append, checkpoint, verify, export (ADR-0028).",
    no_args_is_help=True,
)
app.add_typer(log_app, name="log")

_KEY = typer.Option("--key", help="Checkpoint private key (PEM) from `orthrus manifest keygen`.")
_PASS = typer.Option("--passphrase-env", help="Environment variable holding the key passphrase.")


def _trust(trust: Path, policy_set: PolicySet) -> dict[str, object]:
    from orthrus.identity.manifest import read_json_file, validate
    from orthrus.resources import schemas_dir

    doc = read_json_file(trust, policy_set.limits())
    validate(doc, schemas_dir(), "trust-v1.schema.json")
    return dict(doc)


@log_app.command("init")
def log_init(
    directory: Annotated[Path, typer.Argument(help="New, empty log directory.")],
    log_id: Annotated[
        str, typer.Option("--log-id", help="The log's ID, e.g. example.org/agents (signed).")
    ],
) -> None:
    """Create an empty log."""
    from orthrus.tlog.log import init_log

    init_log(directory, log_id)
    typer.echo(f"log: {log_id}", err=True)


@log_app.command("append")
def log_append(
    directory: Annotated[Path, typer.Argument(help="Log directory.")],
    key: Annotated[Path | None, _KEY] = None,
    passphrase_env: Annotated[str | None, _PASS] = None,
    every: Annotated[
        int, typer.Option("--every", help="With --key, checkpoint every N entries (0: off).")
    ] = 0,
    every_seconds: Annotated[
        int, typer.Option("--every-seconds", help="With --key, checkpoint every T seconds.")
    ] = 0,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """The sidecar: read JSON Lines records (agent_id, action, target, attrs) from standard
    input and append them, stamping each with the current UTC time."""
    import sys

    from orthrus import clock
    from orthrus.identity.keys import load_private
    from orthrus.safety.limits import check_log_line, load_json
    from orthrus.tlog.log import append

    if every < 0 or every_seconds < 0:
        raise UsageError("--every and --every-seconds must not be negative")
    limits = _load(policy).limits()
    signer = load_private(key, passphrase_env) if key is not None else None

    def records() -> Iterator[Any]:
        for raw in sys.stdin.buffer:
            line = raw.rstrip(b"\r\n")
            if line.strip():
                check_log_line(line, limits)
                yield load_json(line, limits)

    done = append(directory, records(), clock.now_utc, limits, signer, every, every_seconds)
    typer.echo(f"appended {done.entries}; checkpoints {done.checkpoints}", err=True)


@log_app.command("checkpoint")
def log_checkpoint(
    directory: Annotated[Path, typer.Argument(help="Log directory.")],
    key: Annotated[Path, _KEY],
    passphrase_env: Annotated[str | None, _PASS] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Sign the log's current head."""
    from orthrus import clock
    from orthrus.identity.keys import load_private
    from orthrus.tlog.log import checkpoint

    n = checkpoint(
        directory, load_private(key, passphrase_env), clock.now_utc, _load(policy).limits()
    )
    typer.echo(f"checkpoint at {n}", err=True)


@log_app.command("verify")
def log_verify(
    directory: Annotated[Path, typer.Argument(help="Log directory or export.")],
    trust: Annotated[Path, typer.Option("--trust", help="Trust file listing the checkpoint keys.")],
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", help="Write the result here instead of standard output.")
    ] = None,
) -> None:
    """Recompute the chain and check every checkpoint; exit 1 on the first failure found."""
    from orthrus.report.canonical_json import canonicalize
    from orthrus.tlog.log import verify_directory

    policy_set = _load(policy)
    result = verify_directory(directory, _trust(trust, policy_set), policy_set.limits())
    data = canonicalize(result) + b"\n"
    if out is None:
        typer.echo(data.decode("utf-8"), nl=False)
    else:
        out.write_bytes(data)
    failure = result["failure"]
    typer.echo(
        f"{result['result']}"
        + (f": {failure['class']} at {failure['index']}" if failure else "")
        + f" (verified through {result['verified_through']})",
        err=True,
    )
    if failure:
        raise typer.Exit(EXIT_FINDINGS)


@log_app.command("export")
def log_export(
    directory: Annotated[Path, typer.Argument(help="Log directory.")],
    out: Annotated[Path, typer.Option("--out", help="New, empty export directory.")],
    trust: Annotated[
        Path, typer.Option("--trust", help="Trust file holding the checkpoint public keys.")
    ],
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Write a portable copy: entries, checkpoints and the public keys that signed them."""
    from orthrus.tlog.log import export

    policy_set = _load(policy)
    keys = export(directory, out, _trust(trust, policy_set), policy_set.limits())
    typer.echo(f"exported with {keys} key(s)", err=True)


def _inventory(path: Path, policy_set: PolicySet) -> dict[str, Any]:
    from orthrus.report.diff import read_inventory
    from orthrus.resources import schemas_dir

    return dict(
        read_inventory(path, policy_set.limits(), schemas_dir() / "inventory-v1.schema.json")
    )


def _agent(doc: dict[str, Any], agent: str) -> dict[str, Any]:
    found = [a for a in doc["agents"] if a["id"] == agent]
    if not found:
        raise UsageError(f"no agent with ID {agent!r} in the inventory")
    return dict(found[0])


def _emit(data: bytes, out: Path | None) -> None:
    if out is None:
        typer.echo(data.decode("utf-8"), nl=False)
    else:
        out.write_bytes(data)


@app.command("risk")
def risk_cmd(
    inventory: Annotated[Path, typer.Argument(help="An inventory.json from `orthrus scan`.")],
    as_of: Annotated[
        str | None, typer.Option("--as-of", help="Date stamped on the report, YYYY-MM-DD.")
    ] = None,
    fail_on: Annotated[
        str | None,
        typer.Option("--fail-on", help="Exit 1 when any agent is at or above this band."),
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", help="Write the report here instead of standard output.")
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Rescore an inventory with the current weights and explain each factor (ADR-0029)."""
    from orthrus.identity.manifest import validate
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir
    from orthrus.risk.report import at_or_above, risk_report
    from orthrus.risk.score import Weights

    _band(fail_on)
    day = _as_of(as_of)
    policy_set = _load(policy)
    doc = _inventory(inventory, policy_set)
    report = risk_report(doc, Weights.from_policy(policy_set), policy_set.versions(), day)
    validate(report, schemas_dir(), "risk-v1.schema.json")
    _emit(canonicalize(report) + b"\n", out)
    over = at_or_above(report, fail_on) if fail_on else 0
    typer.echo(
        f"agents: {len(report['agents'])}"
        + (f"; at or above {fail_on}: {over}" if fail_on else ""),
        err=True,
    )
    if over:
        raise typer.Exit(EXIT_FINDINGS)


@app.command("playbook")
def playbook_cmd(
    inventory: Annotated[Path, typer.Argument(help="An inventory.json from `orthrus scan`.")],
    agent: Annotated[str, typer.Option("--agent", help="The agent's ID.")],
    fmt: Annotated[str, typer.Option("--format", help="json or md.")] = "md",
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Write the playbook here instead of standard output."),
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """A revocation playbook for one agent; ORTHRUS never runs its commands (ADR-0030)."""
    from orthrus.identity.manifest import validate
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir
    from orthrus.risk.playbook import build, render_markdown

    if fmt not in ("md", "json"):
        raise UsageError("--format must be json or md")
    policy_set = _load(policy)
    record = _agent(_inventory(inventory, policy_set), agent)
    book = build(record, policy_set, policy_set.versions())
    validate(book, schemas_dir(), "playbook-v1.schema.json")
    data = canonicalize(book) + b"\n" if fmt == "json" else render_markdown(book).encode("utf-8")
    _emit(data, out)


@app.command("cutoff")
def cutoff_cmd(
    inventory: Annotated[Path, typer.Argument(help="An inventory.json from `orthrus scan`.")],
    agent: Annotated[str, typer.Option("--agent", help="The agent's ID.")],
    root: Annotated[Path, typer.Option("--root", help="The directory that was scanned.")],
    plan: Annotated[
        bool, typer.Option("--plan", help="Print the actions; change nothing.")
    ] = False,
    apply: Annotated[
        bool, typer.Option("--apply", help="Disable allowlisted MCP entries.")
    ] = False,
    revert: Annotated[bool, typer.Option("--revert", help="Undo the last apply.")] = False,
    allow: Annotated[
        Path | None,
        typer.Option("--allow", help="Allowlist (orthrus.allow.yaml); required to change files."),
    ] = None,
    log: Annotated[
        Path | None,
        typer.Option("--log", help="Tamper-evident log directory; required to change files."),
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", help="Directory for backups; required to change files.")
    ] = None,
    key: Annotated[Path | None, _KEY] = None,
    passphrase_env: Annotated[str | None, _PASS] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Cut an agent off: --plan prints, --apply and --revert edit allowlisted MCP entries only."""
    from orthrus.discover.static.mcp import load_clients

    if [plan, apply, revert].count(True) != 1:
        raise UsageError("give exactly one of --plan, --apply, --revert")
    policy_set = _load(policy)
    limits = policy_set.limits()
    record = _agent(_inventory(inventory, policy_set), agent)
    entries = (
        sorted({(loc["file"], record["name"]) for loc in record["locations"] if "file" in loc})
        if record["kind"] == "mcp_server_config"
        else []
    )
    if plan:
        _cutoff_plan(record, entries, root, load_clients(policy_set), limits)
        return
    if allow is None:
        raise UsageError("no allowlist given (--allow): deny by default, nothing changed")
    if log is None or out is None:
        raise UsageError("--apply and --revert need --log and --out")
    _cutoff_change(
        record, entries, root, (allow, log, out), key, passphrase_env, revert, policy_set
    )


def _cutoff_plan(
    record: dict[str, Any],
    entries: list[tuple[str, str]],
    root: Path,
    specs: Any,
    limits: Any,
) -> None:
    from orthrus.risk.cutoff import plan_edit, sha256
    from orthrus.safety.paths import resolve_within

    typer.echo(f"cutoff plan for {record['id']} ({record['kind']})")
    if not entries:
        typer.echo("  no local file edits: see `orthrus playbook` for the actions to take by hand")
    for file, server in entries:
        edit = plan_edit(resolve_within(root, file), file, server, specs, limits)
        verb = {"set_disabled": "disable", "remove_entry": "remove", "none": "already cut off:"}[
            edit.operation
        ]
        change = (
            ""
            if edit.operation == "none"
            else f" (file {sha256(edit.before)[:12]} -> {sha256(edit.after)[:12]}; formatting and"
            " comments are rewritten, the backup keeps the original bytes)"
        )
        typer.echo(f"  {file}: {verb} MCP server entry {server!r}{change}")


def _cutoff_change(
    record: dict[str, Any],
    entries: list[tuple[str, str]],
    root: Path,
    paths: tuple[Path, Path, Path],
    key: Path | None,
    passphrase_env: str | None,
    revert: bool,
    policy_set: PolicySet,
) -> None:
    from orthrus import clock
    from orthrus.discover.static.mcp import load_clients
    from orthrus.identity.keys import load_private
    from orthrus.identity.manifest import validate
    from orthrus.resources import schemas_dir
    from orthrus.risk.cutoff import (
        Allowlist,
        Edit,
        allowed,
        backup,
        last_apply,
        log_record,
        plan_edit,
        read_backup,
        sha256,
        write_atomic,
    )
    from orthrus.safety.limits import load_yaml
    from orthrus.tlog.log import ENTRIES, append, lines

    allow, log, out = paths
    limits = policy_set.limits()
    allow_doc = load_yaml(allow.read_bytes(), limits)
    validate(allow_doc, schemas_dir(), "allow-v1.schema.json")
    allowlist = Allowlist.from_doc(allow_doc)
    signer = load_private(key, passphrase_env) if key is not None else None
    specs = load_clients(policy_set)
    if not entries:
        raise UsageError(
            "this agent has no MCP entry that cut-off can change; see `orthrus playbook`"
        )
    records = []
    for file, server in entries:
        target = allowed(root, allowlist, file)
        if revert:
            last = last_apply(list(lines(log / ENTRIES, limits)), file, limits)
            if last is None:
                raise UsageError(f"{file}: no cutoff_apply in the log to revert")
            current = target.read_bytes()
            if sha256(current) != last["attrs"]["after_sha256"]:
                raise UsageError(f"{file}: changed since the cut-off; refusing to revert")
            original = read_backup(out, last["attrs"]["before_sha256"])
            if current != original:
                write_atomic(target, original)
            edit = Edit(file, server, "restore", current, original)
            records.append(log_record(record["id"], edit, "cutoff_revert", original))
            typer.echo(f"{file}: restored")
            continue
        edit = plan_edit(target, file, server, specs, limits)
        if edit.operation != "none":
            backup(out, edit.before)
            write_atomic(target, edit.after)
        records.append(log_record(record["id"], edit, "cutoff_apply", edit.after))
        typer.echo(
            f"{file}: "
            + ("already cut off" if edit.operation == "none" else f"{server!r} {edit.operation}")
        )
    append(log, records, clock.now_utc, limits, signer, every=1 if signer else 0)


runtime_app = typer.Typer(
    help="Runtime discovery from allowlisted logs (ADR-0033).", no_args_is_help=True
)
app.add_typer(runtime_app, name="runtime")


@runtime_app.command("ingest")
def runtime_ingest(
    logs: Annotated[list[str], typer.Argument(help="Log files, relative to --root.")],
    root: Annotated[Path, typer.Option("--root", help="The directory the log paths are under.")],
    allow: Annotated[
        Path | None,
        typer.Option("--allow", help="Allowlist (orthrus.allow.yaml) naming every log file."),
    ] = None,
    log_format: Annotated[
        str | None,
        typer.Option("--format", help="squid, envoy, zeek or coredns (default: detect)."),
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", help="Write runtime.json here (default: stdout).")
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Parse allowlisted logs and report sources with repeated LLM or MCP API contacts (K6)."""
    from orthrus.discover.runtime.ingest import LogInput, ingest
    from orthrus.identity.manifest import validate
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir
    from orthrus.risk.cutoff import Allowlist, allowed
    from orthrus.safety.limits import load_yaml

    if allow is None:
        raise UsageError("no allowlist given (--allow): deny by default, no log was read")
    policy_set = _load(policy)
    limits = policy_set.limits()
    allow_doc = load_yaml(allow.read_bytes(), limits)
    validate(allow_doc, schemas_dir(), "allow-v1.schema.json")
    allowlist = Allowlist.from_doc(allow_doc)
    items = [
        LogInput(rel.replace("\\", "/"), allowed(root, allowlist, rel), log_format) for rel in logs
    ]
    doc = ingest(items, policy_set, __version__)
    validate(doc, schemas_dir(), "runtime-v1.schema.json")
    _emit(canonicalize(doc) + b"\n", out)
    raise typer.Exit(EXIT_FINDINGS if doc["findings"] else EXIT_CLEAN)


@app.command("reconcile")
def reconcile_cmd(
    inventory: Annotated[Path, typer.Argument(help="An inventory.json from `orthrus scan`.")],
    runtime: Annotated[Path, typer.Argument(help="A runtime.json from `orthrus runtime ingest`.")],
    source_map: Annotated[
        Path | None,
        typer.Option("--map", help="Source map (YAML) linking client addresses to agent IDs."),
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", help="Write reconcile.json here (default: stdout).")
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Split agents into matched, static-only and shadow: runtime traffic, no inventory record."""
    import hashlib

    from orthrus.discover.runtime.reconcile import agent_ids, build_map, reconcile
    from orthrus.identity.manifest import read_json_file, validate
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir
    from orthrus.safety.limits import check_file_size, load_yaml

    policy_set = _load(policy)
    limits = policy_set.limits()
    inv = _inventory(inventory, policy_set)
    run = read_json_file(runtime, limits)
    validate(run, schemas_dir(), "runtime-v1.schema.json")
    map_doc = None
    if source_map is not None:
        if not source_map.is_file():
            raise UsageError(f"not a file: {source_map}")
        check_file_size(source_map.stat().st_size, limits)
        map_doc = load_yaml(source_map.read_bytes(), limits)
        validate(map_doc, schemas_dir(), "reconcile-map-v1.schema.json")

    def digest(path: Path | None) -> str | None:
        return None if path is None else hashlib.sha256(path.read_bytes()).hexdigest()

    doc = reconcile(
        inv,
        run,
        build_map(map_doc, agent_ids(inv)),
        inputs={
            "inventory_sha256": digest(inventory),
            "runtime_sha256": digest(runtime),
            "map_sha256": digest(source_map),
        },
        policy_versions=policy_set.versions(),
        tool_version=__version__,
    )
    validate(doc, schemas_dir(), "reconcile-v1.schema.json")
    _emit(canonicalize(doc) + b"\n", out)
    raise typer.Exit(EXIT_FINDINGS if doc["shadow"] else EXIT_CLEAN)


probe_app = typer.Typer(
    help="Allowlisted network probes, GET only (ADR-0034).", no_args_is_help=True
)
app.add_typer(probe_app, name="probe")


@probe_app.command("wellknown")
def probe_wellknown(
    allow: Annotated[
        Path | None,
        typer.Option("--allow", help="Allowlist (orthrus.allow.yaml) naming every origin."),
    ] = None,
    experimental: Annotated[
        bool,
        typer.Option(
            "--experimental", help="Also probe paths whose policy status is experimental."
        ),
    ] = False,
    out: Annotated[
        Path | None, typer.Option("--out", help="Write probe.json here (default: stdout).")
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """GET well-known agent-card paths on allowlisted origins only; report schema-valid cards."""
    from orthrus import clock
    from orthrus.discover.runtime.wellknown import HostAllowlist, load_config, probe
    from orthrus.identity.manifest import validate
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir
    from orthrus.safety.limits import check_file_size, load_yaml

    if allow is None:
        raise UsageError("no allowlist given (--allow): deny by default, nothing was probed")
    policy_set = _load(policy)
    limits = policy_set.limits()
    if not allow.is_file():
        raise UsageError(f"not a file: {allow}")
    check_file_size(allow.stat().st_size, limits)
    allow_doc = load_yaml(allow.read_bytes(), limits)
    validate(allow_doc, schemas_dir(), "allow-v1.schema.json")
    hosts = HostAllowlist.from_doc(allow_doc)
    doc = probe(
        hosts,
        load_config(policy_set),
        limits,
        sleep=clock.sleep,
        experimental=experimental,
        tool_version=__version__,
        policy_versions=policy_set.versions(),
    )
    validate(doc, schemas_dir(), "probe-v1.schema.json")
    _emit(canonicalize(doc) + b"\n", out)
    raise typer.Exit(
        EXIT_FINDINGS if any(r["outcome"] == "card" for r in doc["results"]) else EXIT_CLEAN
    )


incident_app = typer.Typer(
    help="Incident rules over the tamper-evident log, and the 48-hour report aid (ADR-0035).",
    no_args_is_help=True,
)
app.add_typer(incident_app, name="incident")

_INC_AS_OF = typer.Option(
    "--as-of", help="Required. Entries before this day (00:00 UTC) are the baseline."
)
_INC_TRUST = typer.Option("--trust", help="Trust file listing the log's checkpoint keys.")
_INC_MANIFESTS = typer.Option(
    "--manifests", help="Directory of signed manifests (DSSE envelopes, *.json) for rule I1."
)
_INC_MANIFEST_TRUST = typer.Option(
    "--manifest-trust", help="Trust file listing the keys allowed to sign manifests."
)
_INC_EXPECT = typer.Option(
    "--expect", help="Expectations file (YAML): approved tools and credentials per agent."
)


def _incident(
    log: Path,
    as_of: str,
    window_hours: int | None,
    trust: Path,
    manifests: Path | None,
    manifest_trust: Path | None,
    expect: Path | None,
    policy: Path | None,
) -> dict[str, Any]:
    import hashlib

    from orthrus.identity.keys import parse_trust
    from orthrus.incident.scan import incident_doc, load_expectations, load_manifests, start_of
    from orthrus.report.canonical_json import canonicalize
    from orthrus.resources import schemas_dir

    as_of = _as_of(as_of)  # the format; required here, so never None
    try:
        start_of(as_of)
    except ValueError:
        raise UsageError("--as-of is not a calendar date") from None
    if not log.is_dir():
        raise UsageError(f"not a directory: {log}")
    if (manifests is None) != (manifest_trust is None):
        raise UsageError("--manifests and --manifest-trust go together")
    policy_set = _load(policy)
    limits = policy_set.limits()
    trust_doc = _trust(trust, policy_set)
    loaded = None
    if manifests is not None and manifest_trust is not None:
        m_doc = _trust(manifest_trust, policy_set)
        loaded = load_manifests(
            manifests,
            parse_trust(m_doc),
            hashlib.sha256(canonicalize(m_doc)).hexdigest(),
            as_of,
            schemas_dir(),
            limits,
        )
    return incident_doc(
        log,
        parse_trust(trust_doc),
        hashlib.sha256(canonicalize(trust_doc)).hexdigest(),
        as_of,
        window_hours,
        policy_set,
        loaded,
        None if expect is None else load_expectations(expect, schemas_dir(), limits),
        __version__,
        schemas_dir(),
    )


def _incident_exit(doc: dict[str, Any]) -> None:
    v = doc["verification"]
    typer.echo(
        f"findings: {len(doc['findings'])}; log {v['result']}"
        + f" (verified through {v['verified_through']})"
        + (
            f"; rules not run: {', '.join(n['rule'] for n in doc['not_run'])}"
            if doc["not_run"]
            else ""
        ),
        err=True,
    )
    if doc["findings"] or v["failure"] is not None:
        raise typer.Exit(EXIT_FINDINGS)


@incident_app.command("scan")
def incident_scan(
    log: Annotated[Path, typer.Argument(help="Log directory or export (ADR-0028).")],
    as_of: Annotated[str, _INC_AS_OF],
    trust: Annotated[Path, _INC_TRUST],
    manifests: Annotated[Path | None, _INC_MANIFESTS] = None,
    manifest_trust: Annotated[Path | None, _INC_MANIFEST_TRUST] = None,
    expect: Annotated[Path | None, _INC_EXPECT] = None,
    out: Annotated[
        Path | None, typer.Option("--out", help="Write incident.json here (default: stdout).")
    ] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Run the incident rules over every entry from --as-of on; exit 1 on any finding."""
    from orthrus.report.canonical_json import canonicalize

    doc = _incident(log, as_of, None, trust, manifests, manifest_trust, expect, policy)
    _emit(canonicalize(doc) + b"\n", out)
    _incident_exit(doc)


@incident_app.command("report")
def incident_report(
    log: Annotated[Path, typer.Argument(help="Log directory or export (ADR-0028).")],
    as_of: Annotated[str, _INC_AS_OF],
    trust: Annotated[Path, _INC_TRUST],
    out: Annotated[Path, typer.Option("--out", help="Directory for incident-report.json and .md.")],
    window: Annotated[
        str, typer.Option("--window", help="Hours from --as-of, as <n>h (1h to 720h).")
    ] = "48h",
    manifests: Annotated[Path | None, _INC_MANIFESTS] = None,
    manifest_trust: Annotated[Path | None, _INC_MANIFEST_TRUST] = None,
    expect: Annotated[Path | None, _INC_EXPECT] = None,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy directory (default: bundled policy).")
    ] = None,
) -> None:
    """Package the window's findings as JSON and Markdown: an aid, not a filing (ADR-0035 O5)."""
    from orthrus.incident.markdown import render
    from orthrus.incident.scan import parse_window
    from orthrus.report.canonical_json import canonicalize

    hours = parse_window(window)
    doc = _incident(log, as_of, hours, trust, manifests, manifest_trust, expect, policy)
    out.mkdir(parents=True, exist_ok=True)
    (out / "incident-report.json").write_bytes(canonicalize(doc) + b"\n")
    (out / "incident-report.md").write_text(render(doc), encoding="utf-8")
    _incident_exit(doc)


def main(argv: list[str] | None = None) -> int:
    command = typer.main.get_command(app)
    try:
        result = command.main(args=argv, prog_name="orthrus", standalone_mode=False)
    except typer.Exit as exc:
        return int(exc.exit_code)
    except typer.Abort:
        typer.echo("orthrus: aborted", err=True)
        return EXIT_USAGE
    except typer.TyperException as exc:  # usage errors from the CLI parser
        show = getattr(exc, "show", None)
        if callable(show):
            show()
        else:
            typer.echo(f"orthrus: error: {exc}", err=True)
        return EXIT_USAGE
    except OrthrusError as exc:
        typer.echo(f"orthrus: error: {exc}", err=True)
        return exc.exit_code
    return result if isinstance(result, int) else EXIT_CLEAN


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
