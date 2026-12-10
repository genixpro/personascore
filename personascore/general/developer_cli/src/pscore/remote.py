"""Account commands and remote product dispatch for pscore."""

import argparse
import json
import re
import tempfile
import webbrowser
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

import httpx
import typer
import yaml

from pscore import remote_session as session
from pscore.remote_catalog import GROUP_HELP, LOCAL_ACTIONS, OPERATIONS, SHARED
from pscore.remote_jobs import ProjectClient, job_options
from pscore.remote_login import login

auth = typer.Typer(help="Inspect your personal CLI session.")
contexts = typer.Typer(help="List and select local or hosted installations.")


@auth.command()
def status() -> None:
    """Show the active installation, signed-in account, workspace and project."""
    cfg = session.config()
    host = cfg["active"]
    profile = cfg["hosts"].get(host, {})
    typer.echo(json.dumps({"host": host, **{k: v for k, v in profile.items() if k != "key"}}, indent=2))


@contexts.command("list")
def list_contexts() -> None:
    """Show all configured installations."""
    cfg = session.config()
    for name in ["local", *cfg["hosts"]]:
        typer.echo(("* " if name == cfg["active"] else "  ") + name)


@contexts.command()
def use(
    name: Annotated[str | None, typer.Argument(help="Installation URL or local. Defaults to the active context.")] = None,
    workspace: Annotated[str | None, typer.Option(help="Workspace ID from pscore workspace list.")] = None,
    project: Annotated[str | None, typer.Option(help="Project ID from pscore project list.")] = None,
) -> None:
    """Select an installation and optionally a workspace and project."""
    before = session.config()
    host = before["active"] if name is None else name if name == "local" else session.origin(name)
    known = before["hosts"].get(host)
    if host != "local" and known is None:
        raise typer.BadParameter(f"Connect with pscore login --host {host}.")
    selected = dict(known or {})
    if workspace or project:
        if host == "local":
            raise typer.BadParameter("Select a hosted context to set its workspace or project.")
        _select(host, selected, workspace, project)
    with session.lock():
        cfg = session.config()
        if host != "local":
            if cfg["hosts"].get(host) != known:
                raise typer.BadParameter("The connection changed. Select your context again.")
            cfg["hosts"][host] = selected
        cfg["active"] = host
        session.save(cfg)
    status()


def _select(host: str, selected: dict[str, Any], workspace: str | None, project: str | None) -> None:
    bearer = session.token(host, selected["key"])
    if workspace:
        memberships = session.response_json(host, session.request(host, "GET", "/api/me", token=bearer))["workspaces"]
        membership = next((item for item in memberships if workspace in (item["id"], item.get("url_segment"))), None)
        if membership is None:
            raise typer.BadParameter("Choose a workspace from pscore workspace list.")
        if selected.get("workspace") != membership["id"]:
            selected.update(workspace=membership["id"], project=None)
    if project:
        response = session.request(host, "GET", "/api/projects/" + _segment(project), token=bearer)
        record = session.response_json(host, response)
        if selected.get("workspace") and record["workspace_id"] != selected["workspace"]:
            raise typer.BadParameter("Select the project's workspace with --workspace.")
        selected.update(workspace=record["workspace_id"], project=record["id"])


def logout() -> None:
    """Disconnect this terminal from the current installation."""
    before = session.config()
    host = before["active"]
    if host == "local":
        typer.echo("No hosted terminal session is active.")
        return
    profile = before["hosts"][host]
    with session.lock():
        cfg = session.config()
        if cfg["active"] != host or cfg["hosts"][host]["key"] != profile["key"]:
            raise typer.BadParameter("The active installation changed. Run pscore logout again.")
        session.disconnect(host, profile["key"])
        del cfg["hosts"][host]
        cfg["active"] = "local"
        session.save(cfg)
    typer.echo(f"Disconnected from {host}.")


def register(app: typer.Typer) -> None:
    """Add account and context commands to the development executable."""
    app.command()(login)
    app.command()(logout)
    app.add_typer(auth, name="auth")
    app.add_typer(contexts, name="context")


def _has(args: list[str], flag: str) -> bool:
    return any(arg == flag or arg.startswith(flag + "=") for arg in args)


def local(command: str, args: list[str]) -> bool:
    """Keep explicit portable and foreground-only invocations in the local runtime."""
    if _has(args, "--workspace-dir"):
        return True
    if _has(args, "--project"):
        return False
    if command in {"persona suggest", "persona research", "optimize run", "scorecard draft", "project analyze"}:
        return _has(args, "--product-file")
    if command == "score run":
        hosted_options = (
            "--data",
            "--scorecard-revision",
            "--document-id",
            "--max-credits",
            "--quote-id",
            "--idempotency-key",
        )
        return _has(args, "--scorecard-file") and not any(_has(args, option) for option in hosted_options)
    # Local checking takes both a definition and a content file.
    return command == "content-format check" and len(args) >= 2 and all(not arg.startswith("-") for arg in args[:2])


