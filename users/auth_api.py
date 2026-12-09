"""/api/v2/auth/: browser sign-in and sign-out for the React app (session cookie + CSRF).

These operations run without authentication (auth=None), so Ninja's session auth doesn't check CSRF
for them: each one checks it itself. API keys never sign in here; they're sent on every request.
"""

import functools
import ipaddress
import logging
import math
import time

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.http import JsonResponse
from ninja import Field, Router, Schema
from ninja.errors import HttpError
from ninja.utils import check_csrf

from Comptech.utils import local_path

router = Router(tags=["auth"])
log = logging.getLogger(__name__)

# Failed sign-ins are limited in two steps (check_credentials):
# 1. Per client address, across all usernames, so a few passwords tried on many names (password spraying)
#    hit a limit: 20 failures per fixed 15-minute window, then that address waits for the window to end.
#    Clients on the server's own networks (LOCAL_NETWORKS) are exempt: step 2 still covers them.
# 2. Per account, counted apart for local and remote addresses: from the 30th failure on, each one makes
#    the account wait (1, 2, 4 ... up to 60 minutes) before the next try from that side. It stops attackers
#    spread over many addresses, and they can't lock the owner out at home. The count is forgotten an hour
#    after the last failure, or on signing in.
IP_FAIL_LIMIT, IP_FAIL_WINDOW = 20, 15 * 60
USER_FAIL_LIMIT, USER_FAIL_WINDOW, USER_MAX_WAIT = 30, 60 * 60, 60 * 60
LOCAL_NETWORKS = [ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "::1/128",  # this machine
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",  # LAN (RFC 1918, IPv6 unique local)
    "169.254.0.0/16", "fe80::/10",  # link-local
    # Shared address space: what Tailscale and Headscale give devices on a tailnet. An ISP's carrier-grade
    # NAT uses it too, but translates it to a public address before anything reaches us.
    "100.64.0.0/10",
)]
_cache_down = False  # so a cache outage is logged once, not on every sign-in


class TooManyAttempts(HttpError):
    """429 with a Retry-After (seconds); views decorated with @retry_after send the header."""

    def __init__(self, message, retry_after):
        super().__init__(429, message)
        self.retry_after = retry_after


def retry_after(view):
    """Turns TooManyAttempts into a 429 that carries Retry-After (Ninja's error handler drops headers)."""
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except TooManyAttempts as exc:
            return JsonResponse({"detail": exc.message}, status=429, headers={"Retry-After": str(exc.retry_after)})
    return wrapper


def _address(ip):
    try:
        ip = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip  # ::ffff:192.168.1.5 is 192.168.1.5


def _is_proxy(ip):
    """True for one of settings.TRUSTED_PROXIES (nginx: loopback unless it runs elsewhere, e.g. in Docker)."""
    ip = _address(ip)
    return ip is not None and any(ip in ipaddress.ip_network(net, strict=False) for net in settings.TRUSTED_PROXIES)


def client_ip(request):
    """The caller's address. Behind nginx REMOTE_ADDR is the proxy and nginx sets X-Real-IP to the real one
    (overwriting anything the client sent); anyone else's X-Real-IP is never trusted. X-Forwarded-For isn't
    read at all: nginx appends to whatever the client sent, so its first entry can be anything."""
    ip = request.META.get("REMOTE_ADDR")
    if _is_proxy(ip):
        ip = request.META.get("HTTP_X_REAL_IP") or ip
    return ip


def is_local(ip):
    """True for a client on the server's own networks (LOCAL_NETWORKS). Never for a proxy's own address:
    a request that came through it without naming the client could be from anywhere."""
    address = _address(ip)
    return address is not None and not _is_proxy(ip) and any(address in net for net in LOCAL_NETWORKS)


def _csrf(request):
    if check_csrf(request) is not None:
        raise HttpError(403, "Your session expired. Reload the page and try again.")


def _user_fail_key(username, local):
    return f"login-fail-user:{'local' if local else 'remote'}:{username.strip().lower()[:150]}"


