# pyright: strict
"""Render a static HTML file through synthetic requests with no live network."""

from __future__ import annotations

import argparse
import asyncio
import mimetypes
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from playwright.async_api import Route, async_playwright

from personascore.ontology.backend.enums import Viewport
from personascore.sites.backend.browser import CAPTURE_SECONDS, photograph
from personascore.sites.backend.capture import VIEWPORTS, Captured

ORIGIN = "https://preview.invalid"
_CSP = "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; base-uri 'none'"
_ASSET_TYPES = frozenset({".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif", ".ico", ".woff", ".woff2"})
_MAX_FILE = 10 * 1024 * 1024


def preview_path(entry: Path, url: str, request_type: str) -> Path | None:
    """Resolve only the entry or a supported bundled asset under the entry's directory."""
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc) != ("https", "preview.invalid"):
        return None
    # Resolve links before the containment check; HTML cannot read files outside its bundle.
    name = unquote(parts.path).lstrip("/")
    root = entry.parent.resolve()
    candidate = (root / name).resolve()
    if root not in candidate.parents or not candidate.is_file() or candidate.stat().st_size > _MAX_FILE:
        return None
    if request_type == "document":
        return candidate if candidate == root / entry.name else None
    return candidate if candidate.suffix.lower() in _ASSET_TYPES else None


async def capture_html(entry: Path, viewport: Viewport) -> Captured:
    """Serve static content through intercepted requests and photograph it like a public page."""
    if entry.suffix.lower() not in {".html", ".htm"}:
        raise ValueError("Choose an HTML or HTM file.")
    address = f"{ORIGIN}/{quote(entry.name)}"
    if preview_path(entry, address, "document") is None:
        raise ValueError("Choose a readable HTML file under 10 MiB.")

    # Fulfill synthetic requests from disk and abort everything else.
    async def serve(route: Route) -> None:
        path = await asyncio.to_thread(preview_path, entry, route.request.url, route.request.resource_type)
        if path is None or route.request.method != "GET":
            await route.abort()
            return
        media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        await route.fulfill(path=path, content_type=media_type, headers={"Content-Security-Policy": _CSP})

    # Offline Chromium prevents even speculative requests from reaching the network.
    width, height = VIEWPORTS[viewport]
    async with asyncio.timeout(CAPTURE_SECONDS), async_playwright() as pw:
        browser = await pw.chromium.launch(args=["--host-resolver-rules=MAP * ~NOTFOUND", "--disable-quic"])
        try:
            context = await browser.new_context(
                java_script_enabled=False,
                offline=True,
                service_workers="block",
                viewport={"width": width, "height": height},
                accept_downloads=False,
                reduced_motion="reduce",
            )
            await context.route("**/*", serve)
            page = await context.new_page()
            await page.goto(address, wait_until="load")
            return await photograph(browser, page, viewport, static=True)
        finally:
            await browser.close()


def main() -> None:
    """Render the requested local bundle into a private staging file for remote grading."""
    parser = argparse.ArgumentParser(description="Render a static HTML bundle for pscore.")
    parser.add_argument("entry", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("viewport", type=Viewport)
    args = parser.parse_args()
    rendered = asyncio.run(capture_html(args.entry, args.viewport))
    if rendered.pdf is None:
        parser.exit(1, (rendered.detail or "Could not render the HTML document.") + "\n")
    with args.output.open("xb") as stream:
        stream.write(rendered.pdf)


if __name__ == "__main__":
    main()
