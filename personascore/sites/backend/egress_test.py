"""The egress proxy: which addresses it will connect to, and that it tunnels, forwards and refuses as it says.

The proxy is driven here as a browser drives it, over a plain socket, against small servers on this machine. The
default policy refuses those, so the proxy tests pass a policy of their own; the default policy is tested by
itself, with literal addresses and a faked name lookup, so nothing here needs the internet.
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
from collections.abc import AsyncIterator

import pytest

from personascore.sites.backend.egress import REFUSED, UNREACHABLE, VERDICT_HEADER, EgressProxy, public_address

pytestmark = [pytest.mark.unit, pytest.mark.network]


@pytest.mark.parametrize(
    ("host", "port", "why"),
    [
        ("127.0.0.1", 80, "this machine"),
        ("10.0.0.5", 443, "a private network"),
        ("169.254.169.254", 80, "the cloud metadata service"),
        ("::1", 443, "this machine, by IPv6"),
        ("93.184.216.34", 8080, "a public address, but not a web port"),
        ("93.184.216.34", 22, "a public address, but not a web port"),
    ],
)
async def test_the_default_policy_refuses_everything_but_public_web_addresses(host: str, port: int, why: str):
    assert await public_address(host, port) is None, why


async def test_the_default_policy_returns_the_public_address_it_checked():
    assert await public_address("93.184.216.34", 443) == "93.184.216.34"


async def test_a_name_with_any_private_address_is_refused_whole(monkeypatch: pytest.MonkeyPatch):
    # A hostile name server answers with a public address and a private one, hoping the connection uses the second.
    answers = {"mixed.example": ["93.184.216.34", "10.0.0.5"], "fine.example": ["93.184.216.34", "93.184.216.35"]}

    async def lookup(host: str, port: int, **_: object) -> list[tuple[object, ...]]:
        if host not in answers:
            raise socket.gaierror("no such host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port)) for address in answers[host]]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
    assert await public_address("mixed.example", 443) is None
    assert await public_address("fine.example", 443) == "93.184.216.34"
    with pytest.raises(OSError, match="no such host"):
        # Not a refusal: the caller reports a site that does not exist as one that did not answer.
        await public_address("unknown.example", 443)


@pytest.fixture
async def upstream() -> AsyncIterator[tuple[int, list[bytes]]]:
    """A server on this machine that records what it is sent and answers each connection once, then closes.

    Yields its port and the list of what arrived.
    """
    received: list[bytes] = []

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        received.append(await reader.read(65536))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    try:
        yield server.sockets[0].getsockname()[1], received
    finally:
        server.close()


async def _ask(proxy: EgressProxy, request: bytes, *, then: bytes = b"") -> bytes:
    """Send `request` to the proxy as a browser would, then `then` once it has answered, and read to the end."""
    reader, writer = await asyncio.open_connection("127.0.0.1", int(proxy.url.rsplit(":", 1)[1]))
    try:
        writer.write(request)
        await writer.drain()
        answer = b""
        if then:
            answer = await reader.readuntil(b"\r\n\r\n")
            writer.write(then)
            await writer.drain()
        async with asyncio.timeout(5):
            return answer + await reader.read(-1)
    finally:
        writer.close()


def _only(port: int):
    """A policy that allows one port on this machine, standing in for "public"."""

    async def pick(host: str, asked: int) -> str | None:
        return "127.0.0.1" if asked == port else None

    return pick


async def test_a_refused_tunnel_is_answered_403_and_never_connected(upstream: tuple[int, list[bytes]]):
    port, received = upstream

    async def nothing(host: str, asked: int) -> str | None:
        return None

    async with EgressProxy(nothing) as proxy:
        answer = await _ask(proxy, f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        assert answer.startswith(b"HTTP/1.1 403 ") and f"{VERDICT_HEADER}: {REFUSED}".encode() in answer
        assert proxy.refused == [f"127.0.0.1:{port}"]
    assert received == [], "the proxy made no connection to the refused address"


async def test_an_allowed_tunnel_passes_bytes_both_ways_untouched(upstream: tuple[int, list[bytes]]):
    port, received = upstream
    async with EgressProxy(_only(port)) as proxy:
        answer = await _ask(proxy, f"CONNECT site.example:{port} HTTP/1.1\r\n\r\n".encode(), then=b"opaque bytes")
    assert answer.startswith(b"HTTP/1.1 200 Connection established\r\n\r\n")
    assert answer.endswith(b"hello")
    assert received == [b"opaque bytes"], "what the browser sent inside the tunnel arrived as sent"


async def test_a_plain_get_is_forwarded_as_an_origin_request_without_the_proxy_headers(upstream: tuple[int, list[bytes]]):
    port, received = upstream
    request = (
        f"GET http://site.example:{port}/pricing?plan=team HTTP/1.1\r\nHost: site.example:{port}\r\n"
        "Proxy-Connection: keep-alive\r\nAccept: text/html\r\n\r\n"
    )
    async with EgressProxy(_only(port)) as proxy:
        answer = await _ask(proxy, request.encode())
    assert answer.endswith(b"hello")
    sent = received[0].decode()
    assert sent.startswith("GET /pricing?plan=team HTTP/1.1\r\n"), "the path alone, as a site expects it"
    assert f"Host: site.example:{port}\r\n" in sent and "Accept: text/html\r\n" in sent
    assert "Proxy-Connection" not in sent
    # One request per connection, so the next one (perhaps for another host) is judged afresh.
    assert "Connection: close\r\n" in sent


async def test_a_plain_get_to_a_refused_address_is_answered_403(upstream: tuple[int, list[bytes]]):
    port, received = upstream
    async with EgressProxy(_only(port + 1)) as proxy:
        answer = await _ask(proxy, f"GET http://127.0.0.1:{port}/admin HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        assert answer.startswith(b"HTTP/1.1 403 ") and f"{VERDICT_HEADER}: {REFUSED}".encode() in answer
    assert received == []


@pytest.mark.parametrize(
    "request_head",
    [
        "POST http://127.0.0.1:{port}/collect HTTP/1.1\r\nContent-Length: 1\r\n\r\nx",
        "GET /a/path/with/no/host HTTP/1.1\r\n\r\n",
        "nonsense\r\n\r\n",
    ],
)
async def test_anything_but_a_tunnel_or_a_plain_get_is_turned_down(upstream: tuple[int, list[bytes]], request_head: str):
    port, received = upstream
    async with EgressProxy(_only(port)) as proxy:
        answer = await _ask(proxy, request_head.format(port=port).encode())
    assert answer.startswith(b"HTTP/1.1 400 ")
    assert received == []


async def test_an_allowed_address_that_does_not_answer_is_a_bad_gateway():
    # A port nothing listens on: bind one, note it, and close it again.
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    port = holder.getsockname()[1]
    holder.close()
    async with EgressProxy(_only(port)) as proxy:
        answer = await _ask(proxy, f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\n\r\n".encode())
    assert answer.startswith(b"HTTP/1.1 502 ") and f"{VERDICT_HEADER}: {UNREACHABLE}".encode() in answer


async def test_a_host_that_does_not_exist_is_a_bad_gateway_and_not_a_refusal():
    async def no_such_host(host: str, asked: int) -> str | None:
        raise socket.gaierror("no such host")

    async with EgressProxy(no_such_host) as proxy:
        answer = await _ask(proxy, b"CONNECT gone.example:443 HTTP/1.1\r\n\r\n")
        assert answer.startswith(b"HTTP/1.1 502 ") and f"{VERDICT_HEADER}: {UNREACHABLE}".encode() in answer
        assert proxy.refused == []


async def test_closing_the_proxy_ends_the_tunnels_still_open(upstream: tuple[int, list[bytes]]):
    port, _ = upstream
    async with EgressProxy(_only(port)) as proxy:
        reader, writer = await asyncio.open_connection("127.0.0.1", int(proxy.url.rsplit(":", 1)[1]))
        # A request head that never finishes: the connection would otherwise sit until its timeout.
        writer.write(b"CONNECT site.example:443 HTTP/1.1\r\n")
        await writer.drain()
    # Either a clean end or a reset is the proxy hanging up; waiting out the timeout would be the failure.
    async with asyncio.timeout(5):
        with contextlib.suppress(ConnectionResetError):
            assert await reader.read(-1) == b"", "the proxy sent nothing more and hung up when it closed"
    writer.close()
