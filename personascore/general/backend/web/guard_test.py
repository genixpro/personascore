"""The address guard: which addresses the server may request, and that names pointing inward are refused."""

from __future__ import annotations

import socket

import pytest
from aiohttp.abc import AbstractResolver, ResolveResult

from personascore.general.backend.web.guard import NotPublicError, PublicResolver, UrlRefusedError, check_url, is_public

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("address", ["93.184.216.34", "8.8.8.8", "2606:4700:4700::1111", "::ffff:8.8.8.8"])
def test_public_addresses_are_public(address: str):
    assert is_public(address)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",  # loopback
        "10.0.0.5",  # private
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # link-local: the cloud metadata service
        "100.64.0.1",  # carrier-grade NAT
        "0.0.0.0",  # noqa: S104 -- the unspecified address, as data under test
        "224.0.0.1",  # multicast
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",  # loopback written as IPv6
        "::ffff:169.254.169.254",
        "not-an-address",
    ],
)
def test_inward_addresses_are_not_public(address: str):
    assert not is_public(address)


@pytest.mark.parametrize(
    "url",
    ["https://example.com/", "http://example.com/a?b=c#d", "https://example.com:443/x", "http://93.184.216.34/"],
)
def test_ordinary_web_addresses_pass(url: str):
    assert check_url(url) == url


@pytest.mark.parametrize(
    ("url", "why"),
    [
        ("file:///etc/passwd", "http and https"),
        ("ftp://example.com/", "http and https"),
        ("javascript:alert(1)", "http and https"),
        ("//example.com/", "http and https"),
        ("https:///path", "names no site"),
        ("https://user:pw@example.com/", "user name or password"),
        ("https://example.com:8443/", "standard web ports"),
        ("http://example.com:22/", "standard web ports"),
        ("http://example.com:99999/", "not a valid"),
        ("http://127.0.0.1/", "public internet"),
        ("http://169.254.169.254/latest/meta-data/", "public internet"),
        ("http://[::1]/", "public internet"),
        ("http://[::ffff:10.0.0.1]/", "public internet"),
        ("https://example.com/" + "a" * 2000, "too long"),
    ],
)
def test_other_addresses_are_refused_with_the_reason(url: str, why: str):
    with pytest.raises(UrlRefusedError, match=why):
        check_url(url)


class _Names(AbstractResolver):
    """A resolver that answers from a table, standing in for DNS."""

    def __init__(self, table: dict[str, list[str]]) -> None:
        self.table = table
        self.closed = False

    async def resolve(self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET) -> list[ResolveResult]:
        return [
            ResolveResult(hostname=host, host=address, port=port, family=family, proto=0, flags=0)
            for address in self.table.get(host, [])
        ]

    async def close(self) -> None:
        self.closed = True


async def test_a_name_with_only_public_addresses_resolves():
    resolver = PublicResolver(_Names({"example.com": ["93.184.216.34", "8.8.8.8"]}))
    assert [r["host"] for r in await resolver.resolve("example.com", 443)] == ["93.184.216.34", "8.8.8.8"]


@pytest.mark.parametrize(
    "addresses",
    [["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["93.184.216.34", "10.0.0.5"], []],
    ids=["loopback", "private", "metadata", "mixed", "nothing"],
)
async def test_a_name_with_any_inward_address_is_refused(addresses: list[str]):
    resolver = PublicResolver(_Names({"rebind.example": addresses}))
    with pytest.raises(NotPublicError):
        await resolver.resolve("rebind.example", 80)


async def test_closing_closes_the_wrapped_resolver():
    inner = _Names({})
    await PublicResolver(inner).close()
    assert inner.closed
