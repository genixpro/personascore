# pyright: strict
"""Turning the links a model provider cites into the pages' own addresses.

Research reads the web through the provider's own tools, and Google's search names each source by a link on its
own redirect service rather than by the page's address. Such a link says nothing a reader can judge and stops
working after a while, so each one is resolved once, when the research is written: a single HEAD request to
Google's redirect host, whose answer names the page in its Location header.

The page itself is never requested. Reading the web stays the provider's work; this server opens no address that
a model or a page chose. The only host contacted here is the provider's redirect service, by its fixed name.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urlsplit

import aiohttp

from personascore.general.backend.web.guard import UrlRefusedError, check_url

log = logging.getLogger(__name__)

REDIRECT_HOST = "vertexaisearch.cloud.google.com"
REDIRECT_PATH = "/grounding-api-redirect/"
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
SECONDS = 10
# How many links are resolved at once.
AT_ONCE = 8
LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")

Locate = Callable[[str], Awaitable[str | None]]
"""Where a provider's redirect link leads, without going there: its Location, or None if it gave none."""


def is_provider_link(url: str) -> bool:
    """Whether `url` is one of the provider's own redirect links rather than a page's address."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.hostname == REDIRECT_HOST and parts.path.startswith(REDIRECT_PATH)


def public_page(url: str | None) -> str | None:
    """`url` if it is a public web address a reader could follow, and not another redirect link; else None."""
    if not url or is_provider_link(url):
        return None
    try:
        checked = check_url(url)
    except UrlRefusedError:
        return None
    # The guard leaves names to be judged when connecting, and nothing connects here; a name that can only mean
    # a machine on someone's own network is not a page a reader could follow.
    host = (urlsplit(checked).hostname or "").lower()
    if "." not in host or host.endswith(LOCAL_SUFFIXES):
        return None
    return checked


async def location_of(session: aiohttp.ClientSession, url: str) -> str | None:
    """The Location a HEAD request for `url` answers with, or None. The redirect is read, never followed."""
    try:
        async with session.head(url, allow_redirects=False) as response:
            if response.status in REDIRECT_STATUSES:
                return response.headers.get("Location")
            return None
    except (aiohttp.ClientError, TimeoutError, OSError) as e:
        log.info("could not resolve a provider link: %s", type(e).__name__)
        return None


async def resolve_links(urls: Iterable[str], *, locate: Locate | None = None) -> dict[str, str | None]:
    """Each cited link's own page address, or None for one that has none a reader could follow.

    A provider's redirect link is asked where it leads; any other link is taken as the page's address. Either
    way the result must be a public web address. `locate` is for tests; without it the redirect service is asked.
    """
    wanted = list(dict.fromkeys(urls))
    if not wanted:
        return {}
    if locate is not None:
        return await _resolve(wanted, locate)
    timeout = aiohttp.ClientTimeout(total=SECONDS)
    async with aiohttp.ClientSession(timeout=timeout, cookie_jar=aiohttp.DummyCookieJar()) as session:

        async def ask(url: str) -> str | None:
            return await location_of(session, url)

        return await _resolve(wanted, ask)


async def _resolve(urls: list[str], locate: Locate) -> dict[str, str | None]:
    limit = asyncio.Semaphore(AT_ONCE)

    async def one(url: str) -> str | None:
        if not is_provider_link(url):
            return public_page(url)
        async with limit:
            return public_page(await locate(url))

    return dict(zip(urls, await asyncio.gather(*(one(u) for u in urls)), strict=True))
