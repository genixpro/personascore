"""Browser-assisted login with a bounded loopback callback."""

import base64
import hashlib
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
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

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 1
        url = host + "/cli-login?" + urlencode({"port": server.server_port, "state": state, "challenge": challenge})
        typer.echo(f"Open this address on this computer to approve your terminal:\n{url}", err=True)
        webbrowser.open(url)
        deadline = time.monotonic() + 180
        while not code and not cancelled and time.monotonic() < deadline:
            server.handle_request()
    if cancelled:
        raise typer.BadParameter("Sign-in cancelled.")
    if not code:
        raise typer.BadParameter("Sign-in timed out. Run pscore login to try again.")
    return code


def login(host: str = session.HOSTED) -> None:
    """Sign in through the browser and select this installation."""
    host = session.origin(host)
    verifier = secrets.token_urlsafe(48)
    code = authorization(host, verifier)
    pair = session.request(host, "POST", "/api/cli/exchange", json={"code": code, "verifier": verifier}).json()
    me = session.request(host, "GET", "/api/me", token=pair["access_token"]).json()
    with session.lock():
        cfg = session.config()
        account_key = host + "/" + pair["access_token"].split(".")[1]
        try:
            session.remember(account_key, pair)
            if previous := cfg["hosts"].get(host):
                session.disconnect(host, previous["key"])
        except typer.BadParameter:
            session.request(host, "POST", "/api/cli/disconnect", json={"refresh_token": pair["refresh_token"]})
            raise
        cfg["hosts"][host] = {
            "key": account_key,
            "account": me["email"] or me["uid"],
            "uid": me["uid"],
            "org": me["orgs"][0]["id"] if len(me["orgs"]) == 1 else None,
            "project": None,
        }
        cfg["active"] = host
        session.save(cfg)
    typer.echo(f"Connected {cfg['hosts'][host]['account']} to {host}.")