def _read(path: Path) -> dict[str, Any]:
    try:
        result = yaml.safe_load(path.read_text())
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise typer.BadParameter(f"Could not read {path}: {error}") from None
    if not isinstance(result, dict):
        raise typer.BadParameter(f"Expected an object in {path}.")
    return result


# Match positional product arguments in the local interface. All writes also accept a full API body.
FIELDS = {
    "project create": ["name"],
    "project analyze": ["url"],
    "scorecard draft": ["name", "description"],
    "optimize run": ["name"],
    "improve start": ["goal", "baseline_run_id"],
    "improve record-decision": ["comparison_run_id", "note"],
    "team invite": ["email"],
    "team rename": ["name"],
    "team role": ["role"],
    "billing checkout": ["pack"],
}
FILES = {
    "project set-product",
    "persona add",
    "scorecard add",
    "committee add",
    "committee edit",
    "content-format save",
    "content-format check",
}
BINARY = {"score cover", "score evidence", "document original", "document cover"}
BODYLESS_WRITES = {
    "api-key rotate",
    "document complete",
    "document handoff",
    "document upload",
    "persona character",
    "persona import",
    "persona suggest",
    "scorecard avatar",
    "team join",
}


def _parser(command: str, route: str, method: str, description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"pscore {command}", description=description, epilog=f"Hosted API: {method} {route}.", allow_abbrev=False
    )
    _output_options(parser, command)
    if command not in {"document upload", "agent consent"}:
        parser.add_argument(
            "--query", action="append", default=[], metavar="NAME=VALUE", help="Add a query parameter. Repeat to add more."
        )
    if "{workspace}" in route:
        parser.add_argument("--workspace", metavar="ID", help="Workspace ID. Defaults to the current context.")
    if "{project}" in route:
        parser.add_argument("--project", metavar="ID", help="Project ID. Defaults to the current context.")
    for key in re.findall(r"{(\w+)}", route):
        if key not in {"project", "workspace"}:
            if command == "persona research":
                parser.add_argument("--persona-id", dest=key, metavar="ID", required=True, help="Persona ID to research.")
            else:
                parser.add_argument(key, help=f"{key.title()} ID.")
    if method in {"POST", "PUT", "PATCH"} and command not in BODYLESS_WRITES:
        parser.add_argument("--data", type=Path, metavar="FILE", help="Read the request body from a JSON or YAML file.")
    for field in FIELDS.get(command, []):
        parser.add_argument(field, nargs="?", help=f"{field.capitalize()} for the request.")
    if command in FILES:
        parser.add_argument("definition", nargs="?", type=Path, help="Path to a JSON or YAML definition.")
    _product_options(parser, command)
    return parser


def _output_options(parser: argparse.ArgumentParser, command: str) -> None:
    if command == "agent consent":
        return
    if command not in BINARY:
        parser.add_argument(
            "--output",
            choices=["text", "json", "yaml"],
            help="Set the output format. By default, print text, or save JSON or YAML based on the output filename.",
        )
    parser.add_argument(
        "--out",
        type=Path,
        metavar="FILE",
        required=command in BINARY,
        help="Write the downloaded file here." if command in BINARY else "Write output to a file. Defaults to stdout.",
    )
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing an existing output file.")


def _product_options(parser: argparse.ArgumentParser, command: str) -> None:
    job_options(parser, command)
    if command == "document upload":
        parser.add_argument("file", type=Path, help="Local file to upload (up to 20 MiB).")
        parser.add_argument("--idempotency-key", type=UUID, metavar="UUID", help="Reuse this idempotency key when retrying.")
    if command == "document handoff":
        parser.add_argument(
            "--idempotency-key", type=UUID, metavar="UUID", required=True, help="Idempotency key to reuse when retrying."
        )
    if command == "score show":
        parser.add_argument("--evidence-out", type=Path, metavar="FILE", help="Save the captured evidence PDF.")
    if command == "scorecard list":
        parser.add_argument("--archived", action="store_true", help="List archived scorecards.")
    if command == "content-format save":
        parser.add_argument("--replace", metavar="ID", help="Replace this saved format instead of creating one.")
    if command == "project create":
        parser.add_argument(
            "--product-file", type=Path, metavar="FILE", help="Read a portable product definition from JSON or YAML."
        )
    if command == "scorecard draft":
        parser.add_argument("--committee", metavar="ID", help="Ground the rubric in this committee and its research.")
    if command == "scorecard publish-revision":
        parser.add_argument("--base-scorecard-revision-id")
        parser.add_argument("--draft-id")
        parser.add_argument("--name")
        parser.add_argument("--scorecard-file", type=Path)


