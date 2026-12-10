# pyright: strict
"""Reference transport for clients that hold a Persona Score MCP OAuth token."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from playwright.async_api import BrowserContext, Page

from personascore.general.backend.store.agent_connections import RestCredential
from personascore.general.backend.store.api_keys import IssuedKey
from personascore.general.backend.tenancy.agent_oauth import BrowserEntry, BrowserHandoff


class AgentClient:
    """Use OAuth credentials privately to call REST or open a scoped browser."""

    def __init__(self, origin: str, mcp_access_token: str) -> None:
        parsed = urlsplit(origin)
        if (
            not parsed.hostname
            or parsed.netloc != parsed.netloc.rsplit("@", 1)[-1]
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
            or (
                parsed.scheme != "https"
                and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"})
            )
        ):
            raise ValueError("Use the Persona Score HTTPS origin or a local loopback origin.")
        self.origin = origin.rstrip("/")
        self._token = mcp_access_token

    async def _exchange(self, path: str, *, body: dict[str, str] | None = None) -> object:
        """Never follow a redirect or pass the connection's credential to a page."""
        async with httpx.AsyncClient(base_url=self.origin, follow_redirects=False) as client:
            response = await client.post(path, headers={"Authorization": f"Bearer {self._token}"}, json=body)
            response.raise_for_status()
            return response.json()

    @asynccontextmanager
    async def rest(self) -> AsyncGenerator[httpx.AsyncClient]:
        """Supply REST access only to the configured Persona Score origin."""
        credential = RestCredential.model_validate(await self._exchange("/api/agent-credentials/rest"))

        async def bound_auth(request: httpx.Request) -> None:
            await _send_rest_bearer(request, httpx.URL(self.origin), credential)

        async with httpx.AsyncClient(
            base_url=self.origin, follow_redirects=False, event_hooks={"request": [bound_auth]}
        ) as client:
            yield client

    async def redeem_key(self, delivery_id: str) -> IssuedKey:
        """Return a staged key to the caller's secret store, outside tool messages."""
        data = await self._exchange("/api/agent-credentials/api-key", body={"delivery_id": delivery_id})
        return IssuedKey.model_validate(data)

    async def open_browser(self, context: BrowserContext) -> Page:
        """Install the delegated cookie in a fresh browser context and open the scoped project or workspace."""
        handoff = BrowserHandoff.model_validate(await self._exchange("/api/agent-credentials/browser"))
        response = await context.request.post(
            self.origin + "/api/agent-credentials/browser/redeem",
            headers={"Origin": self.origin},
            data=handoff.model_dump(),
            max_redirects=0,
        )
        if not response.ok:
            raise ValueError(f"Persona Score refused browser sign-in ({response.status}).")
        path = BrowserEntry.model_validate(await response.json()).path
        if not path.startswith(("/p/", "/o/")):
            raise ValueError("Persona Score did not return a scoped entry path.")
        # The browser only receives the session cookie. The MCP bearer never enters the page context.
        page = await context.new_page()
        await page.goto(self.origin + path)
        return page


async def _send_rest_bearer(request: httpx.Request, origin: httpx.URL, credential: RestCredential) -> None:
    """Protect against absolute URLs and redirects outside the public API."""
    if (
        request.url.scheme != origin.scheme
        or request.url.host != origin.host
        or request.url.port != origin.port
        or not request.url.path.startswith("/api/v1/")
    ):
        raise ValueError("Use a Persona Score public API path on this origin.")
    request.headers["Authorization"] = f"Bearer {credential.access_token}"
