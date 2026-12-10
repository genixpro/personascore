"""Per-installation context and private keychain credentials for the product CLI."""

import fcntl
import json
import os
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import keyring
import typer
from keyring.errors import KeyringError

HOSTED = "https://app.personascore.app"
SERVICE = "Persona Score CLI"


def origin(value: str) -> str:
    """Permit HTTPS installation origins and HTTP loopback during local development."""
    url = urlsplit(value)
    if (
        not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or url.path not in {"", "/"}
        or "\\" in value
        or (url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}))
    ):
        raise typer.BadParameter("Use an HTTPS installation origin or HTTP loopback.")
    return str(httpx.URL(value)).rstrip("/")


def directory() -> Path:
    """Use the same user configuration across checkouts and working directories."""
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "personascore"


def config() -> dict[str, Any]:
    """A new installation starts with local product commands."""
    path = directory() / "contexts.json"
    if not path.exists():
        return {"active": "local", "hosts": {}}
    try:
        value = json.loads(path.read_text())
        if isinstance(value["hosts"], dict) and (value["active"] == "local" or value["active"] in value["hosts"]):
            return value
    except (ValueError, KeyError, TypeError, OSError):
        pass
    raise typer.BadParameter(f"Cannot read the CLI context in {path}.")


@contextmanager
def lock() -> Iterator[None]:
    """Serialize context updates and single-use refreshes between CLI processes."""
    root = directory()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / ".lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def save(value: dict[str, Any]) -> None:
    """Publish a complete non-secret context file in one rename under the caller's lock."""
    with tempfile.NamedTemporaryFile(mode="w", dir=directory(), delete=False) as stream:
        json.dump(value, stream)
    Path(stream.name).replace(directory() / "contexts.json")


def request(
    host: str,
    method: str,
    path: str,
    *,
    token: str = "",
    json: object = None,
    params: list[tuple[str, str]] | None = None,
    content: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    """Send credentials exclusively to the selected installation, with redirects disabled."""
    if not path.startswith("/api/"):
        raise typer.BadParameter("Choose an installation API path beginning with /api/.")
    try:
        response = httpx.request(
            method,
            origin(host) + path,
            follow_redirects=False,
            timeout=60,
            headers={**(headers or {}), **({"Authorization": f"Bearer {token}"} if token else {})},
            json=json,
            params=params,
            content=content,
        )
    except httpx.HTTPError as exc:
        raise typer.BadParameter(f"Could not reach {host}: {type(exc).__name__}.") from None
    if not response.is_success:
        try:
            detail = response.json().get("detail", response.reason_phrase)
        except (AttributeError, ValueError):
            detail = response.reason_phrase
        raise typer.BadParameter(f"{host} returned {response.status_code}: {detail}")
    return response


def remember(account_key: str, pair: dict[str, Any]) -> None:
    """Store credentials separately from environment choices."""
    pair = {**pair, "expires_at": time.time() + pair["expires_in"]}
    try:
        keyring.set_password(SERVICE, account_key, json.dumps(pair))
    except KeyringError:
        raise typer.BadParameter("Unlock your operating system credential store, then run pscore login.") from None


def stored_pair(account_key: str) -> dict[str, Any] | None:
    """Read a single installation session from the OS credential store."""
    try:
        raw = keyring.get_password(SERVICE, account_key)
    except KeyringError:
        raise typer.BadParameter("Unlock your operating system credential store.") from None
    return json.loads(raw) if raw else None


def disconnect(host: str, key: str) -> None:
    """End the stored session under the same lock used for refresh."""
    if pair := stored_pair(key):
        request(host, "POST", "/api/cli/disconnect", json={"refresh_token": pair["refresh_token"]})
        try:
            keyring.delete_password(SERVICE, key)
        except KeyringError:
            raise typer.BadParameter("Unlock the credential store to remove the disconnected session.") from None


def token(host: str, account_key: str) -> str:
    """Check the keychain again under the lock before rotating an expiring pair."""
    with lock():
        pair = stored_pair(account_key)
        if pair is None:
            raise typer.BadParameter(f"Run pscore login --host {host} to reconnect.")
        if pair["expires_at"] <= time.time() + 30:
            pair = request(host, "POST", "/api/cli/refresh", json={"refresh_token": pair["refresh_token"]}).json()
            remember(account_key, pair)
        return pair["access_token"]


def active() -> tuple[str, dict[str, Any]]:
    """Resolve the current destination once for the complete operation."""
    cfg = config()
    host = cfg["active"]
    if host == "local":
        raise typer.BadParameter("Run pscore login or select a connected installation with pscore context use.")
    return host, cfg["hosts"][host]
