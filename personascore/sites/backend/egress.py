# pyright: strict
"""The capture browser's only way out: a forward proxy on this machine that connects to public addresses and nowhere else.

The browser's own request hook (browser.py) is not enough to keep a page away from private addresses, for two
reasons found by testing it:

- it is not called for the request a redirect leads to, so a public page, image or frame that answers "302, go to
  http://10.0.0.5/" would be followed there unseen, and a redirected page would end up in the capture;
- the browser resolves a host name itself when it connects, so a name checked a moment earlier can answer with a
  different, private address (DNS rebinding).

So every connection the browser makes goes through this proxy instead. For each one the proxy resolves the host,
refuses it unless every address is public and the port is a standard web port, and then connects to the very
address it checked. Redirects cannot get round it, because each hop is a new connection through here.

HTTPS arrives as `CONNECT host:port` and is piped through untouched (the browser and the site still speak TLS end
to end). Plain HTTP arrives as `GET http://host/path` and is forwarded one request per connection. Nothing else
is served.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Self
from urllib.parse import urlsplit

from personascore.general.backend.web.guard import is_public

log = logging.getLogger(__name__)

WEB_PORTS = (80, 443)
# How long a client may take to send its request head, and the proxy to reach the site.
HEAD_SECONDS = 10
CONNECT_SECONDS = 15
# How long closing the proxy waits for its last connections to drop.
CLOSE_SECONDS = 2
# Sent with the proxy's own answers, so the capturer can tell them from what a site said: "refused" when the
# address may not be reached, "unreachable" when it may but did not answer or does not exist.
VERDICT_HEADER = "X-Capture-Proxy"
REFUSED, UNREACHABLE = "refused", "unreachable"
_END = "Content-Length: 0\r\nConnection: close\r\n\r\n"
_REFUSED = f"HTTP/1.1 403 Forbidden\r\n{VERDICT_HEADER}: {REFUSED}\r\n{_END}".encode()
_UNREACHABLE = f"HTTP/1.1 502 Bad Gateway\r\n{VERDICT_HEADER}: {UNREACHABLE}\r\n{_END}".encode()
_BAD = f"HTTP/1.1 400 Bad Request\r\n{_END}".encode()
# Headers that are about the hop to the proxy, not the site; they are not passed on.
_HOP_HEADERS = ("proxy-connection", "proxy-authorization", "connection", "keep-alive")

Pick = Callable[[str, int], Awaitable[str | None]]
"""Decides whether a host and port may be connected to: the address to connect to, or None to refuse.

