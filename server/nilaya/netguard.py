"""The one guard for outbound requests to user-supplied URLs: notification channels, calendar feeds and the like.

LAN destinations stay allowed (self-hosted ntfy, Gotify, Home Assistant, Nextcloud are the main use), but
never this machine (Django, Redis, Postgres listen on it), link-local/metadata addresses, or
unspecified, multicast and reserved ranges.

- resolve(url): check a URL's host; for a single request sent with allow_redirects=False.
- get(url): a streamed GET that follows redirects itself, checking every hop, and checks the address it actually
  connected to before anything is read (DNS rebinding).
"""

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import requests

REDIRECTS = (301, 302, 303, 307, 308)


class Blocked(Exception):
    """The URL is malformed, doesn't resolve, or points somewhere it may not. `reason` says which:
    invalid, unresolvable, forbidden, or unverified (a response whose source address couldn't be checked)."""

    def __init__(self, message, reason="forbidden"):
        super().__init__(message)
        self.reason = reason


def _is_own_address(ip):
    """True when `ip` is assigned to one of this machine's interfaces (binding to it succeeds)."""
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            s.bind((str(ip), 0))
        return True
    except OSError:
        return False


def is_forbidden(ip):
    ip = getattr(ip, "ipv4_mapped", None) or ip  # ::ffff:127.0.0.1 is 127.0.0.1
    return (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved
            or (ip.version == 4 and ip.packed[0] == 0) or _is_own_address(ip))


def lookup(host, port):
    """The addresses a host name resolves to, unchecked. Raises Blocked if it doesn't resolve."""
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError) as exc:  # gaierror is an OSError
        raise Blocked("unresolvable host", "unresolvable") from exc
    return {ipaddress.ip_address(info[4][0].split("%")[0]) for info in infos}


def resolve(url):
    """The addresses an http(s) URL's host resolves to, after refusing forbidden ones. Raises Blocked."""
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:  # e.g. a port out of range
        raise Blocked("invalid URL", "invalid") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Blocked("invalid URL", "invalid")
    addresses = lookup(parts.hostname, port)
    if not addresses or any(is_forbidden(ip) for ip in addresses):
        raise Blocked("forbidden address")
    return addresses


def check_peer(response):
    """Re-check the address a streamed `requests` response came from. The name is resolved again when connecting,
    so a DNS answer that changes between resolve() and the request (DNS rebinding) could reach this machine; the
    request has gone out by then, but its answer is never read. (Through an HTTP proxy, the proxy is the peer.)
    Mocked responses (tests) have no socket."""
    import urllib3
    if not isinstance(getattr(response, "raw", None), urllib3.response.HTTPResponse):
        return
    sock = getattr(getattr(response.raw, "_connection", None), "sock", None)
    if sock is None:  # a "Connection: close" answer: http.client let go of the connection, its reader still has the socket
        try:
            sock = response.raw._fp.fp.raw._sock
        except AttributeError:
            sock = None
    if sock is None:
        if response.raw.length_remaining:  # a body we can't vouch for
            response.close()
            raise Blocked("couldn't verify the source address", "unverified")
        return
    if is_forbidden(ipaddress.ip_address(sock.getpeername()[0].split("%")[0])):
        response.close()
        raise Blocked("forbidden address")


def get(url, *, max_redirects=5, **kwargs):
    """GET a user-supplied URL, streamed (read it with iter_content and close it): the host is checked before
    every hop, redirects are followed here (at most `max_redirects`), and the connected address is checked before
    the body is read. Raises Blocked, or requests' own errors (requests.TooManyRedirects)."""
    kwargs["stream"] = True
    for _ in range(max_redirects + 1):
        resolve(url)
        r = requests.get(url, allow_redirects=False, **kwargs)
        check_peer(r)
        if r.status_code in REDIRECTS and r.headers.get("Location"):
            url = urljoin(url, r.headers["Location"])
            r.close()
            continue
        return r
    raise requests.TooManyRedirects("Too many redirects")
