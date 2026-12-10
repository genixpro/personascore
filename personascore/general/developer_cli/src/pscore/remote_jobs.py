"""Prepare hosted job inputs, transfer documents and confirm the server's quote."""

import argparse
import hashlib
import tempfile
import time
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

import httpx
import typer

from pscore import env
from pscore import remote_session as session


def _credit_limit(value: str) -> Decimal:
    """Parse an exact non-negative approval limit in credits."""
    try:
        amount = Decimal(value)
        if amount.is_finite() and amount >= 0 and round(amount, 3) == amount:
            return amount
    except InvalidOperation:
        pass
    raise argparse.ArgumentTypeError("Enter a non-negative credit amount with up to three decimal places.")


def job_options(parser: argparse.ArgumentParser, command: str) -> None:
    """Expose the inputs shared by grading, research and optimization."""
    if command in {"score run", "optimize run", "persona research"}:
        approval = parser.add_mutually_exclusive_group()
        approval.add_argument(
            "--max-credits", type=_credit_limit, metavar="AMOUNT", help="Maximum approved charge for unattended work."
        )
        approval.add_argument("--quote-id", metavar="ID", help="Use a previously approved quote.")
    if command in {"score run", "optimize run"}:
        parser.add_argument(
            "--scorecard-revision", action="append", metavar="ID", help="Saved scorecard revision ID. Repeat to select more."
        )
        parser.add_argument(
            "--scorecard-file",
            action="append",
            type=Path,
            metavar="FILE",
            help="Portable JSON or YAML scorecard. Repeat to use more.",
        )
    if command == "score run":
        sources = parser.add_mutually_exclusive_group()
        sources.add_argument("--html", type=Path, metavar="FILE", help="Render a local static HTML file.")
        sources.add_argument("--url", help="Public page URL. Defaults to the project's website if no source is given.")
        sources.add_argument(
            "--file", "--pdf", dest="file", type=Path, metavar="FILE", help="Upload a local document to score."
        )
        sources.add_argument("--document-id", metavar="ID", help="Score a prepared document in the project.")
        parser.add_argument("--judge", dest="judge_id", help="Saved workspace Judge ID.")
        parser.add_argument("--comparison-label", help="Stable label for comparing revisions of the same content.")
        parser.add_argument("--viewport", choices=["desktop", "phone"], help="Viewport for a webpage or local HTML.")
        parser.add_argument(
            "--idempotency-key", type=UUID, help="Reuse the document reservation after an interrupted transfer."
        )
    if command == "optimize run":
        fmt = parser.add_mutually_exclusive_group()
        fmt.add_argument("--format", type=Path, metavar="FILE", help="JSON or YAML content format to use.")
        fmt.add_argument("--format-id", metavar="ID", help="Content format saved in this project.")
        parser.add_argument("--goal", help="What the new content should achieve.")
        parser.add_argument(
            "--starting", type=Path, metavar="FILE", help="JSON or YAML starting content to compare against."
        )
        parser.add_argument(
            "--size", choices=["quick", "standard", "thorough"], help="Amount of work. Defaults to standard."
        )


def _selected_cards(data: dict[str, Any], args: argparse.Namespace) -> list[str]:
    raw_ids = args.scorecard_revision or data.get("scorecard_revision_ids", [])
    if not isinstance(raw_ids, list) or any(not isinstance(card, str) or not card.strip() for card in raw_ids):
        raise typer.BadParameter("scorecard_revision_ids must be a list of non-empty scorecard IDs.")
    if not raw_ids and not args.scorecard_file:
        raise typer.BadParameter("Select at least one saved --scorecard-revision or portable --scorecard-file.")
    if len(raw_ids) != len(set(raw_ids)):
        raise typer.BadParameter("Select each scorecard only once.")
    return list(raw_ids)


def _score_source(data: dict[str, Any], args: argparse.Namespace) -> None:
    sources = (data.get("scoring_input"), args.url, args.document_id, args.file, args.html)
    if sum(bool(source) for source in sources) > 1:
        raise typer.BadParameter("Choose one scoring source across --data, --url, --document-id, --file, --pdf and --html.")
    if args.idempotency_key and not (args.file or args.html):
        raise typer.BadParameter("--idempotency-key requires --file, --pdf or --html.")
    if args.url or (args.viewport and not (args.document_id or args.file or args.html or data.get("scoring_input"))):
        data["scoring_input"] = {"kind": "web", "url": args.url, "viewport": args.viewport}
    if args.document_id:
        data["document_id"] = args.document_id
    for field in ("comparison_label", "judge_id"):
        if value := getattr(args, field):
            data[field] = value


