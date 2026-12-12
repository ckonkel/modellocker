"""Which names the web UI answers to, and which addresses ModelLocker will fetch from."""
from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse

# Names nobody can register on the public internet, so nobody can point them at this server from a web page.
PRIVATE_SUFFIXES = (".local", ".localhost", ".lan", ".home", ".home.arpa", ".internal", ".intranet", ".corp",
                    ".private", ".test", ".example", ".invalid", ".ts.net")
HOST_REFUSED = ("ModelLocker doesn't recognise this address. Without a password it only answers to IP addresses, "
                "short names like http://nas:8770 and local names (.local, .lan, .home.arpa, .ts.net). To use a "
                "domain, set it as the address other machines use (MODELLOCKER_PUBLIC_URL), list it in "
                "MODELLOCKER_ALLOWED_HOSTS, or set a password.")


def _hostname(host: str) -> str:
    host = host.strip().lower()
    if host.startswith("["):
        return host[1:host.find("]")] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def host_allowed(host: str, public_url: str | None = None) -> bool:
    name = _hostname(host).rstrip(".")
    if not name:
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    if "." not in name or name.endswith(PRIVATE_SUFFIXES):
        return True
    allowed = {h.strip().lower() for h in os.environ.get("MODELLOCKER_ALLOWED_HOSTS", "").split(",") if h.strip()}
    if public_url:
        allowed.add((urlparse(public_url).hostname or "").lower())
    return name in allowed or "*" in allowed


# Cloud metadata services: never a model host, and reading them can hand out the machine's cloud credentials.
METADATA = {ipaddress.ip_address(a) for a in ("100.100.100.200", "fd00:ec2::254", "168.63.129.16")}


def blocked_address(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_link_local or addr in METADATA


class BlockedAddress(Exception):
    pass


def check_request(request) -> None:
    """httpx request hook: runs for every request and every redirect hop."""
    host = request.url.host
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return          # let the request itself fail with the usual error
    for info in infos:
        if blocked_address(info[4][0]):
            raise BlockedAddress(f"{host} points at {info[4][0]}, a link-local or cloud metadata address; "
                                 "ModelLocker won't fetch from there")
