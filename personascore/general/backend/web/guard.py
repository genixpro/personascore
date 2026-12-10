# pyright: strict
"""The guard between a web address someone handed us and the request the server makes for it.

The page reader opens addresses chosen by users and by the model, from inside our network. Without a guard, an
address such as `http://169.254.169.254/` or `http://localhost:8470/` would make the server read its own cloud
credentials or internal services and hand the answer back (server-side request forgery). Two checks close that:

- `check_url`, on every address before it is requested, including each redirect's target: http or https only, the
  default ports only, no embedded credentials, and no literal address that is not public;
- `PublicResolver`, at the moment of connecting: the name must resolve only to public addresses. Checking there,
  rather than resolving once beforehand, means a name that answers "public" to a check and "private" to the
  connection (DNS rebinding) has nothing to exploit: the addresses checked are the addresses connected to.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.resolver import ThreadedResolver

ALLOWED_PORTS = {None, 80, 443}
MAX_URL_LENGTH = 2000


class UrlRefusedError(ValueError):
    """The address may not be requested. The message says why, in words that can be shown to the user."""


class NotPublicError(OSError):
    """A host name resolved to an address that is not on the public internet."""


def is_public(address: str) -> bool:
    """Whether an IP address is on the public internet: not private, loopback, link-local, reserved or multicast."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    # An IPv4 address written as IPv6 (`::ffff:10.0.0.1`) is judged as the IPv4 address it reaches.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    # is_global excludes private, loopback, link-local (the cloud metadata address among them), carrier-grade NAT
    # and reserved ranges; multicast is excluded separately because some of it counts as global.
    return ip.is_global and not ip.is_multicast


def check_url(url: str) -> str:
    """Return `url` if the server may request it; raise UrlRefusedError otherwise.

    Says nothing about where a host *name* points: that is checked when connecting, by `PublicResolver`.
    """
    if len(url) > MAX_URL_LENGTH:
        raise UrlRefusedError("That address is too long.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as e:
        raise UrlRefusedError("That is not a valid web address.") from e
    if parts.scheme not in ("http", "https"):
        raise UrlRefusedError("Only http and https addresses can be read.")
    host = parts.hostname
    if not host:
        raise UrlRefusedError("That address names no site.")
    # `https://user:pass@host/` would send credentials the caller never meant us to hold.
    if parts.username is not None or parts.password is not None:
        raise UrlRefusedError("Addresses that carry a user name or password are not read.")
    if port not in ALLOWED_PORTS:
        raise UrlRefusedError("Only the standard web ports can be read.")
    # A literal address skips name resolution, so it is judged here; a name is judged when it is resolved.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return url
    if not is_public(host):
        raise UrlRefusedError("That address is not on the public internet.")
    return url


class PublicResolver(AbstractResolver):
    """Resolves host names for the page reader, refusing any name with an address that is not public.

    All of a name's addresses must be public: a name that mixes a public and a private address is refused whole,
    since which one a connection picks is not ours to choose.
    """

    def __init__(self, inner: AbstractResolver | None = None) -> None:
        self._inner = inner or ThreadedResolver()

    async def resolve(self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET) -> list[ResolveResult]:
        """The name's addresses, if every one of them is public; NotPublicError otherwise."""
        found = await self._inner.resolve(host, port, family)
        if not found or not all(is_public(result["host"]) for result in found):
            raise NotPublicError(f"{host} does not resolve to a public address")
        return found

    async def close(self) -> None:
        """Close the resolver this one wraps."""
        await self._inner.close()
