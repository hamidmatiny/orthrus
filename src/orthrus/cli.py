"""ORTHRUS command-line entry point. Exit codes: docs/cli.md.

This module and the log sidecar entry point are the only callers of ``orthrus.clock``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from orthrus import __version__
from orthrus.errors import EXIT_CLEAN, EXIT_USAGE, OrthrusError
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.resources import default_policy_dir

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
