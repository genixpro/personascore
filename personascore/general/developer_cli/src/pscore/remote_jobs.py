"""Prepare hosted job inputs, transfer documents and confirm the server's quote."""

import argparse
import hashlib
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

import httpx
import typer

from pscore import env
from pscore import remote_session as session


def job_options(parser: argparse.ArgumentParser, command: str) -> None:
    """Expose the inputs shared by grading, research and optimization."""
    if command in {"score run", "optimize run", "persona research"}:
        parser.add_argument("--max-scores", type=int, help="Maximum approved charge for unattended work.")
        parser.add_argument("--quote-id")
    if command in {"score run", "optimize run"}:
        parser.add_argument("--card", action="append")
        parser.add_argument("--scorecard", action="append", type=Path)
    if command == "score run":
        sources = parser.add_mutually_exclusive_group()
        sources.add_argument("--html", type=Path)
        sources.add_argument("--url")
        sources.add_argument("--file", "--pdf", dest="file", type=Path)
        sources.add_argument("--document-id")
        parser.add_argument("--judge", dest="judge_id", help="Saved workspace Judge ID.")
        parser.add_argument("--subject")
        parser.add_argument("--viewport", choices=["desktop", "phone"])
        parser.add_argument("--tier", choices=["standard", "premium"])
        parser.add_argument("--request-id", type=UUID, help="Reuse the document reservation after an interrupted transfer.")
    if command == "optimize run":
        fmt = parser.add_mutually_exclusive_group()
        fmt.add_argument("--format", type=Path)
        fmt.add_argument("--format-id")
        parser.add_argument("--goal")
        parser.add_argument("--starting", type=Path)
        parser.add_argument("--size", choices=["quick", "standard", "thorough"])


