"""Account commands and remote product dispatch for pscore."""

import argparse
import json
import re
import tempfile
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

import httpx
import typer
import yaml

from pscore import remote_session as session
from pscore.remote_catalog import OPERATIONS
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
def use(name: str, org: str | None = None, project: str | None = None) -> None:
    """Select an installation and optionally a workspace and project."""
    host = session.origin(name) if name != "local" else name
    known = session.config()["hosts"].get(host)
    if host != "local" and known is None:
        raise typer.BadParameter(f"Connect with pscore login --host {host}.")
    selected = dict(known or {})
    if org or project:
        if host == "local":
            raise typer.BadParameter("Select a hosted context to set its workspace or project.")
        _select(host, selected, org, project)
    with session.lock():
        cfg = session.config()
        if host != "local":
            if cfg["hosts"].get(host) != known:
                raise typer.BadParameter("The connection changed. Select your context again.")
            cfg["hosts"][host] = selected
        cfg["active"] = host
        session.save(cfg)
    status()


def _select(host: str, selected: dict[str, Any], org: str | None, project: str | None) -> None:
    bearer = session.token(host, selected["key"])
    if org:
        memberships = session.request(host, "GET", "/api/me", token=bearer).json()["orgs"]
        workspace = next((item for item in memberships if org in (item["id"], item.get("url_segment"))), None)
        if workspace is None:
            raise typer.BadParameter("Choose a workspace from pscore workspace list.")
        if selected.get("org") != workspace["id"]:
            selected.update(org=workspace["id"], project=None)
    if project:
        record = session.request(host, "GET", "/api/projects/" + _segment(project), token=bearer).json()
        if selected.get("org") and record["org_id"] != selected["org"]:
            raise typer.BadParameter("Select the project's workspace with --org.")
        selected.update(org=record["org_id"], project=record["id"])


def logout() -> None:
    """Disconnect this terminal from the current installation."""
    host, profile = session.active()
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


def local(group: str, args: list[str]) -> bool:
    """An explicit folder or foreground-only invocation retains the original runtime."""
    command = (group, args[0] if args else "")
    if (
        group in {"doctor", "account"}
        or _has(args, "--workspace")
        or command
        in {
            ("workspace", "init"),
            ("score", "submit"),
            ("content-format", "template"),
            ("scorecard", "template"),
        }
    ):
        return True
    if _has(args, "--project"):
        return False
    if command in {("persona", "suggest"), ("persona", "research"), ("optimize", "run"), ("scorecard", "draft")}:
        return _has(args, "--brief")
    if command == ("score", "run"):
        return _has(args, "--scorecard") and not _has(args, "--card")
    return command in {("project", "analyze"), ("content-format", "check")} and not _has(args, "--data")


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
    "improve start": ["goal", "baseline"],
    "improve finish": ["revision", "decision"],
    "team invite": ["email"],
    "team rename": ["name"],
    "team role": ["role"],
    "billing checkout": ["pack"],
}
FILES = {
    "project set-brief",
    "persona add",
    "scorecard add",
    "scorecard revise",
    "committee add",
    "committee edit",
    "content-format save",
    "content-format check",
}
BINARY = {"score cover", "score evidence", "document original", "document cover"}


def _parser(command: str, route: str, method: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=f"pscore {command}", description=f"{method} {route}", allow_abbrev=False)
    parser.add_argument("--output", choices=["json", "text", "yaml"], default="text")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--query", action="append", default=[], metavar="NAME=VALUE")
    if "{org}" in route:
        parser.add_argument("--org")
    if "{project}" in route:
        parser.add_argument("--project")
    for key in re.findall(r"{(\w+)}", route):
        if key not in {"project", "org"}:
            if command == "persona research":
                parser.add_argument("--persona-id", dest=key, required=True)
            else:
                parser.add_argument(key)
    if method in {"POST", "PUT", "PATCH"}:
        parser.add_argument("--data", type=Path, help="Read the request body from a JSON or YAML file.")
    for field in FIELDS.get(command, []):
        parser.add_argument(field, nargs="?")
    if command in FILES:
        parser.add_argument("definition", nargs="?", type=Path)
    _product_options(parser, command)
    return parser


def _product_options(parser: argparse.ArgumentParser, command: str) -> None:
    job_options(parser, command)
    if command == "document upload":
        parser.add_argument("file", type=Path)
        parser.add_argument("--request-id", type=UUID)
    if command == "document handoff":
        parser.add_argument("--request-id", type=UUID, required=True)
    if command == "score show":
        parser.add_argument("--evidence-out", type=Path)
    if command == "scorecard list":
        parser.add_argument("--archived", action="store_true")
    if command == "content-format save":
        parser.add_argument("--replace")
    if command == "project create":
        parser.add_argument("--brief", type=Path)
    if command == "scorecard draft":
        parser.add_argument("--committee")


