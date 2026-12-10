# pyright: strict
"""The page reader: fetch one public web page and return its readable text.

This is the only way research reads the web. The model may search with the provider's own tool, but a page counts
as a source only once `PageReader.open_page` has fetched it and its text is stored, so every quote can be checked
against words we actually hold.

Expected failures are results, not exceptions: a page that refuses us, times out or holds no text comes back as a
`Page` whose `outcome` says so, because the caller (the model's tool, a job) reports it and moves on.

Limits: http and https on the public internet only (guard.py), at most MAX_REDIRECTS redirects each checked like
the first address, a time limit, and MAX_BYTES of body. HTML and plain text are read; anything else is
`unsupported`.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from enum import StrEnum
from html import unescape
from types import TracebackType
from typing import Self
from urllib.parse import urljoin

import aiohttp
import trafilatura
from pydantic import BaseModel, Field

from personascore.general.backend.web.guard import NotPublicError, PublicResolver, UrlRefusedError, check_url

# Honest about what it is: sites that refuse automated readers are counted as refusals, never worked around.
USER_AGENT = "personascore-reader/0.1 (automated page reader)"
MAX_REDIRECTS = 5
MAX_BYTES = 2_000_000
TIMEOUT_SECONDS = 20.0
# Below this, a "page" is an empty shell: a script-rendered app or a challenge screen, not something to cite.
MIN_TEXT_CHARS = 200
# What is stored and shown to the model per page; longer pages are cut here and marked truncated.
MAX_TEXT_CHARS = 60_000
READABLE_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
REDIRECTS = {301, 302, 303, 307, 308}
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


class PageOutcome(StrEnum):
    """How an attempt to read a page ended."""

    ok = "ok"
    """Read, with enough text to cite."""
    refused = "refused"
    """Not requested: the address is not one the server may open (guard.py)."""
    blocked = "blocked"
    """The site answered 401, 403 or 429: it does not serve automated readers, or not this often."""
    http_error = "http_error"
    """Any other error status, such as 404 or 500."""
    unsupported = "unsupported"
    """Not HTML or plain text (a PDF, an image, a download)."""
    empty = "empty"
    """Answered, but with too little readable text: a script-rendered page or a challenge screen."""
    timeout = "timeout"
    """No complete answer within the time limit."""
    unreachable = "unreachable"
    """No connection: the name does not resolve, the connection failed, or there were too many redirects."""


class Page(BaseModel):
    """The result of trying to read one web page."""

    url: str = Field(description="The address that was asked for.")
    final_url: str = Field(description="The address that answered, after redirects; the asked one if none did.")
    outcome: PageOutcome = Field(description="How the attempt ended.")
    status: int | None = Field(default=None, description="The HTTP status of the final answer, if there was one.")
    content_type: str | None = Field(default=None, description="The answer's media type, without parameters.")
    title: str = Field(default="", description="The page's title, when it has one.")
    text: str = Field(default="", description="The page's readable text; empty unless the outcome is ok.")
    truncated: bool = Field(default=False, description="Whether the body or the text was cut at a size limit.")
    detail: str = Field(default="", description="For a failure, why, in a sentence that can be shown to a user.")


def extract_text(html: str) -> str:
    """The readable text of an HTML page: the main content with comments and tables, else all visible text."""
    # Comments are kept: on forums and review sites the replies are the evidence. favor_recall keeps borderline
    # blocks, since a missing paragraph loses a quote while an extra one costs only tokens.
    main = trafilatura.extract(html, include_comments=True, include_tables=True, favor_recall=True) or ""
    if len(main) >= MIN_TEXT_CHARS:
        return main
    # The main-content heuristics found little (a listing page, an unusual layout): fall back to all visible text.
    return trafilatura.html2txt(html) or main


def page_title(html: str) -> str:
    """The text of the page's <title>, with whitespace collapsed; empty if it has none."""
    match = _TITLE.search(html)
    return " ".join(unescape(match.group(1)).split()) if match else ""