def _segment(value: str) -> str:
    if not value or value in {".", ".."} or "/" in value or "\\" in value:
        raise typer.BadParameter("Supply one record identifier for each path argument.")
    return quote(value, safe="")


def _body(command: str, args: argparse.Namespace) -> dict[str, Any] | None:
    request_file = getattr(args, "data", None)
    definition = getattr(args, "definition", None)
    if request_file and definition:
        raise typer.BadParameter("Choose either a positional definition file or --data.")
    file = request_file or definition
    data = _read(file) if file else {}
    for name in FIELDS.get(command, []):
        if value := getattr(args, name):
            data[name] = value
    if command == "project create" and args.product_file:
        data["product"] = _read(args.product_file)
    if command == "scorecard draft":
        data.setdefault("request_id", str(uuid4()))
        data.setdefault("authoring_source", {"kind": "committee", "committee_id": args.committee} if args.committee else {})
    if command == "scorecard publish-revision":
        data.update(
            (field, value)
            for field in ("base_scorecard_revision_id", "draft_id", "name")
            if (value := getattr(args, field)) is not None
        )
    if command == "scorecard archive":
        data.setdefault("archived", True)
    if command == "project set-product" and definition:
        return {"product": data}
    return data if data or file or command == "project analyze" else None


def _display(result: object, style: str) -> str:
    if (
        style == "text"
        and isinstance(result, list)
        and all(isinstance(v, dict) and "name" in v and "id" in v for v in result)
    ):
        return "\n".join(f"{item['id']}  {item['name']}" for item in result)
    if style == "yaml":
        return yaml.safe_dump(result, sort_keys=False).rstrip("\n")
    return json.dumps(result, indent=2, ensure_ascii=False)


def _actions(group: str) -> dict[str, str]:
    prefix = group + " "
    return {
        name.removeprefix(prefix): description
        for name, description in ({key: value[2] for key, value in OPERATIONS.items()} | LOCAL_ACTIONS).items()
        if name.startswith(prefix)
    }


def group_help(group: str) -> None:
    """Show actions and their availability without loading an installation."""
    actions = _actions(group)
    width = max(map(len, actions))
    typer.echo(f"Usage: pscore {group} ACTION [OPTIONS]\n\n{GROUP_HELP[group]}\n\nActions")
    for name, description in actions.items():
        availability = ""
        if f"{group} {name}" in LOCAL_ACTIONS:
            availability = " (local CLI)"
        elif name not in SHARED.get(group, set()):
            availability = " (hosted)"
        typer.echo(f"  {name:<{width}}  {description}{availability}")
    typer.echo(f"\nRun pscore {group} ACTION --help for the options for that action.")


def dispatch(group: str, arguments: list[str]) -> None:
    """Resolve a named command and let the hosted endpoint enforce its normal policy."""
    command = f"{group} {arguments[0]}"
    if command not in OPERATIONS:
        raise typer.BadParameter(f"Unknown action '{arguments[0]}'. Run pscore {group} --help.")
    method, route, description = OPERATIONS[command]
    args = _parser(command, route, method, description).parse_args(arguments[1:])
    host, profile = session.active()
    try:
        execute(command, args, host, profile)
    except OSError as error:
        raise typer.BadParameter(str(error)) from None


def _route_arguments(route: str, args: argparse.Namespace, profile: dict[str, Any]) -> dict[str, str]:
    """Resolve each route parameter against the selected hosted context."""
    values = vars(args)
    path_values: dict[str, str] = {}
    for key in re.findall(r"{(\w+)}", route):
        value = values.get(key) or profile.get(key)
        if not value:
            label = key.replace("_", " ")
            raise typer.BadParameter(f"Select a {label} with --{key} ID or pscore context use.")
        path_values[key] = _segment(value)
    return path_values


def _revision_file_path(args: argparse.Namespace, path_values: dict[str, str]) -> str:
    """Select the portable revision endpoint and require the exact base revision."""
    if args.data or args.draft_id or args.name or not args.base_scorecard_revision_id:
        raise typer.BadParameter("With --scorecard-file, supply only --base-scorecard-revision-id.")
    return (
        f"/api/projects/{path_values['project']}/cli/scorecards/{path_values['scorecard_id']}"
        f"/revisions/{_segment(args.base_scorecard_revision_id)}"
    )


