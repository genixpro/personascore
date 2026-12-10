"""Change project dependencies through the package manager that owns each lockfile."""

from typing import Annotated, Literal

import typer

from pscore import env


def deps(
    action: Annotated[Literal["add", "remove"], typer.Argument(help="Update a dependency and its lockfile.")],
    packages: Annotated[list[str], typer.Argument(help="Package names or version requirements.")],
    *,
    part: Annotated[Literal["backend", "frontend", "cli"], typer.Option(help="Project whose manifest to update.")],
    dev: Annotated[bool, typer.Option("--dev", help="Use the development dependency group.")] = False,
) -> None:
    """Add or remove dependencies from the backend, frontend or developer CLI."""
    if any(package.startswith("-") for package in packages):
        raise typer.BadParameter("Supply package names, not package-manager options.")
    if part == "frontend":
        options = ["--save-dev"] if dev and action == "add" else []
        cmd = [*env.pnpm(), action, *options, *packages]
    else:
        cmd = ["uv", action, *(["--dev"] if dev else []), *packages]
    raise typer.Exit(env.run(cmd, cwd=env.CLI_PROJECT if part == "cli" else env.REPO_ROOT))
