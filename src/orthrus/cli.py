"""ORTHRUS command-line entry point. Exit codes: docs/cli.md.

This module and the log sidecar entry point are the only callers of ``orthrus.clock``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

import typer

from orthrus import __version__
from orthrus.errors import EXIT_CLEAN, EXIT_LIMIT, EXIT_USAGE, OrthrusError, UsageError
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
