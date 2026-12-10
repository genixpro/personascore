"""Hand product commands to the backend environment while preserving the caller's working directory."""

from pathlib import Path

import typer

from pscore import env, remote, remote_session
from pscore.remote_catalog import OPERATIONS

_PRODUCT_GROUPS = {
    "workspace": "List hosted workspaces or initialize a portable directory.",
    "project": "Create and inspect projects.",
    "account": "Create and reset local accounts.",
    "doctor": "Inspect operator settings and model capabilities.",
    "persona": "Generate and save project personas.",
    "committee": "Create and inspect persona committees.",
    "scorecard": "Create and save scorecards.",
    "content-format": "Create and validate content formats.",
    "improve": "Review and record decisions for comparable scores.",
    "optimize": "Write and judge improved content.",
    "score": "Score public pages or local files and inspect results.",
}


def register(app: typer.Typer) -> None:
    """Expose product groups through the same executable as developer commands."""
    remote.register(app)
    groups = {
        **dict.fromkeys((name.split()[0] for name in OPERATIONS), "Use the connected installation."),
        **_PRODUCT_GROUPS,
    }
    for name, help_text in groups.items():
        app.command(
            name,
            help=help_text,
            add_help_option=False,
            context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
        )(_dispatch)


def _dispatch(context: typer.Context) -> None:
    """Pass the original arguments through to the backend product commands."""
    group = context.info_name or ""
    if group not in _PRODUCT_GROUPS or (
        not remote.local(group, context.args) and remote_session.config()["active"] != "local"
    ):
        remote.dispatch(group, context.args)
        return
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
        context.info_name or "",
        *context.args,
    ]
    raise typer.Exit(env.run(cmd, cwd=Path.cwd()))
