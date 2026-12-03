import re
import secrets

from django.utils.http import url_has_allowed_host_and_scheme

# A run of slashes, backslashes, spaces and control characters at the start of a path. Browsers read
# "//host", "/\host" and "/\t/host" (they drop tabs and newlines) as another site.
_LEADING = re.compile(r"^[/\\\x00-\x20\x7f]+")


def random_characters(length: int = 32):
    """A URL-safe random string (profile picture file names)."""
    return secrets.token_urlsafe(length)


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
