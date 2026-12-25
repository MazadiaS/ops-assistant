"""Requests to addresses that users typed in.

A webhook address could point back into our own network (the database, a cloud
metadata service). So the host is resolved here, every address is checked, and
the connection goes to exactly the address that was checked. Resolving again at
connect time would let a hostile DNS server answer differently the second time.
"""

import asyncio
import socket
from urllib.parse import urlsplit, urlunsplit

import httpx2 as httpx

from app.core.config import get_settings
from app.core.language import say
from app.core.network import ascii_host, is_public_address


class BlockedAddressError(Exception):
    """An address that we never call."""


class UnknownHostError(Exception):
    """Perhaps a mistake, perhaps the name server is having a bad moment."""


async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


async def checked_address(host: str, port: int) -> str:
    try:
        addresses = await _resolve(host, port)
    except (OSError, UnicodeError) as exc:
        raise UnknownHostError(say("The host {host} could not be found.", host=host)) from exc
    if not addresses:
        raise UnknownHostError(say("The host {host} could not be found.", host=host))
    if not get_settings().webhook_allow_private_hosts and not all(map(is_public_address, addresses)):
        raise BlockedAddressError(say("The address points into a private network."))
    return addresses[0]


async def post(url: str, body: bytes, headers: dict[str, str], *, verify: object = True) -> int:
    """POST and return the status code. Redirects are not followed and the answer is not read.

    Raises TimeoutError. The timeouts of httpx begin again with every byte, so a server that answers slowly
    enough could keep a worker busy for as long as it likes.
    """
    async with asyncio.timeout(get_settings().webhook_timeout_seconds):
        return await _post(url, body, headers, verify)


async def _post(url: str, body: bytes, headers: dict[str, str], verify: object) -> int:
    parts = urlsplit(url)
    host = ascii_host(parts.hostname or "")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    address = await checked_address(host, port)
    pinned = urlunsplit((parts.scheme, _netloc(address, port), parts.path or "/", parts.query, ""))
    async with (
        # trust_env=False: a proxy from the environment would do its own DNS lookup.
        httpx.AsyncClient(
            timeout=None,
            follow_redirects=False,
            trust_env=False,
            verify=verify,  # type: ignore[arg-type]
        ) as client,
        client.stream(
            "POST",
            pinned,
            content=body,
            headers={**headers, "Host": _netloc(host, parts.port)},
            # TLS still checks the certificate against the real host name.
            extensions={"sni_hostname": host},
        ) as response,
    ):
        return response.status_code


def _netloc(host: str, port: int | None) -> str:
    literal = f"[{host}]" if ":" in host else host
    return f"{literal}:{port}" if port else literal