def _ip_fail_key(ip, now):
    """The current window's failure counter for a client address. An IPv6 client usually owns a whole /64,
    so that's the unit; the window number in the key makes old windows expire on their own."""
    ip = ip or ""
    try:
        if ipaddress.ip_address(ip).version == 6:
            ip = str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address)
    except ValueError:
        pass
    return f"login-fail-ip:{ip}:{int(now // IP_FAIL_WINDOW)}"


def _bump(key, timeout):
    """Add one to a counter, made with that timeout if missing. add + incr is atomic, so parallel guesses
    can't slip past a limit the way get-then-set did."""
    cache.add(key, 0, timeout)
    try:
        return cache.incr(key)
    except ValueError:  # it expired between the two calls
        cache.add(key, 1, timeout)
        return 1


def _minutes(seconds):
    n = max(1, math.ceil(seconds / 60))
    return f"{n} minute{'s' if n > 1 else ''}"


def _cache_failed():
    # The limits are a safety net, never a lock-out: with the cache down, sign-in goes on unlimited.
    global _cache_down
    if not _cache_down:
        _cache_down = True
        log.warning("Sign-in failure limits skipped: cache unavailable")


class LoginIn(Schema):
    username: str = Field(..., max_length=150)
    password: str = Field(..., max_length=4096)
    next: str = Field("", max_length=2048)


class LoginOut(Schema):
    next: str


def check_credentials(request, username, password):
    """The user for a username and password. Raises 429 while this client's address, then this account,
    has failed too often (the limits above), 400 if they're wrong. Only failures count. Shared by the
    browser sign-in and the phone sign-in (apikeys/devices.py); their views need @retry_after."""
    global _cache_down
    now, ip = time.time(), client_ip(request)
    local = is_local(ip)
    ip_key = None if local else _ip_fail_key(ip, now)
    user_key = _user_fail_key(username, local)
    try:
        ip_failures = cache.get(ip_key, 0) if ip_key else 0
        locked_until = cache.get(user_key + ":until", 0)
        _cache_down = False
    except Exception:
        _cache_failed()
        ip_failures = locked_until = 0
    if ip_failures >= IP_FAIL_LIMIT:
        wait = int(IP_FAIL_WINDOW - now % IP_FAIL_WINDOW) + 1  # until this window ends
        raise TooManyAttempts(f"Too many failed sign-ins from your network. Try again in {_minutes(wait)}.", wait)
    if locked_until > now:
        wait = math.ceil(locked_until - now)
        raise TooManyAttempts(f"Too many failed sign-ins to this account. Try again in {_minutes(wait)}.", wait)
    user = authenticate(request, username=username, password=password)
    if user is None:
        try:
            if ip_key:
                _bump(ip_key, IP_FAIL_WINDOW)
            failures = _bump(user_key, USER_FAIL_WINDOW)
            cache.touch(user_key, USER_FAIL_WINDOW)  # forgotten an hour after the last failure, not the first
            if failures >= USER_FAIL_LIMIT:
                wait = min(60 * 2 ** min(failures - USER_FAIL_LIMIT, 6), USER_MAX_WAIT)
                cache.set(user_key + ":until", now + wait, wait)
        except Exception:
            _cache_failed()
        raise HttpError(400, "Please enter a correct username and password. Passwords are case-sensitive.")
    try:
        # The per-address count stays: one good account mustn't wipe a spray's tally.
        cache.delete_many([user_key, user_key + ":until"])
    except Exception:
        pass
    return user


@router.post("/login", auth=None, response=LoginOut, summary="Sign in with a username and password (browser session)")
@retry_after
def sign_in(request, payload: LoginIn):
    _csrf(request)
    user = check_credentials(request, payload.username, payload.password)
    login(request, user)  # new session id and CSRF token
    return {"next": local_path(payload.next)}  # only a path on this site


@router.post("/logout", auth=None, response={204: None}, summary="Sign out of this browser")
def sign_out(request):
    _csrf(request)
    logout(request)
    return 204, None
