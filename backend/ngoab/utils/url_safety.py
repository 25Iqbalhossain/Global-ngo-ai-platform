"""SSRF guard for server-side URL fetching (added for the unified platform).

The original WebAgent fetched whatever URL appeared in a user's message and followed redirects blindly.
Once the Web Agent is exposed to every signed-in user that would let anyone reach internal services
(cloud metadata endpoints, Redis, OpenSearch, localhost admin ports, ...). This module decides whether a
URL is safe to fetch: http(s) only, no credentials in the URL, and every address the host resolves to
must be a public IP.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeURL(ValueError):
    pass


def _is_public(ip: ipaddress._BaseAddress) -> bool:
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
        or ip.is_reserved or ip.is_unspecified
        or (isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"))  # CGNAT
    )


def assert_public_url(url: str, *, resolver=socket.getaddrinfo) -> None:
    """Raise UnsafeURL unless `url` is an http(s) URL whose host resolves only to public addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL("only http and https URLs are allowed")
    if parts.username or parts.password:
        raise UnsafeURL("credentials in URLs are not allowed")
    host = parts.hostname
    if not host:
        raise UnsafeURL("URL has no host")
    h = host.lower().rstrip(".")
    if h == "localhost" or h.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")) or "." not in h and not h.startswith("["):
        raise UnsafeURL("internal host names are not allowed")
    try:
        literal = ipaddress.ip_address(host)
        addrs = [literal]
    except ValueError:
        try:
            infos = resolver(host, parts.port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        except OSError as exc:
            raise UnsafeURL(f"cannot resolve host: {exc}") from exc
        addrs = []
        for info in infos:
            raw = info[4][0].split("%")[0]
            addrs.append(ipaddress.ip_address(raw))
    if not addrs:
        raise UnsafeURL("host did not resolve")
    for ip in addrs:
        if not _is_public(ip):
            raise UnsafeURL("URL resolves to a non-public address")


def is_public_url(url: str, **kw) -> bool:
    try:
        assert_public_url(url, **kw)
        return True
    except UnsafeURL:
        return False
