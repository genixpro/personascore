"""The real capturer: a headless Chromium that opens a public page, scrolls it, and prints the frames into a PDF.

This runs other people's pages in a browser on our side, so it is held to what a careful visitor does:

- robots.txt is honoured, under the agent name `personascore-capture`;
- the browser may only navigate and scroll: every request that is not a GET is aborted, downloads are refused,
  service workers and WebSockets are blocked and any window the page opens is closed;
- every connection the browser makes goes through the egress proxy (egress.py), which reaches public addresses
  only. That covers what the browser's own request hook cannot see: the targets of redirects, and a host name
  that resolves differently a moment after it was checked.

The capture job's network should still block private ranges where it is deployed, as a second line of defence.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from playwright.async_api import Browser, Page, Response, Route, WebSocketRoute, async_playwright
from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as BrowserTimeoutError

from personascore.general.backend.web.guard import UrlRefusedError, check_url
from personascore.general.backend.web.reader import PageOutcome, PageReader
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.sites.backend.capture import MAX_FRAMES, VIEWPORTS, Captured, frame_stops
from personascore.sites.backend.egress import REFUSED, VERDICT_HEADER, EgressProxy, Pick, public_address

ROBOT_NAME = "personascore-capture"
NAVIGATION_MS = 30_000
# The whole capture, navigation to PDF. A page that keeps a capture busy longer than this is recorded as failed.
CAPTURE_SECONDS = 120
# Statuses that mean "automated visitors are not welcome", as opposed to a broken page.
BLOCKED_STATUSES = (401, 403, 429)

REFUSED_DETAIL = "This address is not a public web page."
ROBOTS_DETAIL = "The site's robots.txt asks automated visitors not to open this page."
LEADS_AWAY_DETAIL = "The page leads to an address that is not a public web page."
NO_ANSWER_DETAIL = "The site did not answer."
# How Chromium reports an https connection the egress proxy would not or could not open.
_TUNNEL_FAILED = "ERR_TUNNEL_CONNECTION_FAILED"

# Run in the page before the frames are taken: load lazy images now, so frames lower down are not placeholders.
_SETTLE = """async () => {
    for (const image of document.images) image.loading = "eager";
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    await Promise.all([...document.images].map(i => i.complete ? undefined : new Promise(r => {
        i.addEventListener("load", r, {once: true}); i.addEventListener("error", r, {once: true});
        setTimeout(r, 5000);
    })));
    await document.fonts.ready;
    return document.documentElement.scrollHeight;
}"""
_SCROLL = """async (y) => {
    scrollTo({top: y, behavior: "instant"});
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
}"""


class RequestGate:
    """Decides, for each request a page starts, whether the browser may send it.

    This is the first of two checks. It sees the method, so it is what keeps a capture read-only, and it refuses
    an address the guard would never open before any connection is tried. It is not called for the target of a
    redirect; where a connection may go is enforced by the egress proxy.
    """

    def __init__(self, guard: Callable[[str], str]) -> None:
        self._guard = guard

    def allows(self, method: str, url: str) -> bool:
        """Whether a request with this method to this address may leave the browser."""
        # data: and blob: never leave the browser, so there is nothing to guard.
        if url.startswith(("data:", "blob:")):
            return True
        if method != "GET":
            return False
        try:
            self._guard(url)
        except UrlRefusedError:
            return False
        return True

    async def handle(self, route: Route) -> None:
        """Playwright's route handler: let an allowed request through and abort the rest."""
        if self.allows(route.request.method, route.request.url):
            await route.continue_()
        else:
            await route.abort()


