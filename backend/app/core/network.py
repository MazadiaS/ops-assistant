"""Which addresses belong to the internet, and which to somebody's own network."""

import ipaddress

import idna

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# All of IPv6 that has ever been given out for the internet. The rest is reserved, private or history.
_GLOBAL_UNICAST = ipaddress.ip_network("2000::/3")


def is_public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address):
        # IPv6 forms that carry an IPv4 address are judged by the IPv4 address.
        embedded = address.ipv4_mapped or address.sixtofour
        if embedded is None and address in _NAT64:
            embedded = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if embedded is not None:
            address = embedded
        elif address not in _GLOBAL_UNICAST:
            return False
    return address.is_global and not address.is_multicast


def address_block(value: str) -> str:
    """What a single connection has to itself. With IPv6 that is a network with more addresses than anybody can count,
    so counting attempts per address would count nothing."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return value
    if isinstance(address, ipaddress.IPv4Address):
        return value
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((address, 64), strict=False))


def ascii_host(host: str) -> str:
    """The name as DNS and HTTP know it: bücher.example is xn--bcher-kva.example.

    Raises UnicodeError (idna.IDNAError is one) if there cannot be such a host.
    """
    name = host if host.isascii() else idna.encode(host, uts46=True).decode()
    name.encode("idna")  # finds parts that are empty or too long
    return name


def is_plainly_private(host: str) -> bool:
    """What can be said without looking the name up. The real check happens when something is sent."""
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return not is_public_address(host)
    except ValueError:
        return False  # a name


def sounds_private(host: str) -> bool:
    """Whether this is a server of our own, judging by its name, such as "ollama" or "host.docker.internal"."""
    is_single_word = "." not in host and ":" not in host
    return is_plainly_private(host) or is_single_word or host.endswith((".internal", ".local", ".lan", ".home.arpa"))