def _segment(value: str) -> str:
    if not value or value in {".", ".."} or "/" in value or "\\" in value:
        raise typer.BadParameter("Supply one record identifier for each path argument.")
    return quote(value, safe="")


def _body(command: str, args: argparse.Namespace) -> dict[str, Any] | None:
    file = getattr(args, "data", None) or getattr(args, "definition", None)
    data = _read(file) if file else {}
    for name in FIELDS.get(command, []):
        if value := getattr(args, name):
            data[name] = value
    if command == "project create" and args.brief:
        brief = _read(args.brief)
        data.update(brief)
        if "url" in data:
            data["product_url"] = data.pop("url")
    if command == "score run":
        for name in ("url", "document_id"):
            if value := getattr(args, name):
                data[name] = value
    if command == "scorecard draft":
        data.setdefault("request_id", str(uuid4()))
        data.setdefault("source", {"kind": "committee", "committee_id": args.committee} if args.committee else {})
    if command == "scorecard archive":
        data.setdefault("archived", True)
    return data or None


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


def dispatch(group: str, arguments: list[str]) -> None:
    """Resolve a named command and let the hosted endpoint enforce its normal policy."""
    names = [name.split()[1] for name in OPERATIONS if name.startswith(group + " ")]
    if not arguments or arguments[0] in {"-h", "--help"}:
        typer.echo(f"Hosted {group} commands: " + ", ".join(names))
        return
    command = group + " " + arguments[0]
    if command not in OPERATIONS:
        raise typer.BadParameter(f"Unknown hosted command {command}. Available: {', '.join(names)}")
    method, route = OPERATIONS[command]
    args = _parser(command, route, method).parse_args(arguments[1:])
    host, profile = session.active()
    try:
        execute(command, args, host, profile)
    except OSError as error:
        raise typer.BadParameter(str(error)) from None


def execute(command: str, args: argparse.Namespace, host: str, profile: dict[str, Any]) -> None:
    """Bind command options to the chosen account before running a hosted operation."""
    method, route = OPERATIONS[command]
    values = vars(args)
    path_values = {}
    for key in re.findall(r"{(\w+)}", route):
        value = values.get(key) or profile.get(key)
        if not value:
            raise typer.BadParameter(f"Select a {key} with --{key} or pscore context use.")
        path_values[key] = _segment(value)
    params = _query(args)
    _destinations(command, args)
    path = route.format(**path_values)
    if command == "agent consent":
        webbrowser.open(host + "/agent-consent?request=" + path_values["ticket"])
        typer.echo("Continue in your browser to approve the agent connection.")
        return
    project = ProjectClient(host, profile["key"], path_values["project"]) if "project" in path_values else None
    if command == "document upload" and project:
        identifier = project.upload(args.file, args.request_id or uuid4())
        _output(command, project.send("GET", "/documents/" + _segment(identifier)), args)
        return
    body = _body(command, args)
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
    headers = {"Idempotency-Key": str(args.request_id)} if command == "document handoff" else {}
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
        capture = response.json().get("capture")
        if not capture:
            raise typer.BadParameter("This run has no PDF evidence yet.")
        evidence = project.send("GET", "/captures/" + _segment(capture["id"]) + "/pdf")
        _publish(args.evidence_out, evidence.content, args.overwrite)
    _output(command, response, args)


def _output(command: str, response: httpx.Response, args: argparse.Namespace) -> None:
    if not response.content:
        return
    if command in BINARY:
        payload = response.content
    else:
        result = response.json()
        if command == "workspace list":
            result = result["orgs"]
        if command == "billing checkout" and urlsplit(result["url"]).scheme == "https":
            webbrowser.open(result["url"])
        style = args.output
        if args.out and style == "text":
            style = "yaml" if args.out.suffix.lower() in {".yml", ".yaml"} else "json"
        payload = (_display(result, style) + "\n").encode()
    if args.out:
        _publish(args.out, payload, args.overwrite)
    else:
        typer.echo(payload.decode(), nl=False)


def _check_output(path: Path | None, overwrite: bool) -> None:
    if path and (not path.parent.is_dir() or path.is_dir() or (path.exists() and not overwrite)):
        raise typer.BadParameter(f"Choose an available output file, or pass --overwrite to replace {path}.")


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
    _check_output(args.out, args.overwrite)
    if command in BINARY and not args.out:
        raise typer.BadParameter("Choose an output path with --out.")
    if evidence := getattr(args, "evidence_out", None):
        _check_output(evidence, args.overwrite)
        if args.out and args.out.resolve() == evidence.resolve():
            raise typer.BadParameter("Choose different destinations for the report and its evidence.")


def _query(args: argparse.Namespace) -> list[tuple[str, str]]:
    parts = [item.partition("=") for item in args.query]
    if any(not key or not separator for key, separator, _ in parts):
        raise typer.BadParameter("Pass query parameters as --query NAME=VALUE.")
    params = [(key, value) for key, _, value in parts]
    if getattr(args, "archived", False):
        params.append(("archived", "true"))
    return params