def execute(command: str, args: argparse.Namespace, host: str, profile: dict[str, Any]) -> None:
    """Bind command options to the chosen account before running a hosted operation."""
    method, route, _ = OPERATIONS[command]
    path_values = _route_arguments(route, args, profile)
    params = _query(args)
    _destinations(command, args)
    path = route.format(**path_values)
    if command == "agent consent":
        webbrowser.open(host + "/agent-consent?request=" + path_values["ticket"])
        typer.echo("Continue in your browser to approve the agent connection.")
        return
    project = ProjectClient(host, profile["key"], path_values["project"]) if "project" in path_values else None
    if command == "document upload" and project:
        identifier = project.upload(args.file, args.idempotency_key or uuid4())
        _output(command, project.send("GET", "/documents/" + _segment(identifier)), args, host)
        return
    body = _body(command, args)
    if command == "scorecard publish-revision" and args.scorecard_file:
        method = "PUT"
        path = _revision_file_path(args, path_values)
        body = _read(args.scorecard_file)
    if command in {"score run", "optimize run", "persona research"} and project:
        body = body or {}
        quoted = project.prepare(command, body, args, _read)
        if command == "persona research":
            params.append(("quote_id", quoted))
            body = body or None
        else:
            body["quote_id"] = quoted
    if command == "content-format save" and args.replace:
        method, path = "PUT", path + "/" + _segment(args.replace)
    headers = {"Idempotency-Key": str(args.idempotency_key)} if command == "document handoff" else {}
    response = session.request(
        host,
        method,
        path,
        headers=headers,
        token=session.token(host, profile["key"]),
        params=params,
        json=body,
    )
    if command == "score show" and args.evidence_out and project:
        _export_evidence(args, host, project, response)
    _output(command, response, args, host)


def _export_evidence(args: argparse.Namespace, host: str, project: ProjectClient, response: httpx.Response) -> None:
    """Write the completed score run's PDF to the requested destination."""
    detail = session.response_json(host, response)
    if not isinstance(detail, dict):
        raise session.unexpected_reply(host)
    evidence = detail.get("evidence")
    if evidence is None:
        raise typer.BadParameter("This run has no PDF evidence yet.")
    if not isinstance(evidence, dict) or not isinstance(evidence.get("id"), str):
        raise session.unexpected_reply(host)
    pdf = project.send("GET", "/scoring-evidence/" + _segment(evidence["id"]) + "/pdf")
    _publish(args.evidence_out, pdf.content, args.overwrite)


def _output(command: str, response: httpx.Response, args: argparse.Namespace, host: str) -> None:
    if not response.content:
        return
    if command in BINARY:
        payload = response.content
    else:
        result = session.response_json(host, response)
        if command == "workspace list":
            if not isinstance(result, dict) or not isinstance(result.get("workspaces"), list):
                raise session.unexpected_reply(host)
            result = result["workspaces"]
        if command == "billing checkout":
            if not isinstance(result, dict) or not isinstance(result.get("url"), str):
                raise session.unexpected_reply(host)
            if urlsplit(result["url"]).scheme == "https":
                webbrowser.open(result["url"])
        style = args.output or "text"
        if args.out and args.output is None:
            style = "yaml" if args.out.suffix.lower() in {".yml", ".yaml"} else "json"
        payload = (_display(result, style) + "\n").encode()
    if args.out:
        _publish(args.out, payload, args.overwrite)
    else:
        typer.echo(payload.decode(), nl=False)


def _check_output(path: Path | None, overwrite: bool, option: str) -> None:
    if path is None:
        return
    if not path.parent.is_dir():
        raise typer.BadParameter(f"Output directory does not exist: {path.parent}", param_hint=option)
    if path.is_dir():
        raise typer.BadParameter(f"Choose a file path. {path} is a directory.", param_hint=option)
    if path.exists() and not overwrite:
        raise typer.BadParameter(f"{path} already exists. Use --overwrite to replace it.", param_hint=option)


def _publish(path: Path, payload: bytes, overwrite: bool) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stage = Path(stream.name)
        try:
            stream.write(payload)
            stream.close()
            if overwrite:
                stage.replace(path)
            else:
                path.hardlink_to(stage)
        finally:
            stage.unlink(missing_ok=True)


def _destinations(command: str, args: argparse.Namespace) -> None:
    if command == "agent consent":
        return
    _check_output(args.out, args.overwrite, "--out")
    if evidence := getattr(args, "evidence_out", None):
        _check_output(evidence, args.overwrite, "--evidence-out")
        if args.out and args.out.resolve() == evidence.resolve():
            raise typer.BadParameter("Choose different destinations for the report and its evidence.")


def _query(args: argparse.Namespace) -> list[tuple[str, str]]:
    parts = [item.partition("=") for item in getattr(args, "query", [])]
    if any(not key or not separator for key, separator, _ in parts):
        raise typer.BadParameter("Pass query parameters as --query NAME=VALUE.")
    params = [(key, value) for key, _, value in parts]
    if getattr(args, "archived", False):
        params.append(("archived", "true"))
    return params
