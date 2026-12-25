"""Signed media URLs: the scheme nginx's `secure_link_secret` checks (nginx.conf; localfiles.py locally).

A URL is /<prefix>/<md5(tail + SALT)>/<tail>. The tail is the file's path percent-encoded, plus the query
string if there is one, exactly as a client sends it: nginx hashes the raw request URI after the hash
segment, not the decoded $uri. The file is then looked up by the decoded path, without the query.

Encoding every character outside A-Z a-z 0-9 _ . - ~ and / means browsers, OkHttp and ExoPlayer send the
URL byte for byte as given, so a filename with a space, #, ?, % or accents works everywhere. Paths made of
those safe characters only (most camera files) give the same URL and hash as before encoding.
"""

import hashlib
import hmac
from urllib.parse import quote

from django.conf import settings


def _sign(tail):
    return hashlib.md5((tail + settings.SALT).encode()).hexdigest()  # noqa: S324 - nginx's scheme, not a password


def _tail(path, query=""):
    return quote(path, safe="/") + (f"?{query}" if query else "")


def signed_url(prefix, path, query=""):
    tail = _tail(path, query)
    return f"/{prefix}/{_sign(tail)}/{tail}"


def verify(signature, path, query=""):
    """For a request whose (decoded) path and raw query string are given: was this URL signed by us?"""
    return hmac.compare_digest(_sign(_tail(path, query)), signature)


def stored_signature(path):
    """The signature of `path` as written, not percent-encoded: what Photo.photo_hash and thumbnail_hash keep, for
    clients that build /<prefix>/<hash>/<path> URLs themselves from the stored hash and the raw path. The same as
    signed_url's for paths of safe characters only; others (e.g. Samsung's `20260723_000439(1).jpg`) differ, and
    changing what's stored would break those clients' links."""
    return _sign(path)


def thumb_path(photo):
    """The thumbnail's path under PRIVATE_ROOT (settings.THUMBNAIL_DIR), as /private/ URLs name it."""
    return f"photo_cache/thumbnail/{photo.id}.webp"


def thumb_url(photo):
    """The thumbnail. `?v=` changes whenever the thumbnail is made again (Photo.thumb_version), so the
    URL can be cached forever; thumbnails made once (almost all) have no query at all."""
    v = photo.thumb_version
    return signed_url("private", thumb_path(photo), f"v={v}" if v else "")


def file_url(photo):
    """The library file as ingested (the bytes `md5_hash` was taken of)."""
    return signed_url("photo_cdn", photo.get_path())


def live_url(photo):
    """The clip of a Live Photo (a file next to it), or of a motion photo (cut out of its file as it is sent:
    photos/live.py clip), or None."""
    if photo.live_filepath:
        return signed_url("photo_cdn", photo.get_path(photo.live_filepath))
    if photo.motion_size:
        return signed_url("photo_clip", photo.get_path(), f"start={photo.motion_start}&size={photo.motion_size}")
    return None


def view_url(photo):
    """What a browser shows: the library file, or for HEIF (which only Safari decodes), TIFF and RAW a JPEG of it made
    when asked for (photos/imaging.py as_jpeg)."""
    from .imaging import needs_jpeg
    path = photo.get_path()
    return signed_url("photo_view", path) if needs_jpeg(path) else file_url(photo)
