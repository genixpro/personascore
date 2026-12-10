"""Per-installation context and private keychain credentials for the product CLI."""

import fcntl
import json
import os
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, TypeGuard
from urllib.parse import urlsplit

import httpx
import keyring
import typer
from keyring.errors import KeyringError, NoKeyringError

HOSTED = "https://app.personascore.app"
SERVICE = "Persona Score CLI"


class ConfigurationError(typer.Exit):
    """Print a copyable path without Rich's terminal-width wrapping."""

    def __init__(self, message: str, path: Path, recovery: str) -> None:
        super().__init__(code=2)
        typer.echo(f"Error: {message}\n{path}\n{recovery}", err=True)


def origin(value: str) -> str:
    """Permit HTTPS installation origins and HTTP loopback during local development."""
    try:
        url = urlsplit(value)
        loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            (url.scheme == "https" or (url.scheme == "http" and loopback))
            and url.hostname
            and url.port != 0
            and url.path in {"", "/"}
            and not any(char.isspace() or char in "@?#\\" for char in value)
        ):
            return str(httpx.URL(value)).rstrip("/")
    except (ValueError, httpx.InvalidURL):
        pass
    raise typer.BadParameter("Use an installation URL such as https://score.example.org or http://localhost:5470.")


def directory() -> Path:
    """Use the same user configuration across checkouts and working directories."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "personascore"


def config() -> dict[str, Any]:
    """A new installation starts with local product commands."""
    path = directory() / "contexts.json"
    try:
        value = json.loads(path.read_text())
        hosts = value["hosts"]
        if (
            isinstance(hosts, dict)
            and (value["active"] == "local" or value["active"] in hosts)
            and all(_valid_profile(profile) for profile in hosts.values())
        ):
            return value
    except FileNotFoundError:
        return {"active": "local", "hosts": {}}
    except OSError:
        raise ConfigurationError(
            "Cannot read CLI context.", path, "Check the configuration directory and its permissions."
        ) from None
    except (ValueError, KeyError, TypeError):
        pass
    raise ConfigurationError("Invalid CLI context.", path, "Restore it or move it aside and run pscore login.")


def _valid_profile(profile: object) -> bool:
    return (
        isinstance(profile, dict)
        and isinstance(profile.get("key"), str)
        and all(
            profile.get(field) is None or isinstance(profile[field], str)
            for field in ("account", "user_id", "workspace", "project")
        )
    )


@contextmanager
def lock() -> Iterator[None]:
    """Serialize context updates and single-use refreshes between CLI processes."""
    root = directory()
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (root / ".lock").open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield
    except OSError:
        raise ConfigurationError(
            "Cannot update CLI configuration.", root / "contexts.json", "Check its path and permissions."
        ) from None


def save(value: dict[str, Any]) -> None:
    """Publish a complete non-secret context file in one rename under the caller's lock."""
    staging = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=directory(), delete=False) as stream:
            staging = Path(stream.name)
            json.dump(value, stream)
        staging.replace(directory() / "contexts.json")
    finally:
        if staging is not None:
            with suppress(OSError):
                staging.unlink(missing_ok=True)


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
    except httpx.TimeoutException:
        raise typer.BadParameter(f"The request to {host} timed out. Check the connection and try again.") from None
    except httpx.ConnectError:
        raise typer.BadParameter(f"Cannot connect to {host}. Check its URL, HTTPS certificate and your network.") from None
    except httpx.HTTPError:
        raise typer.BadParameter(f"The connection to {host} failed. Check the network connection and try again.") from None
    if response.is_redirect:
        raise typer.BadParameter(f"{host} redirected the API request. Use pscore login --host with its canonical URL.")
    if not response.is_success:
        detail = _error_detail(response)
        if response.status_code == 401 and (token or path in {"/api/cli/exchange", "/api/cli/refresh"}):
            detail = f"{detail.split(' Run pscore login.')[0]} Run pscore login --host {host} to reconnect."
        raise typer.BadParameter(f"{host} returned {response.status_code}: {detail}")
    return response


