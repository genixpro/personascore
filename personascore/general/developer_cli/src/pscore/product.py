"""Hand product commands to the backend environment while preserving the caller's working directory."""

from pathlib import Path

import typer

from pscore import env, remote, remote_session
from pscore.remote_catalog import GROUP_HELP, LOCAL_ACTIONS, SHARED


def register(app: typer.Typer) -> None:
    """Expose product groups through the same executable as developer commands."""
    remote.register(app)
    for name, help_text in GROUP_HELP.items():
        app.command(
            name,
            help=help_text,
            add_help_option=False,
            context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
        )(_dispatch)


def _dispatch(context: typer.Context) -> None:
    """Pass the original arguments through to the backend product commands."""
    group = context.info_name or ""
    args = context.args
    if group in {"account", "doctor"}:
        _dispatch_local(group, args)
        return
    if not args or args[0] in {"-h", "--help"}:
        remote.group_help(group)
        return
    command = f"{group} {args[0]}"
    if command in LOCAL_ACTIONS or (
        args[0] in SHARED.get(group, set())
        and (remote.local(command, args[1:]) or remote_session.config()["active"] == "local")
    ):
        _dispatch_local(group, args)
        return
    remote.dispatch(group, args)


def _dispatch_local(group: str, args: list[str]) -> None:
    """Use the backend environment for a portable or direct installation command."""
    cmd = [
        "uv",
        "run",
        "--quiet",
        "--project",
        str(env.REPO_ROOT),
        "python",
        "-P",
        "-m",
        "personascore.general.backend.terminal_cli",
        group,
        *args,
    ]
    raise typer.Exit(env.run(cmd, cwd=Path.cwd()))
