"""The browser capturer: what the request gate lets a page do, and real captures of a small site served locally.

The capture tests start headless Chromium (installed by `./pscore install`) against an aiohttp test server on
this machine. The public-internet guard and egress policy would refuse that server, so the tests pass a guard,
reader and egress policy that allow it (and only it: the "private" server the redirect tests point at is a second
local server the policy refuses). The refusals themselves are tested through the gate, the default guard and
egress_test.py.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from personascore.general.backend.web.guard import check_url
from personascore.general.backend.web.reader import PageReader
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.sites.backend.browser import (
    LEADS_AWAY_DETAIL,
    NO_ANSWER_DETAIL,
    ROBOTS_DETAIL,
    BrowserCapturer,
    RequestGate,
)
from personascore.sites.backend.capture import MAX_FRAMES

# A page three screens tall whose script tries the things a capture must not let a page do: send data somewhere
# (a POST, a WebSocket). `/hit` records what arrived.
PAGE = """<!doctype html><title>Acme</title>
<body style="margin:0"><h1>Acme dashboards</h1><div style="height:2500px">For small shops.</div><p>The end.</p>
<script>
  fetch("/hit?how=get");
  fetch("/hit?how=post", {method: "POST", body: "x"});
  new WebSocket("ws://" + location.host + "/hit?how=socket");