class ProjectClient:
    """Keep a multi-step operation bound to one host, account and project."""

    def __init__(self, host: str, key: str, project: str) -> None:
        self.host = host
        self.key = key
        self.path = "/api/projects/" + project

    def send(self, method: str, path: str, **kwargs: object) -> httpx.Response:
        """Refresh when needed, including while waiting on a hosted worker."""
        return session.request(self.host, method, self.path + path, token=session.token(self.host, self.key), **kwargs)

    def upload(self, path: Path, request_id: UUID) -> str:
        """Prepare an immutable upload and recover it by submission ID when retried."""
        with path.open("rb") as stream:
            data = stream.read(20 * 1024 * 1024 + 1)
        if not 0 < len(data) <= 20 * 1024 * 1024:
            raise typer.BadParameter("Choose a non-empty document of at most 20 MiB.")
        spec = {"filename": path.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        typer.echo(f"Document submission ID {request_id}", err=True)
        result = self.send("POST", "/documents", json=spec, headers={"Idempotency-Key": str(request_id)}).json()
        identifier = result["id"]
        route = "/documents/" + quote(identifier, safe="")
        status = self.send("GET", route).json()
        if status["state"] == "waiting":
            self._transfer(route, result.get("upload_url"), data)
            status = self.send("POST", route + "/complete").json()
        deadline = time.monotonic() + 600
        while status["state"] == "preparing" and time.monotonic() < deadline:
            time.sleep(2)
            status = self.send("GET", route).json()
        if status["state"] != "ready":
            raise typer.BadParameter(status["detail"] or f"Check pscore document show {identifier}.")
        return identifier

    def _transfer(self, route: str, upload_url: str | None, data: bytes) -> None:
        headers = {"Content-Type": "application/octet-stream"}
        if upload_url is None:
            self.send("PUT", route + "/content", content=data, headers=headers)
            return
        # The dedicated cloud upload URL carries its own authorization. Keep the account token at the installation.
        if urlsplit(upload_url).scheme != "https":
            raise typer.BadParameter("The service returned an insecure upload destination.")
        try:
            result = httpx.put(upload_url, headers=headers, content=data, timeout=180, follow_redirects=False)
        except httpx.HTTPError:
            raise typer.BadParameter("Upload interrupted. Retry with the same document submission ID.") from None
        if not result.is_success and result.status_code != 412:
            raise typer.BadParameter(f"Document transfer returned HTTP {result.status_code}.")

    def price(self, command: str, data: dict[str, Any], maximum: int | None) -> str:
        """Ask the server to bind the exact terms and show the maximum before submission."""
        if command == "optimize run":
            route = "/optimizations/quote"
            terms = {
                "size": data.get("size", "standard"),
                "scorecard_ids": data.get("scorecard_ids", []),
                "has_starting": data.get("starting") is not None,
            }
        else:
            route = "/billing/quote"
            terms = {
                "action": "score",
                "judge_id": data.get("judge_id"),
                "tier": data.get("tier", "standard"),
                "scorecard_ids": data.get("scorecard_ids", []),
                "subject": data.get("document_id") or data.get("url"),
            }
            if command == "persona research":
                terms = {"action": "research", "subject": data["persona"]}
        offered = self.send("POST", route, json=terms).json()
        cost, shortfall = offered["maximum"], offered["shortfall"]
        typer.echo(f"Maximum charge {cost} scores. Shortfall {shortfall}.", err=True)
        if shortfall or (maximum is not None and maximum < cost):
            raise typer.BadParameter("The quote exceeds the available balance or approved maximum.")
        if maximum is None:
            typer.confirm("Start this job?", abort=True, err=True)
        return offered["id"]

    def prepare(
        self, command: str, data: dict[str, Any], args: argparse.Namespace, read: Callable[[Path], dict[str, Any]]
    ) -> str:
        """Return the approved quote after preparing inputs on this installation."""
        if args.max_scores is not None and (args.quote_id or data.get("quote_id")):
            raise typer.BadParameter("Choose either a previously approved quote or --max-scores.")
        if command != "persona research":
            cards = list(args.card or data.get("scorecard_ids", []))
            for file in args.scorecard or []:
                saved = self.send("POST", "/cli/scorecards?reuse=true", json=read(file)).json()
                cards.append(saved["id"])
            data["scorecard_ids"] = cards
        if command == "score run":
            if args.file:
                data["document_id"] = self.upload(args.file, args.request_id or uuid4())
            if args.html:
                with tempfile.TemporaryDirectory() as temp:
                    pdf = Path(temp) / args.html.with_suffix(".pdf").name
                    cmd = [
                        "uv",
                        "run",
                        "--quiet",
                        "--project",
                        str(env.REPO_ROOT),
                        "python",
                        "-P",
                        "-m",
                        "personascore.sites.backend.local_preview",
                        str(args.html.resolve()),
                        str(pdf),
                        args.viewport or "desktop",
                    ]
                    if env.run(cmd):
                        raise typer.BadParameter("Could not render static HTML. Run pscore install to install Chromium.")
                    data["document_id"] = self.upload(pdf, args.request_id or uuid4())
            for field in ("subject", "viewport", "tier", "judge_id"):
                if value := getattr(args, field):
                    data[field] = value
        if command == "optimize run":
            self._optimization(data, args, read)
        terms = {"persona": args.persona} if command == "persona research" else data
        return args.quote_id or data.get("quote_id") or self.price(command, terms, args.max_scores)

    def _optimization(self, data: dict[str, Any], args: argparse.Namespace, read: Callable[[Path], dict[str, Any]]) -> None:
        data.setdefault("request_id", str(uuid4()))
        if args.format:
            data["format"] = read(args.format)
        if args.format_id:
            formats = self.send("GET", "/formats").json()
            found = next((item for item in formats if item["id"] == args.format_id), None)
            if found is None:
                raise typer.BadParameter("Unknown content format in this project.")
            data["format"] = {key: found[key] for key in ("name", "description", "fields")}
        if args.starting:
            data["starting"] = read(args.starting)
        for name in ("size", "goal"):
            if value := getattr(args, name):
                data[name] = value
