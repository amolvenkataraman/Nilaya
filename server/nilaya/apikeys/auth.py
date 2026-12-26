"""Ninja auth: an API key in `Authorization: Bearer nly_...` or `X-API-Key: nly_...`.

The app is taken from the URL (/api/v3/<app>/...) and the access level from the method
(GET/HEAD/OPTIONS = read), except for the lookups in READ_POSTS, which are POST only for their
body size, and the few changes in PHONE_POSTS, which a signed-in phone may make with its read-only key.
Keys never work for /api/v3/keys/ (no key can mint keys)."""

import datetime
import re

from django.utils import timezone
from ninja.errors import HttpError
from ninja.security import APIKeyHeader, HttpBearer

from nilaya import registry
from nilaya.users.auth_api import client_ip

from .models import ApiKey

SAFE = {"GET", "HEAD", "OPTIONS"}
READ_POSTS = {"photos/have"}  # POST lookups that change nothing (the body is too big for a query string)
# What the Photos phone app may change, though its key is read-only (Device.READ_ONLY_APPS): hearts, captions, and
# putting photos in Trash and taking them out again. All of it can be undone; nothing here deletes a file. A key
# someone made in Settings gets none of it from photos:read.
PHONE_POSTS = re.compile(r"photos/(favourite|delete|trash/restore|[0-9a-f-]{36}/caption)")


def _authenticate(request, token):
    key = ApiKey.from_token(token)
    if key is None:
        return None
    parts = request.path.split("/api/v3/", 1)[-1].strip("/").split("/")
    app = parts[0] if parts and parts[0] in registry.active.scopes else None
    if app is None:
        return None  # key management, docs, or unknown: session only
    write = request.method not in SAFE and not (request.method == "POST" and "/".join(parts) in READ_POSTS)
    from_phone = key.device_id and request.method == "POST" and PHONE_POSTS.fullmatch("/".join(parts))
    if not key.allows(app, write and not from_phone):
        raise HttpError(403, f"This API key doesn't have {app}:{'write' if write else 'read'} access")
    request.user = key.user
    now = timezone.now()
    if key.last_used_at is None or now - key.last_used_at > datetime.timedelta(minutes=1):
        ApiKey.objects.filter(pk=key.pk).update(last_used_at=now, last_used_ip=client_ip(request))
    return key


def allows_also(request, app, write=False):
    """Whether the request may also have `app`'s data (its write access with `write`), besides the app whose
    endpoint it called. A signed-in browser session may; a request made with an API key may when the key has that
    access too; a request from someone not signed in never may. For endpoints that leave the other app's part out
    instead of refusing (require_also refuses)."""
    if not request.user.is_authenticated:
        return False
    key = getattr(request, "auth", None)
    return not isinstance(key, ApiKey) or key.allows(app, write)


def require_also(request, app, write=False):
    """For endpoints that hand out another app's data (e.g. photo links from Places): an API key
    also needs that app's access. Signed-in browsers are unaffected."""
    if not allows_also(request, app, write):
        raise HttpError(403, f"This API key also needs {app}:{'write' if write else 'read'} access")


class BearerKey(HttpBearer):
    def authenticate(self, request, token):
        return _authenticate(request, token)


class HeaderKey(APIKeyHeader):
    param_name = "X-API-Key"

    def authenticate(self, request, key):
        return _authenticate(request, key)
