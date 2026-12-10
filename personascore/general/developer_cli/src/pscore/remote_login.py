"""Browser-assisted login with a bounded loopback callback."""

import base64
import hashlib
import secrets
import time
import webbrowser
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Annotated
from urllib.parse import parse_qs, urlencode, urlsplit

import typer

from pscore import remote_session as session


def authorization(host: str, verifier: str) -> str:
    """Wait for a callback matching this browser request and discard unrelated requests."""
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    code = ""
    cancelled = False

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            """Accept only the callback on this listener with this unpredictable state."""
            nonlocal code, cancelled
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            valid = (
                self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and url.path == "/callback"
                and query.get("state") == [state]
                and (len(query.get("code", [])) == 1 or query.get("error") == ["access_denied"])
            )
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if valid:
                cancelled = query.get("error") == ["access_denied"]
                code = query.get("code", [""])[0]
            self.wfile.write(b"Return to your terminal." if valid else b"Invalid sign-in callback.")

        def log_message(self, _format: str, *_args: object) -> None:
            """Keep single-use codes out of request logs."""

        def setup(self) -> None:
            """Limit the time a stalled local connection can occupy the callback listener."""
            self.request.settimeout(2)
            super().setup()

    try:
        listener = HTTPServer(("127.0.0.1", 0), Callback)
    except OSError:
        raise typer.BadParameter("Cannot listen on 127.0.0.1. Allow local loopback connections and try again.") from None
    with listener as server:
        server.timeout = 1
        url = host + "/cli-login?" + urlencode({"port": server.server_port, "state": state, "challenge": challenge})
        typer.echo(f"Open this address on this computer to approve your terminal:\n{url}", err=True)
        with suppress(OSError, webbrowser.Error):
            webbrowser.open(url)
        deadline = time.monotonic() + 180
        while not code and not cancelled and time.monotonic() < deadline:
            server.handle_request()
    if cancelled:
        raise typer.BadParameter("Sign-in cancelled.")
    if not code:
        raise typer.BadParameter(f"Sign-in timed out. Run pscore login --host {host} and approve it on this computer.")
    return code


def _profile(host: str, access: str) -> dict[str, str | None]:
    me = session.response_json(host, session.request(host, "GET", "/api/me", token=access))
    try:
        if not isinstance(me, dict):
            raise session.unexpected_reply(host)
        user_id, account, workspaces = me["user_id"], me["email"] or me["user_id"], me["workspaces"]
        if isinstance(user_id, str) and isinstance(account, str) and isinstance(workspaces, list):
            workspace = workspaces[0]["id"] if len(workspaces) == 1 else None
            if workspace is None or isinstance(workspace, str):
                return {"user_id": user_id, "account": account, "workspace": workspace, "project": None}
    except (KeyError, TypeError):
        pass
    raise session.unexpected_reply(host)


def login(host: Annotated[str, typer.Option(help="Installation URL. HTTPS except on loopback.")] = session.HOSTED) -> None:
    """Sign in through the browser and select this installation."""
    host = session.origin(host)
    session.config()
    verifier = secrets.token_urlsafe(48)
    code = authorization(host, verifier)
    credentials = session.request(host, "POST", "/api/cli/exchange", json={"code": code, "verifier": verifier})
    pair = session.response_pair(host, credentials)
    account_key = host + "/" + pair["access_token"].split(".")[1]
    stored = False
    try:
        profile = _profile(host, pair["access_token"])
        with session.lock():
            cfg = session.config()
            previous = cfg["hosts"].get(host)
            session.remember(account_key, pair)
            stored = True
            cfg["hosts"][host] = {"key": account_key, **profile}
            cfg["active"] = host
            session.save(cfg)
            if previous and previous["key"] != account_key:
                try:
                    session.disconnect(host, previous["key"])
                except typer.BadParameter:
                    typer.echo(
                        "Remove the previous session in Connected terminals in the web app. Automatic disconnect failed.",
                        err=True,
                    )
    except (typer.BadParameter, session.ConfigurationError):
        with suppress(typer.BadParameter):
            session.request(host, "POST", "/api/cli/disconnect", json={"refresh_token": pair["refresh_token"]})
        if stored:
            with suppress(typer.BadParameter):
                session.forget(account_key)
        raise
    typer.echo(f"Connected {profile['account']} to {host}.")