Raises OSError when the host cannot be found at all, which is the site's failure and not a refusal of ours.
"""


async def public_address(host: str, port: int) -> str | None:
    """The address to connect to for `host`, if the port is a web port and every address of the host is public.

    All of a name's addresses must be public: a name that mixes public and private ones is refused whole, since
    an attacker chooses which the next lookup returns. The address returned is one of those checked, and the
    proxy connects to it directly, so there is no second lookup to race. A name that does not resolve raises
    OSError (socket.gaierror).
    """
    if port not in WEB_PORTS:
        return None
    found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [str(info[4][0]) for info in found]
    if not addresses or not all(is_public(a) for a in addresses):
        return None
    return addresses[0]


class EgressProxy:
    """A forward proxy bound to loopback for the length of one capture. Use as `async with EgressProxy() as proxy`.

    `pick` exists so a test can let the browser reach a server on this machine; production code passes none and
    gets `public_address`.
    """

    def __init__(self, pick: Pick = public_address) -> None:
        self._pick = pick
        self._server: asyncio.Server | None = None
        self._connections: set[asyncio.Task[None]] = set()
        self._closing = False
        # What was refused, as "host:port", for the capture's record and for tests.
        self.refused: list[str] = []

    @property
    def url(self) -> str:
        """The proxy's address, as a browser's proxy setting takes it."""
        if self._server is None:
            raise RuntimeError("the proxy is not running")
        port: int = self._server.sockets[0].getsockname()[1]
        return f"http://127.0.0.1:{port}"

    async def __aenter__(self) -> Self:
        # Port 0: the system picks a free one, so two captures never collide. Loopback only: nothing off this
        # machine can use the proxy.
        self._server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        if self._server is None:
            return
        # A connection accepted in this very moment has no task yet to cancel; the flag makes it hang up at once.
        self._closing = True
        self._server.close()
        # Connections still open when the browser has gone are dropped, not waited for.
        for task in list(self._connections):
            task.cancel()
        await asyncio.gather(*self._connections, return_exceptions=True)
        # Waits for every connection to be gone, the late ones included. Bounded, so a stuck socket cannot hold
        # up a capture that has otherwise finished.
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(CLOSE_SECONDS):
                await self._server.wait_closed()
        self._server = None

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Track each connection's task so closing the proxy can end it."""
        task = asyncio.current_task()
        if task is not None:
            self._connections.add(task)
            task.add_done_callback(self._connections.discard)
        try:
            if not self._closing:
                await self._serve(reader, writer)
        except (ConnectionError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass  # the browser or the site hung up, or sent no usable request: nothing to do but close
        finally:
            writer.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Read one request head and either tunnel (CONNECT), forward (plain GET) or refuse."""
        async with asyncio.timeout(HEAD_SECONDS):
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
        request_line, *headers = head.rstrip("\r\n").split("\r\n")
        try:
            method, target, _version = request_line.split(" ", 2)
        except ValueError:
            writer.write(_BAD)
            return
        if method == "CONNECT":
            host, _, port_text = target.rpartition(":")
            await self._open(writer, reader, host.strip("[]"), port_text, opening=None)
        elif method == "GET" and target.lower().startswith("http://"):
            parts = urlsplit(target)
            path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
            kept = [h for h in headers if h.split(":", 1)[0].strip().lower() not in _HOP_HEADERS]
            # One request per connection: the next request may be for another host and must be judged afresh.
            opening = "\r\n".join([f"GET {path} HTTP/1.1", *kept, "Connection: close", "", ""]).encode("latin-1")
            await self._open(writer, reader, parts.hostname or "", str(parts.port or 80), opening=opening)
        else:
            # The capture only reads: nothing but GET is forwarded in the clear. (Inside a tunnel the browser's own
            # request hook aborts everything that is not a GET before it is sent.)
            writer.write(_BAD)

    async def _open(
        self,
        client: asyncio.StreamWriter,
        client_in: asyncio.StreamReader,
        host: str,
        port_text: str,
        *,
        opening: bytes | None,
    ) -> None:
        """Connect to the host if it may be reached, then pass bytes both ways until either side closes.

        `opening` is the rewritten request to send first when forwarding plain HTTP; None for a tunnel, which is
        acknowledged to the browser instead.
        """
        try:
            address = await self._pick(host, int(port_text)) if host and port_text.isdigit() else None
        except OSError:
            # No such host: the site's failure, reported as one, not as a refusal.
            client.write(_UNREACHABLE)
            return
        if address is None:
            self.refused.append(f"{host}:{port_text}")
            client.write(_REFUSED)
            return
        try:
            async with asyncio.timeout(CONNECT_SECONDS):
                # The checked address, not the name: no second lookup that could answer differently.
                site_in, site = await asyncio.open_connection(address, int(port_text))
        except (OSError, TimeoutError):
            client.write(_UNREACHABLE)
            return
        try:
            if opening is None:
                client.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                site.write(opening)
            await asyncio.gather(_pipe(client_in, site), _pipe(site_in, client))
        finally:
            site.close()


async def _pipe(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
    """Copy bytes from `source` to `sink` until the source ends, then close the sink so the other side ends too."""
    with contextlib.suppress(ConnectionError):
        while data := await source.read(65536):
            sink.write(data)
            await sink.drain()
    sink.close()