class ProjectClient:
    """Keep a multi-step operation bound to one host, account and project."""

    def __init__(self, host: str, key: str, project: str) -> None:
        self.host = host
        self.key = key
        self.path = "/api/projects/" + project

    def send(self, method: str, path: str, **kwargs: object) -> httpx.Response:
        """Refresh when needed, including while waiting on a hosted worker."""
        return session.request(self.host, method, self.path + path, token=session.token(self.host, self.key), **kwargs)

    def _json(self, method: str, path: str, **kwargs: object) -> dict[str, Any]:
        result = session.response_json(self.host, self.send(method, path, **kwargs))
        if not isinstance(result, dict):
            raise session.unexpected_reply(self.host)
        return result

    def upload(self, path: Path, request_id: UUID) -> str:
        """Prepare an immutable upload and recover it by idempotency key when retried."""
        with path.open("rb") as stream:
            data = stream.read(20 * 1024 * 1024 + 1)
        if not 0 < len(data) <= 20 * 1024 * 1024:
            raise typer.BadParameter("Choose a non-empty document of at most 20 MiB.")
        spec = {"filename": path.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        typer.echo(f"Document idempotency key {request_id}", err=True)
        result = self._json("POST", "/documents", json=spec, headers={"Idempotency-Key": str(request_id)})
        identifier = result["document_id"]
        route = "/documents/" + quote(identifier, safe="")
        status = self._json("GET", route)
        if status["state"] == "waiting":
            self._transfer(route, result.get("upload_url"), data)
            status = self._json("POST", route + "/complete")
        deadline = time.monotonic() + 600
        while status["state"] == "preparing" and time.monotonic() < deadline:
            time.sleep(2)
            status = self._json("GET", route)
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
            raise typer.BadParameter("Upload interrupted. Retry with the same document idempotency key.") from None
        if not result.is_success and result.status_code != 412:
            raise typer.BadParameter(f"Document transfer returned HTTP {result.status_code}.")

    def price(self, command: str, data: dict[str, Any], maximum: Decimal | None) -> str:
        """Ask the server to bind the exact terms and show the maximum before submission."""
        if command == "optimize run":
            route = "/content-optimizations/quote"
            terms = {
                "size": data.get("size", "standard"),
                "scorecard_revision_ids": data.get("scorecard_revision_ids", []),
                "has_starting": data.get("starting") is not None,
            }
        else:
            route = "/billing/quote"
            terms = {
                "pricing_target": {
                    "kind": "score_run",
                    "scoring_input": data.get("scoring_input")
                    or (
                        {"kind": "document", "document_id": data["document_id"]}
                        if data.get("document_id")
                        else {"kind": "web", "url": data.get("url")}
                    ),
                },
                "judge_id": data.get("judge_id"),
                "scorecard_revision_ids": data.get("scorecard_revision_ids", []),
            }
            if command == "persona research":
                terms = {"pricing_target": {"kind": "persona_research", "persona_id": data["persona"]}}
        offered = self._json("POST", route, json=terms)
        cost, shortfall = Decimal(offered["maximum_credits"]), Decimal(offered["shortfall_credits"])
        typer.echo(f"Maximum charge {cost} credits. Shortfall {shortfall}.", err=True)
        if shortfall or (maximum is not None and maximum < cost):
            raise typer.BadParameter("The quote exceeds the available balance or approved maximum.")
        if maximum is None:
            typer.confirm("Start this job?", abort=True, err=True)
        return offered["id"]

    def prepare(
        self, command: str, data: dict[str, Any], args: argparse.Namespace, read: Callable[[Path], dict[str, Any]]
    ) -> str:
        """Return the approved quote after preparing inputs on this installation."""
        if args.max_credits is not None and data.get("quote_id"):
            raise typer.BadParameter("Choose either a previously approved quote or --max-credits.")
        if command == "score run":
            _score_source(data, args)
        if command == "optimize run":
            self._optimization(data, args, read)
        if command != "persona research":
            cards = _selected_cards(data, args)
            definitions = [read(file) for file in args.scorecard_file or []]
            for definition in definitions:
                saved = self._json("POST", "/cli/scorecards?reuse=true", json=definition)
                cards.append(saved["id"])
            if len(cards) != len(set(cards)):
                raise typer.BadParameter("Select each scorecard only once.")
            data["scorecard_revision_ids"] = cards
        if command == "score run":
            if args.file:
                data["document_id"] = self.upload(args.file, args.idempotency_key or uuid4())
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
                    data["document_id"] = self.upload(pdf, args.idempotency_key or uuid4())
            if document_id := data.pop("document_id", None):
                data["scoring_input"] = {"kind": "document", "document_id": document_id}
            else:
                data.setdefault("scoring_input", {"kind": "web", "url": None})
        terms = {"persona": args.persona} if command == "persona research" else data
        return args.quote_id or data.get("quote_id") or self.price(command, terms, args.max_credits)

    def _optimization(self, data: dict[str, Any], args: argparse.Namespace, read: Callable[[Path], dict[str, Any]]) -> None:
        data.setdefault("request_id", str(uuid4()))
        if args.format:
            data["format"] = read(args.format)
        if args.format_id:
            formats = session.response_json(self.host, self.send("GET", "/content-formats"))
            if not isinstance(formats, list) or any(not isinstance(item, dict) for item in formats):
                raise session.unexpected_reply(self.host)
            found = next((item for item in formats if item.get("id") == args.format_id), None)
            if found is None:
                raise typer.BadParameter("Unknown content format in this project.")
            data["format"] = {key: found[key] for key in ("name", "description", "fields")}
        if args.starting:
            data["starting"] = read(args.starting)
        for name in ("size", "goal"):
            if value := getattr(args, name):
                data[name] = value