class PageReader:
    """Reads public web pages. One per job or request batch; use as `async with PageReader() as reader`.

    `guard` and `connector` exist so tests can read from a local test server; production code passes neither and
    gets the public-internet guard and resolver.
    """

    def __init__(
        self,
        *,
        guard: Callable[[str], str] = check_url,
        connector: aiohttp.BaseConnector | None = None,
        timeout: float = TIMEOUT_SECONDS,
        max_bytes: int = MAX_BYTES,
        max_chars: int = MAX_TEXT_CHARS,
    ) -> None:
        self._guard = guard
        self._max_bytes = max_bytes
        self._max_chars = max_chars
        self._session = aiohttp.ClientSession(
            # The resolver is the second half of the guard: every connection's addresses are checked as it is made.
            connector=connector or aiohttp.TCPConnector(resolver=PublicResolver(), limit=10),
            timeout=aiohttp.ClientTimeout(total=timeout),
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
                "Accept-Language": "en",
            },
            # No cookies are kept between pages, and proxy settings from the environment are ignored: a proxy
            # would make the connection for us and bypass the resolver's check.
            cookie_jar=aiohttp.DummyCookieJar(),
            trust_env=False,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the reader's connections."""
        await self._session.close()

    async def open_page(self, url: str, *, min_chars: int = MIN_TEXT_CHARS) -> Page:
        """Read the page at `url`. Never raises for a page that cannot be read: the outcome says what happened.

        A page with fewer than `min_chars` of readable text is `empty`: too little to cite. Pass 0 to read a
        file that is legitimately short, such as robots.txt, where two lines can be the whole of it.
        """
        # Every address requested, in order, so a failure can name the hop it happened on (a redirect's target,
        # for one, when the guard refuses it).
        hops = [url.strip()]
        try:
            return await self._follow(url, hops, min_chars)
        except UrlRefusedError as e:
            return Page(url=url, final_url=hops[-1], outcome=PageOutcome.refused, detail=str(e))
        except TimeoutError:
            detail = "The site took too long to answer."
            return Page(url=url, final_url=hops[-1], outcome=PageOutcome.timeout, detail=detail)
        except aiohttp.ClientConnectorError as e:
            # The resolver's refusal arrives wrapped in aiohttp's connection error; it is a refusal, not an outage.
            if isinstance(e.__cause__, NotPublicError) or isinstance(e.os_error, NotPublicError):
                detail = "That address is not on the public internet."
                return Page(url=url, final_url=hops[-1], outcome=PageOutcome.refused, detail=detail)
            detail = "Could not connect to the site."
            return Page(url=url, final_url=hops[-1], outcome=PageOutcome.unreachable, detail=detail)
        except (aiohttp.ClientError, OSError) as e:
            detail = f"The request failed ({type(e).__name__})."
            return Page(url=url, final_url=hops[-1], outcome=PageOutcome.unreachable, detail=detail)

    async def _follow(self, asked: str, hops: list[str], min_chars: int) -> Page:
        """Request the last of `hops`, following redirects by hand so each target passes the guard before it opens."""
        for _ in range(MAX_REDIRECTS + 1):
            current = self._guard(hops[-1])
            async with self._session.get(current, allow_redirects=False) as response:
                location = response.headers.get("Location")
                if response.status in REDIRECTS and location:
                    hops.append(urljoin(current, location))
                    continue
                return await self._read(asked, current, response, min_chars)
        detail = "The site redirected too many times."
        return Page(url=asked, final_url=hops[-1], outcome=PageOutcome.unreachable, detail=detail)

    async def _body(self, response: aiohttp.ClientResponse) -> tuple[bytes, bool]:
        """The answer's body up to max_bytes, and whether more was left unread.

        Bounded, so a page that streams forever, or a huge one, costs a fixed amount of memory. A loop, because
        one `read(n)` returns only what has arrived so far, which for most pages is the first packet.
        """
        parts: list[bytes] = []
        size = 0
        while size < self._max_bytes:
            chunk = await response.content.read(self._max_bytes - size)
            if not chunk:
                return b"".join(parts), False
            parts.append(chunk)
            size += len(chunk)
        # Full: the body is cut unless the stream happens to end exactly here.
        return b"".join(parts), not response.content.at_eof()

    async def _read(self, asked: str, final_url: str, response: aiohttp.ClientResponse, min_chars: int) -> Page:
        """Turn the final answer into a Page: classify the status and type, then extract the text."""
        status = response.status
        content_type = response.content_type or None

        def page(outcome: PageOutcome, *, detail: str = "", title: str = "", text: str = "", cut: bool = False) -> Page:
            """A Page for this answer; every outcome shares the addresses, status and type."""
            return Page(
                url=asked,
                final_url=final_url,
                outcome=outcome,
                status=status,
                content_type=content_type,
                title=title,
                text=text,
                truncated=cut,
                detail=detail,
            )

        if status in (401, 403, 429):
            return page(PageOutcome.blocked, detail=f"The site refused the request (HTTP {status}).")
        if status >= 400:
            return page(PageOutcome.http_error, detail=f"The site answered with an error (HTTP {status}).")
        if content_type not in READABLE_TYPES:
            named = content_type or "an unnamed type"
            return page(PageOutcome.unsupported, detail=f"Only web pages and plain text can be read, not {named}.")
        body, cut = await self._body(response)
        raw = body.decode(response.charset or "utf-8", errors="replace")
        if content_type == "text/plain":
            title, text = "", raw.strip()
        else:
            # Parsing is CPU work; a thread keeps the event loop free for the other pages being read.
            title, text = page_title(raw), (await asyncio.to_thread(extract_text, raw)).strip()
        if len(text) < min_chars:
            detail = "The page has too little readable text; it may need a browser to render."
            return page(PageOutcome.empty, title=title, detail=detail)
        return page(PageOutcome.ok, title=title, text=text[: self._max_chars], cut=cut or len(text) > self._max_chars)