def _error_detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (AttributeError, ValueError):
        return response.reason_phrase
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        messages = []
        for issue in detail:
            if isinstance(issue, dict) and isinstance(issue.get("loc"), list) and isinstance(issue.get("msg"), str):
                field = ".".join(str(part) for part in issue["loc"][1:])
                messages.append(f"{field}: {issue['msg']}" if field else issue["msg"])
        if messages:
            return "; ".join(messages)
    return response.reason_phrase


def unexpected_reply(host: str) -> typer.BadParameter:
    """Describe an API reply that the CLI cannot interpret."""
    return typer.BadParameter(f"Unexpected API response from {host}. Verify the installation URL and CLI compatibility.")


def response_json(host: str, response: httpx.Response) -> object:
    """Decode the installation's JSON response without printing its contents on error."""
    try:
        return response.json()
    except ValueError:
        raise unexpected_reply(host) from None


def _valid_pair(value: object, expiry: str) -> TypeGuard[dict[str, Any]]:
    if not isinstance(value, dict):
        return False
    access, refresh, expires = value.get("access_token"), value.get("refresh_token"), value.get(expiry)
    return (
        isinstance(access, str)
        and len(access.split(".")) == 3
        and access.startswith("pscli.")
        and isinstance(refresh, str)
        and bool(refresh)
        and isinstance(expires, int | float)
        and not isinstance(expires, bool)
        and expires > 0
    )


def response_pair(host: str, response: httpx.Response) -> dict[str, Any]:
    """Require the expected credentials before using an exchange or refresh response."""
    pair = response_json(host, response)
    if not _valid_pair(pair, "expires_in"):
        raise unexpected_reply(host)
    return pair


_KEYRING_UNAVAILABLE = (
    "No operating system credential store is available. "
    "Enable Keychain on macOS or configure a Secret Service keyring on Linux."
)


def remember(account_key: str, pair: dict[str, Any]) -> None:
    """Store credentials separately from environment choices."""
    pair = {**pair, "expires_at": time.time() + pair["expires_in"]}
    try:
        keyring.set_password(SERVICE, account_key, json.dumps(pair))
    except NoKeyringError:
        raise typer.BadParameter(_KEYRING_UNAVAILABLE) from None
    except KeyringError:
        raise typer.BadParameter("Unlock your operating system credential store, then run pscore login.") from None


def stored_pair(account_key: str, discard_invalid: bool = False) -> dict[str, Any] | None:
    """Read a single installation session from the OS credential store."""
    try:
        raw = keyring.get_password(SERVICE, account_key)
    except NoKeyringError:
        raise typer.BadParameter(_KEYRING_UNAVAILABLE) from None
    except KeyringError:
        raise typer.BadParameter("Unlock your operating system credential store.") from None
    if raw is not None:
        with suppress(ValueError):
            pair = json.loads(raw)
            if _valid_pair(pair, "expires_at"):
                return pair
        if discard_invalid:
            forget(account_key)
    return None


def forget(account_key: str) -> None:
    """Remove credentials for a session from the operating system's credential store."""
    try:
        keyring.delete_password(SERVICE, account_key)
    except KeyringError:
        raise typer.BadParameter("Unlock the credential store to remove the disconnected session.") from None


def disconnect(host: str, key: str) -> None:
    """End the stored session under the same lock used for refresh."""
    if pair := stored_pair(key, True):
        request(host, "POST", "/api/cli/disconnect", json={"refresh_token": pair["refresh_token"]})
        forget(key)


def token(host: str, account_key: str) -> str:
    """Check the keychain again under the lock before rotating an expiring pair."""
    with lock():
        pair = stored_pair(account_key)
        if pair is None:
            raise typer.BadParameter(f"Run pscore login --host {host} to reconnect.")
        if pair["expires_at"] <= time.time() + 30:
            response = request(host, "POST", "/api/cli/refresh", json={"refresh_token": pair["refresh_token"]})
            pair = response_pair(host, response)
            remember(account_key, pair)
        return pair["access_token"]


def active() -> tuple[str, dict[str, Any]]:
    """Resolve the current destination once for the complete operation."""
    cfg = config()
    host = cfg["active"]
    if host == "local":
        raise typer.BadParameter("Run pscore login or select a connected installation with pscore context use.")
    return host, cfg["hosts"][host]
