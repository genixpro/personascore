"""Resolving cited links: redirect links are asked where they lead, never followed, and only public pages come back."""

from __future__ import annotations

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from personascore.general.backend.web.links import is_provider_link, location_of, public_page, resolve_links

LINK = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQE"


@pytest.mark.unit
def test_only_the_provider_s_own_redirect_service_counts_as_a_redirect_link():
    assert is_provider_link(LINK)
    assert not is_provider_link("https://www.reddit.com/r/ProductManagement/comments/1/")
    assert not is_provider_link("http://vertexaisearch.cloud.google.com/grounding-api-redirect/A"), "not https"
    assert not is_provider_link("https://vertexaisearch.cloud.google.com.evil.example/grounding-api-redirect/A")
    assert not is_provider_link("https://vertexaisearch.cloud.google.com/other/A")
    assert not is_provider_link("https://[broken")


@pytest.mark.unit
def test_a_page_address_must_be_public_and_not_another_redirect_link():
    assert (
        public_page("https://userpilot.com/blog/mixpanel-vs-amplitude/")
        == "https://userpilot.com/blog/mixpanel-vs-amplitude/"
    )
    local = ("http://localhost/x", "http://intranet/wiki", "https://db.internal/", "https://printer.local/")
    for refused in (None, "", LINK, "http://10.0.0.5/admin", "file:///etc/passwd", "javascript:alert(1)", *local):
        assert public_page(refused) is None


@pytest.mark.unit
async def test_redirect_links_are_resolved_and_other_links_taken_as_they_are():
    asked: list[str] = []

    async def locate(url: str) -> str | None:
        asked.append(url)
        return {
            f"{LINK}1": "https://www.reddit.com/r/SaaS/comments/1/",
            f"{LINK}2": "http://169.254.169.254/latest/meta-data",  # a redirect service must not smuggle this in
            f"{LINK}3": None,
        }[url]

    direct = "https://justpricing.com/mixpanel-pricing"
    cited = [f"{LINK}1", f"{LINK}2", f"{LINK}3", direct, f"{LINK}1", "http://localhost/x"]
    resolved = await resolve_links(cited, locate=locate)
    assert resolved == {
        f"{LINK}1": "https://www.reddit.com/r/SaaS/comments/1/",
        f"{LINK}2": None,
        f"{LINK}3": None,
        direct: direct,
        "http://localhost/x": None,
    }
    assert sorted(asked) == [f"{LINK}1", f"{LINK}2", f"{LINK}3"], "each redirect link is asked once; other links never"


@pytest.mark.unit
async def test_nothing_to_resolve_asks_nothing():
    assert await resolve_links([]) == {}


@pytest.mark.component
@pytest.mark.network
async def test_a_redirect_is_read_from_its_location_and_never_followed():
    followed: list[str] = []

    async def redirect(request: web.Request) -> web.Response:
        raise web.HTTPFound("/the-page")

    async def page(request: web.Request) -> web.Response:
        followed.append(request.path)
        return web.Response(text="the page")

    async def plain(request: web.Request) -> web.Response:
        return web.Response(text="no redirect here")

    app = web.Application()
    app.router.add_get("/go", redirect)
    app.router.add_get("/the-page", page)
    app.router.add_get("/plain", plain)
    server = TestServer(app)
    await server.start_server()
    try:
        async with aiohttp.ClientSession() as session:
            assert await location_of(session, str(server.make_url("/go"))) == "/the-page"
            assert await location_of(session, str(server.make_url("/plain"))) is None, "not a redirect"
            assert await location_of(session, "http://127.0.0.1:9/") is None, "an unreachable service is no answer"
    finally:
        await server.close()
    assert followed == [], "the page a redirect names is never requested"