</script></body>"""

# A page that pulls in an image and a frame which both redirect to the private server.
LEAKY_PAGE = """<!doctype html><title>Leaky</title>
<body><h1>Leaky page</h1><img src="/go?via=image"><iframe src="/go?via=frame"></iframe></body>"""


def _allow(url: str) -> str:
    return url


@pytest.mark.unit
def test_the_gate_lets_only_gets_to_web_addresses_leave_the_browser():
    gate = RequestGate(check_url)
    assert gate.allows("GET", "https://acme.example/app.js")
    assert gate.allows("GET", "data:image/png;base64,AAAA"), "data: never leaves the browser"
    assert not gate.allows("POST", "https://acme.example/collect"), "a capture only reads"
    assert not gate.allows("GET", "http://169.254.169.254/latest/meta-data"), "a literal private address"
    assert not gate.allows("GET", "https://acme.example:8443/admin"), "a port the guard does not open"
    assert not gate.allows("GET", "file:///etc/passwd"), "not a web address at all"


@pytest.mark.unit
async def test_an_address_the_guard_refuses_is_never_opened():
    # The default guard, and a reader that would fail the test if robots.txt were even asked for.
    def no_reader() -> PageReader:
        raise AssertionError("nothing may be requested for a refused address")

    capturer = BrowserCapturer(reader=no_reader)
    for url in ("http://127.0.0.1:8470/api/health", "file:///etc/passwd", "http://10.0.0.5/"):
        got = await capturer.capture(url, Viewport.desktop)
        assert (got.outcome, got.pdf) == (CaptureOutcome.refused, None)


@pytest.fixture
async def private() -> AsyncIterator[tuple[TestServer, list[str]]]:
    """A server standing in for something on a private network: the egress policy below refuses it.

    Yields the server and the list of requests that reached it, which must stay empty.
    """
    reached: list[str] = []

    async def secret(request: web.Request) -> web.Response:
        reached.append(request.query.get("via", ""))
        return web.Response(text="<h1>SECRET</h1>", content_type="text/html")

    app = web.Application()
    app.router.add_get("/secret", secret)
    server = TestServer(app)
    await server.start_server()
    try:
        yield server, reached
    finally:
        await server.close()


@pytest.fixture
async def site(private: tuple[TestServer, list[str]]) -> AsyncIterator[tuple[TestServer, list[str]]]:
    """A small site on this machine, and the list of `/hit` requests that reached it."""
    hits: list[str] = []
    private_server, _ = private

    async def page(request: web.Request) -> web.Response:
        return web.Response(text=PAGE, content_type="text/html")

    async def leaky(request: web.Request) -> web.Response:
        return web.Response(text=LEAKY_PAGE, content_type="text/html")

    async def go(request: web.Request) -> web.Response:
        """Redirect to the private server, as a hostile public page would to reach inside our network."""
        raise web.HTTPFound(private_server.make_url("/secret").with_query(via=request.query.get("via", "")))

    async def hit(request: web.Request) -> web.Response:
        hits.append(f"{request.method} {request.query.get('how')}")
        return web.Response(text="ok")

    async def robots(request: web.Request) -> web.Response:
        return web.Response(text="User-agent: *\nDisallow: /private\n", content_type="text/plain")

    async def forbidden(request: web.Request) -> web.Response:
        return web.Response(status=403, text="No robots.")

    app = web.Application()
    app.router.add_get("/", page)
    app.router.add_get("/private", page)
    app.router.add_get("/leaky", leaky)
    app.router.add_get("/go", go)
    app.router.add_get("/forbidden", forbidden)
    app.router.add_route("*", "/hit", hit)
    app.router.add_get("/robots.txt", robots)
    server = TestServer(app)
    await server.start_server()
    try:
        yield server, hits
    finally:
        await server.close()


def _local_capturer(site: TestServer, max_frames: int = MAX_FRAMES) -> BrowserCapturer:
    """A capturer allowed to open the local test site, and nothing else on this machine."""

    async def only_the_site(host: str, port: int) -> str | None:
        return "127.0.0.1" if port == site.port else None

    return BrowserCapturer(
        guard=_allow,
        reader=lambda: PageReader(guard=_allow, connector=aiohttp.TCPConnector(), timeout=5.0),
        pick=only_the_site,
        max_frames=max_frames,
    )


@pytest.mark.parametrize("viewport", [Viewport.desktop, Viewport.phone])
@pytest.mark.integration
@pytest.mark.network
@pytest.mark.subprocess
@pytest.mark.slow
async def test_a_page_is_captured_as_a_pdf_of_frames_with_its_text(site: tuple[TestServer, list[str]], viewport: Viewport):
    server, hits = site
    got = await _local_capturer(server).capture(str(server.make_url("/")), viewport)
    assert got.outcome == CaptureOutcome.ok
    assert got.pdf is not None and got.pdf.startswith(b"%PDF-")
    # About 2600 pixels of page on a 900 or 844 pixel screen: four frames, none skipped.
    assert (got.frames, got.frames_skipped) == (4, 0)
    assert got.page_height is not None and got.page_height > 2500
    assert got.pdf.count(b"/Type /Page\n") + got.pdf.count(b"/Type /Page ") + got.pdf.count(b"/Type/Page/") >= 1
    assert "Acme dashboards" in got.text and "The end." in got.text
    assert got.final_url == str(server.make_url("/"))
    # Let the page's own requests settle, then check what reached the server.
    await asyncio.sleep(0.2)
    assert "GET get" in hits, "the page's own GET requests work, so it renders as a visitor sees it"
    assert "POST post" not in hits, "but nothing the page tries to send leaves the browser"
    assert "GET socket" not in hits, "and no socket is opened for it to send on"


@pytest.mark.integration
@pytest.mark.network
@pytest.mark.subprocess
@pytest.mark.slow
async def test_a_long_page_is_capped_and_says_how_much_was_skipped(site: tuple[TestServer, list[str]]):
    server, _ = site
    got = await _local_capturer(server, max_frames=2).capture(str(server.make_url("/")), Viewport.desktop)
    assert (got.outcome, got.frames, got.frames_skipped) == (CaptureOutcome.ok, 2, 2)


@pytest.mark.integration
@pytest.mark.network
async def test_a_page_robots_txt_disallows_is_not_opened(site: tuple[TestServer, list[str]]):
    server, hits = site
    got = await _local_capturer(server).capture(str(server.make_url("/private")), Viewport.desktop)
    assert (got.outcome, got.detail, got.pdf) == (CaptureOutcome.refused_by_robots, ROBOTS_DETAIL, None)
    assert hits == [], "the page was never loaded, so its script never ran"


@pytest.mark.integration
@pytest.mark.network
@pytest.mark.subprocess
@pytest.mark.slow
async def test_a_site_that_answers_403_is_recorded_as_blocking_capture(site: tuple[TestServer, list[str]]):
    server, _ = site
    got = await _local_capturer(server).capture(str(server.make_url("/forbidden")), Viewport.desktop)
    assert got.outcome == CaptureOutcome.blocked
    assert got.detail == "The site turned the capture away (HTTP 403)."
    assert got.pdf is None


@pytest.mark.integration
@pytest.mark.network
@pytest.mark.subprocess
@pytest.mark.slow
async def test_a_page_that_redirects_to_a_private_address_is_refused_and_the_address_never_reached(
    site: tuple[TestServer, list[str]], private: tuple[TestServer, list[str]]
):
    # The browser's request hook is not called for the target of a redirect, so this is the egress proxy's work.
    server, _ = site
    _, reached = private
    got = await _local_capturer(server).capture(str(server.make_url("/go?via=page")), Viewport.desktop)
    assert (got.outcome, got.detail, got.pdf) == (CaptureOutcome.refused, LEADS_AWAY_DETAIL, None)
    assert reached == [], "the private server was never connected to"


@pytest.mark.integration
@pytest.mark.network
@pytest.mark.subprocess
@pytest.mark.slow
async def test_an_image_or_frame_that_redirects_to_a_private_address_does_not_load(
    site: tuple[TestServer, list[str]], private: tuple[TestServer, list[str]]
):
    server, _ = site
    _, reached = private
    got = await _local_capturer(server).capture(str(server.make_url("/leaky")), Viewport.desktop)
    # The page itself is public and is captured; what it tried to pull in from the private address is simply absent.
    assert got.outcome == CaptureOutcome.ok
    assert "Leaky page" in got.text
    assert reached == [], "neither the image nor the frame reached the private server"


@pytest.mark.integration
@pytest.mark.network
@pytest.mark.subprocess
@pytest.mark.slow
async def test_a_site_that_does_not_exist_is_recorded_as_not_answering(site: tuple[TestServer, list[str]]):
    server, _ = site

    async def no_such_host(host: str, port: int) -> str | None:
        raise OSError("no such host")

    capturer = BrowserCapturer(
        guard=_allow,
        reader=lambda: PageReader(guard=_allow, connector=aiohttp.TCPConnector(), timeout=5.0),
        pick=no_such_host,
    )
    got = await capturer.capture(str(server.make_url("/")), Viewport.desktop)
    # Not "refused": we would have opened it. The words are the ones for a site that is down.
    assert (got.outcome, got.detail, got.pdf) == (CaptureOutcome.http_error, NO_ANSWER_DETAIL, None)
