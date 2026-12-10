"""The page reader against a local test site: what each kind of answer becomes, and that the guard is applied.

The site is an aiohttp server on a random localhost port. The reader under test is given a guard that lets that
one server through, since the real guard (rightly) refuses localhost; the tests of refusal use the real guard.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from personascore.general.backend.web.guard import check_url
from personascore.general.backend.web.reader import (
    MAX_TEXT_CHARS,
    MIN_TEXT_CHARS,
    USER_AGENT,
    PageOutcome,
    PageReader,
    extract_text,
    page_title,
)

PARAGRAPH = "We spend about six hours every week reconciling exports by hand, and nobody trusts the numbers afterwards. "
ARTICLE = f"<html><head><title> Ops &amp; pain </title></head><body><article><h1>Reconciling</h1><p>{PARAGRAPH * 4}</p></article></body></html>"


@pytest.mark.unit
def test_the_title_is_unescaped_and_collapsed():
    assert page_title(ARTICLE) == "Ops & pain"
    assert page_title("<html><body>no title</body></html>") == ""


@pytest.mark.unit
def test_the_main_text_keeps_the_words_a_quote_would_need():
    text = extract_text(ARTICLE)
    assert "six hours every week reconciling exports by hand" in text
    assert "<p>" not in text


@dataclass
class Site:
    """The local test site: where it listens, and the User-Agent of the last request for the article."""

    server: TestServer
    seen: dict[str, str] = field(default_factory=dict[str, str])

    def url(self, path: str) -> str:
        return f"http://{self.server.host}:{self.server.port}{path}"


def _answer(**response: Any) -> Callable[[web.Request], Awaitable[web.Response]]:
    """A route that always gives the same answer."""

    async def handler(_: web.Request) -> web.Response:
        return web.Response(**response)

    return handler


@pytest.fixture
async def site() -> AsyncIterator[Site]:
    """A small website with one route per kind of answer the reader must handle."""
    seen: dict[str, str] = {}

    async def article(request: web.Request) -> web.Response:
        seen["user_agent"] = request.headers.get("User-Agent", "")
        return web.Response(text=ARTICLE, content_type="text/html")

    async def status(request: web.Request) -> web.Response:
        return web.Response(status=int(request.match_info["code"]), text="no")

    async def moved(_: web.Request) -> web.Response:
        raise web.HTTPFound("/article")

    async def loop(_: web.Request) -> web.Response:
        raise web.HTTPFound("/loop")

    async def inward(_: web.Request) -> web.Response:
        raise web.HTTPFound("http://169.254.169.254/latest/meta-data/")

    async def slow(_: web.Request) -> web.Response:
        await asyncio.sleep(5)
        return web.Response(text=ARTICLE, content_type="text/html")

    async def trickle(request: web.Request) -> web.StreamResponse:
        # The page arrives in pieces with pauses between them, as real pages do over a network.
        response = web.StreamResponse(headers={"Content-Type": "text/html"})
        await response.prepare(request)
        for piece in (
            "<html><body><article>",
            *[f"<p>{PARAGRAPH}</p>" for _ in range(6)],
            "<p>THE LAST WORDS.</p></article></body></html>",
        ):
            await response.write(piece.encode())
            await asyncio.sleep(0.02)
        return response

    app = web.Application()
    app.add_routes(
        [
            web.get("/article", article),
            web.get("/status/{code}", status),
            web.get("/moved", moved),
            web.get("/loop", loop),
            web.get("/inward", inward),
            web.get("/slow", slow),
            web.get("/trickle", trickle),
            web.get("/shell", _answer(text="<html><body><div id=app></div></body></html>", content_type="text/html")),
            web.get("/pdf", _answer(body=b"%PDF-1.7", content_type="application/pdf")),
            web.get("/plain", _answer(text=PARAGRAPH * 3, content_type="text/plain")),
            web.get("/robots.txt", _answer(text="User-agent: *\nDisallow: /private\n", content_type="text/plain")),
            web.get("/big", _answer(text=f"<html><body><p>{PARAGRAPH * 400}</p></body></html>", content_type="text/html")),
            web.get("/huge", _answer(text=f"<html><body><p>{PARAGRAPH * 800}</p></body></html>", content_type="text/html")),
        ]
    )
    server = TestServer(app)
    await server.start_server()
    yield Site(server=server, seen=seen)
    await server.close()


@pytest.fixture
async def reader(site: Site) -> AsyncIterator[PageReader]:
    """A reader that may open the test site and nothing else that the real guard would refuse."""
    local = site.url("/")

    def guard(url: str) -> str:
        return url if url.startswith(local) else check_url(url)

    async with PageReader(guard=guard, connector=aiohttp.TCPConnector(), timeout=1.0, max_bytes=20_000) as r:
        yield r


@pytest.mark.component
@pytest.mark.network
async def test_a_page_is_read_into_its_title_and_text(site: Site, reader: PageReader):
    page = await reader.open_page(site.url("/article"))
    assert page.outcome == PageOutcome.ok
    assert (page.status, page.content_type, page.title) == (200, "text/html", "Ops & pain")
    assert "six hours every week" in page.text
    assert not page.truncated
    # The reader says what it is; it never poses as a browser.
    assert site.seen["user_agent"] == USER_AGENT


@pytest.mark.component
@pytest.mark.network
async def test_plain_text_is_read_as_it_is(site: Site, reader: PageReader):
    page = await reader.open_page(site.url("/plain"))
    assert page.outcome == PageOutcome.ok
    assert page.text == (PARAGRAPH * 3).strip()


@pytest.mark.component
@pytest.mark.network
async def test_a_redirect_is_followed_and_the_answering_address_recorded(site: Site, reader: PageReader):
    page = await reader.open_page(site.url("/moved"))
    assert page.outcome == PageOutcome.ok
    assert page.url.endswith("/moved")
    assert page.final_url.endswith("/article")


@pytest.mark.component
@pytest.mark.network
@pytest.mark.parametrize(
    ("path", "outcome"),
    [
        ("/status/403", PageOutcome.blocked),
        ("/status/429", PageOutcome.blocked),
        ("/status/404", PageOutcome.http_error),
        ("/status/500", PageOutcome.http_error),
        ("/pdf", PageOutcome.unsupported),
        ("/shell", PageOutcome.empty),
        ("/slow", PageOutcome.timeout),
        ("/loop", PageOutcome.unreachable),
    ],
)
async def test_each_kind_of_failure_is_a_result_that_says_why(
    site: Site, reader: PageReader, path: str, outcome: PageOutcome
):
    page = await reader.open_page(site.url(path))
    assert page.outcome == outcome
    assert page.text == ""
    assert page.detail, "a failure explains itself"


@pytest.mark.component
@pytest.mark.network
async def test_a_page_past_the_size_limit_is_cut_and_marked(site: Site, reader: PageReader):
    page = await reader.open_page(site.url("/big"))
    assert page.outcome == PageOutcome.ok
    assert page.truncated
    assert MIN_TEXT_CHARS < len(page.text) <= 20_000


@pytest.mark.component
@pytest.mark.network
async def test_a_reader_may_keep_less_or_more_text_than_the_default_limit(site: Site):
    local = site.url("/")

    def guard(url: str) -> str:
        return url if url.startswith(local) else check_url(url)

    whole = len((PARAGRAPH * 800).strip())
    assert whole > MAX_TEXT_CHARS
    for limit, kept in ((1_000, 1_000), (MAX_TEXT_CHARS, MAX_TEXT_CHARS), (200_000, whole)):
        async with PageReader(guard=guard, connector=aiohttp.TCPConnector(), timeout=2.0, max_chars=limit) as reader:
            page = await reader.open_page(site.url("/huge"))
        assert page.outcome == PageOutcome.ok
        assert (len(page.text), page.truncated) == (kept, kept < whole), limit


@pytest.mark.component
@pytest.mark.network
async def test_a_redirect_to_an_inward_address_is_refused_not_followed(site: Site, reader: PageReader):
    page = await reader.open_page(site.url("/inward"))
    assert page.outcome == PageOutcome.refused
    assert page.final_url == "http://169.254.169.254/latest/meta-data/"
    assert page.text == ""


@pytest.mark.component
@pytest.mark.network
async def test_the_real_guard_refuses_the_local_site_without_a_request(site: Site):
    async with PageReader() as real:
        for url in (site.url("/article"), "http://localhost/", "file:///etc/passwd", "http://10.0.0.1/"):
            page = await real.open_page(url)
            assert page.outcome == PageOutcome.refused, url
    assert "user_agent" not in site.seen, "the site must never have been contacted"


@pytest.mark.component
@pytest.mark.network
async def test_a_name_that_resolves_inward_is_refused_at_connection_time():
    # `localhost` passes the address check (it is a name, not a literal) and must be stopped by the resolver.
    async with PageReader() as real:
        page = await real.open_page("http://localhost/")
    assert page.outcome == PageOutcome.refused
    assert "public internet" in page.detail


@pytest.mark.component
@pytest.mark.network
async def test_a_page_that_arrives_in_pieces_is_read_to_its_end(site: Site, reader: PageReader):
    page = await reader.open_page(site.url("/trickle"))
    assert page.outcome == PageOutcome.ok
    assert "THE LAST WORDS." in page.text
    assert not page.truncated


@pytest.mark.component
@pytest.mark.network
async def test_a_short_file_is_empty_by_default_and_read_whole_when_asked(site: Site, reader: PageReader):
    # A page this short is normally a script shell or a challenge screen, with nothing to cite.
    assert (await reader.open_page(site.url("/robots.txt"))).outcome == PageOutcome.empty
    # robots.txt is complete at two lines; treating it as unreadable would mean never honouring it.
    robots = await reader.open_page(site.url("/robots.txt"), min_chars=0)
    assert (robots.outcome, robots.text) == (PageOutcome.ok, "User-agent: *\nDisallow: /private")