class BrowserCapturer:
    """Captures pages with headless Chromium. One instance serves any number of captures; each starts a browser.

    `guard`, `reader` and `pick` exist so a test can capture from a local test server; production code passes none
    and gets the public-internet guard, reader and egress policy. `sandboxed=False` is for containers, where
    Chromium cannot set up its own sandbox and the container, with no credentials and no internal network, is one.
    """

    def __init__(
        self,
        *,
        guard: Callable[[str], str] = check_url,
        reader: Callable[[], PageReader] = PageReader,
        pick: Pick = public_address,
        sandboxed: bool = True,
        max_frames: int = MAX_FRAMES,
    ) -> None:
        self._guard, self._reader, self._pick = guard, reader, pick
        self._sandboxed, self._max_frames = sandboxed, max_frames

    async def capture(self, url: str, viewport: Viewport) -> Captured:
        """Capture `url` at `viewport`. A page that refuses is an outcome; a browser that breaks raises."""
        try:
            self._guard(url)
        except UrlRefusedError:
            return Captured(outcome=CaptureOutcome.refused, detail=REFUSED_DETAIL)
        if not await self._allowed_by_robots(url):
            return Captured(outcome=CaptureOutcome.refused_by_robots, detail=ROBOTS_DETAIL)
        # --disable-quic and the WebRTC policy keep the browser from sending anything that is not through the proxy.
        args = ["--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]
        if not self._sandboxed:
            args += ["--no-sandbox", "--disable-dev-shm-usage"]
        async with asyncio.timeout(CAPTURE_SECONDS), EgressProxy(self._pick) as proxy, async_playwright() as pw:
            # "<-loopback>" removes Chromium's built-in rule that addresses on this machine skip the proxy: with
            # it, a redirect to localhost goes to the proxy like everything else, and is refused there.
            browser = await pw.chromium.launch(args=args, proxy={"server": proxy.url, "bypass": "<-loopback>"})
            try:
                return await self._capture(browser, proxy, url, viewport)
            finally:
                await browser.close()

    async def _allowed_by_robots(self, url: str) -> bool:
        """Whether the site's robots.txt lets our capture agent open `url`. A site with no robots.txt allows it."""
        parts = urlsplit(url)
        async with self._reader() as reader:
            # min_chars=0: a robots.txt of two lines is complete, not "too little text to read".
            robots = await reader.open_page(f"{parts.scheme}://{parts.netloc}/robots.txt", min_chars=0)
        if robots.outcome != PageOutcome.ok:
            # No file, an empty one or an HTML error page: nothing is disallowed. A refusal to serve even robots.txt
            # (401, 403) is read as "keep out", as the robots convention says.
            return robots.outcome != PageOutcome.blocked
        parser = RobotFileParser()
        parser.parse(robots.text.splitlines())
        return parser.can_fetch(ROBOT_NAME, url)

    async def _capture(self, browser: Browser, proxy: EgressProxy, url: str, viewport: Viewport) -> Captured:
        width, height = VIEWPORTS[viewport]
        context = await browser.new_context(
            viewport={"width": width, "height": height},
            reduced_motion="reduce",
            device_scale_factor=1,
            accept_downloads=False,
            service_workers="block",
        )
        await context.route("**/*", RequestGate(self._guard).handle)
        # A socket is a channel the page could send on, and the request gate never sees it: none is opened.
        await context.route_web_socket("**/*", _refuse_socket)
        page = await context.new_page()

        # References to the closes in flight: the event loop holds tasks only weakly.
        closing: set[asyncio.Future[None]] = set()

        def close_others(other: Page) -> None:
            """Close any window the page opens: the capture is of this page only."""
            if other is not page:
                closed = asyncio.ensure_future(other.close())
                closing.add(closed)
                closed.add_done_callback(closing.discard)

        context.on("page", close_others)
        try:
            response = await _open(page, url)
        except BrowserError as e:
            if _TUNNEL_FAILED not in e.message:
                raise
            # Over https the browser only learns that the proxy opened no tunnel; the proxy knows whether it
            # refused the address (the page, or a redirect from it, leads somewhere private) or found nothing there.
            return _unreached(refused=bool(proxy.refused))
        status = response.status if response else None
        verdict = response.headers.get(VERDICT_HEADER.lower()) if response else None
        if verdict is not None:
            # The same over plain http, where the proxy's own answer reaches the browser as the response.
            return _unreached(refused=verdict == REFUSED)
        # An origin refusal can be reported only after distinguishing it from the proxy verdict above.
        if response is None or not response.ok:
            if status in BLOCKED_STATUSES:
                detail = f"The site turned the capture away (HTTP {status})."
                return Captured(outcome=CaptureOutcome.blocked, detail=detail, final_url=page.url)
            detail = f"The site answered with an error (HTTP {status})." if status else NO_ANSWER_DETAIL
            return Captured(outcome=CaptureOutcome.http_error, detail=detail, final_url=page.url)

        return await photograph(browser, page, viewport, max_frames=self._max_frames)


async def photograph(
    browser: Browser, page: Page, viewport: Viewport, *, max_frames: int = MAX_FRAMES, static: bool = False
) -> Captured:
    """Photograph an already loaded page using the shared frame and PDF rules."""
    width, height = VIEWPORTS[viewport]
    # A script-disabled document cannot schedule animation frames. Chromium flushes layout for the screenshot.
    height_script = "document.documentElement.scrollHeight" if static else _SETTLE
    scroll_script = '(y) => scrollTo({top: y, behavior: "instant"})' if static else _SCROLL
    page_height = int(await page.evaluate(height_script))
    stops, skipped = frame_stops(page_height, height, max_frames=max_frames)
    frames: list[bytes] = []
    # The stored cover and printed evidence derive from the same first frame.
    for y in stops:
        await page.evaluate(scroll_script, y)
        frames.append(await page.screenshot(animations="disabled"))
    text = await page.inner_text("body")
    pdf, cover = await _print(browser, frames, width, height)
    return Captured(
        outcome=CaptureOutcome.ok,
        final_url=page.url,
        pdf=pdf,
        cover=cover,
        text=text,
        frames=len(frames),
        frames_skipped=skipped,
        page_height=page_height,
    )


def _unreached(*, refused: bool) -> Captured:
    """The outcome when the egress proxy opened no connection for the page itself."""
    if refused:
        return Captured(outcome=CaptureOutcome.refused, detail=LEADS_AWAY_DETAIL)
    return Captured(outcome=CaptureOutcome.http_error, detail=NO_ANSWER_DETAIL)


async def _open(page: Page, url: str) -> Response | None:
    """Navigate to `url` and wait for the page to go quiet, or, for a page that never does, for its load event."""
    try:
        return await page.goto(url, wait_until="networkidle", timeout=NAVIGATION_MS)
    except BrowserTimeoutError:
        # Pages that keep a connection open never go idle; the load event is enough.
        return await page.goto(url, wait_until="load", timeout=NAVIGATION_MS)


async def _refuse_socket(socket: WebSocketRoute) -> None:
    """Close a WebSocket the page tries to open, before it connects anywhere."""
    await socket.close()


async def _print(browser: Browser, frames: list[bytes], width: int, height: int) -> tuple[bytes, bytes]:
    """One PDF with a page per frame, each exactly the size of the screen it was taken at.

    The frames are printed from a blank page of our own rather than the site's: its screen styles and sticky
    headers stay as photographed whatever its print stylesheet says, and this page loads nothing from the network.
    """
    printer = await (await browser.new_context()).new_page()
    images = "".join(f'<img src="data:image/png;base64,{base64.b64encode(f).decode()}">' for f in frames)
    style = f"@page{{size:{width}px {height}px;margin:0}}*{{margin:0}}img{{width:100%;display:block;break-after:page}}"
    await printer.set_content(f"<style>{style}</style>{images}")
    await printer.evaluate("() => Promise.all([...document.images].map(i => i.decode()))")
    cover = await printer.evaluate("""() => {
        const frame = document.images[0];
        const scale = 320 / Math.max(frame.naturalWidth, frame.naturalHeight);
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(frame.naturalWidth * scale);
        canvas.height = Math.round(frame.naturalHeight * scale);
        canvas.getContext('2d').drawImage(frame, 0, 0, canvas.width, canvas.height);
        return canvas.toDataURL('image/webp', 0.82).split(',')[1];
    }""")
    return await printer.pdf(prefer_css_page_size=True), base64.b64decode(cover)
