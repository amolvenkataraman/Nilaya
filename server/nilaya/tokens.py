"""Bearer tokens stored hashed: API keys, phone device tokens, private feed links.

A token reads `<kind>_<8 hex>_<secret>`. The 8 hex are the public prefix, stored as is and shown in lists, so a
presented token is found in one indexed lookup; the whole token's SHA-256 is stored and compared in constant time.
Tokens are long random strings, so a fast hash is enough. The token itself is shown once and never stored.
"""

import hashlib
import hmac
import re
import secrets

from django.db import models

_TOKEN = re.compile(r"^([a-z]{1,3})_([0-9a-f]{8})_.+$")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class HashedToken(models.Model):
    """Subclasses set KIND (the token's first part) and have a `user` foreign key."""

    KIND = ""
    ACCEPTS = None        # first parts accepted when presented: a regular expression; default: KIND only
    SECRET_BYTES = 32

    prefix = models.CharField(max_length=16, unique=True)  # public part, shown in lists
    hashed = models.CharField(max_length=64)

    class Meta:
        abstract = True

    @classmethod
    def mint(cls):
        """A new token and the fields that store it: (token, {"prefix": ..., "hashed": ...})."""
        prefix = secrets.token_hex(4)
        token = f"{cls.KIND}_{prefix}_{secrets.token_urlsafe(cls.SECRET_BYTES)}"
        return token, {"prefix": prefix, "hashed": digest(token)}

    @classmethod
    def from_token(cls, token):
        """The live row for a presented token, or None."""
        m = _TOKEN.match(token or "")
        if not m or not (re.fullmatch(cls.ACCEPTS, m.group(1)) if cls.ACCEPTS else m.group(1) == cls.KIND):
            return None
        row = cls.objects.select_related("user").filter(prefix=m.group(2)).first()
        if row is None or not hmac.compare_digest(row.hashed, digest(token)) or not row.usable():
            return None
        return row

    def usable(self):
        return self.user.is_active
