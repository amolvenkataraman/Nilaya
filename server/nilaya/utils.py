import contextlib
import re
import secrets

from django.utils.http import url_has_allowed_host_and_scheme

# A run of slashes, backslashes, spaces and control characters at the start of a path. Browsers read
# "//host", "/\host" and "/\t/host" (they drop tabs and newlines) as another site.
_LEADING = re.compile(r"^[/\\\x00-\x20\x7f]+")


def random_characters(length: int = 32):
    """A URL-safe random string (profile picture file names)."""
    return secrets.token_urlsafe(length)


def site_url(request):
    """This server's origin for links people open elsewhere (feed URLs, feed items): [site] url, else the request's."""
    from django.conf import settings
    return getattr(settings, "SITE_URL", "") or request.build_absolute_uri("/").rstrip("/")


def local_path(url, default="/"):
    """`url` as a path on this site, for redirects: its leading slashes and backslashes collapse to one
    ("//evil.com" becomes "/evil.com"). Anything else (a scheme or host, control characters) gives default."""
    url = (url or "").strip()
    if not url.startswith(("/", "\\")):
        return default
    url = _LEADING.sub("/", url)
    if any(ord(c) < 32 or ord(c) == 127 for c in url) or not url_has_allowed_host_and_scheme(url, allowed_hosts=None):
        return default
    return url


class CacheLock:
    """A lock held in the cache (Redis in production, so it holds across Celery workers) under a random token: only
    its holder releases or extends it, so a run that outlived its timeout can't free the lock another run has
    taken since. False when someone else holds it."""

    def __init__(self, key, seconds):
        self.key, self.seconds, self.token = key, seconds, secrets.token_hex(16)
        self.held = False

    def __bool__(self):
        return self.held

    def acquire(self):
        from django.core.cache import cache
        try:
            self.held = cache.add(self.key, self.token, self.seconds)
        except Exception:  # cache down: run without the lock (fail open), and touch nothing later
            self.held, self.key = True, None
        return self.held

    def _mine(self):
        from django.core.cache import cache
        return cache.get(self.key) == self.token

    def extend(self):
        """Push the timeout back to `seconds` from now, for runs longer than one timeout. False when the lock
        expired and someone else took it: the run should stop."""
        from django.core.cache import cache
        if not self.held or self.key is None:
            return self.held
        try:
            return self._mine() and cache.touch(self.key, self.seconds)
        except Exception:
            return True  # cache down for a moment: carry on, as acquire does

    def release(self):
        from django.core.cache import cache
        if not self.held or self.key is None:
            return
        try:
            # Read-then-delete isn't atomic, but holders extend long before the timeout, so the lock can't expire
            # (and be taken by another run) in between.
            if self._mine():
                cache.delete(self.key)
        except Exception:
            pass
        self.held = False


@contextlib.contextmanager
def cache_lock(key, seconds):
    """`with cache_lock(key, seconds) as lock:` holds `key` for at most `seconds` (a crashed run's lock expires by
    itself); `lock` is false when another run holds it. Fails open (true) when the cache is down: callers use it
    where an overlapping run is wasteful, or caught by other checks, rather than harmful."""
    lock = CacheLock(key, seconds)
    lock.acquire()
    try:
        yield lock
    finally:
        lock.release()
