"""Two-step sign-in: after the password, a code from an authenticator app (TOTP, RFC 6238) or a recovery code.

- Turning it on (Settings): start() makes a key and keeps it, encrypted, in the session until confirm() gets a code
  from it. The key is shown only then, as a QR code drawn here (no outside service sees it) and as text. Stored, it
  is encrypted with settings.TWO_FACTOR_KEY (totp_key.txt), so a database dump or backup alone can't make codes.
- Each code works once: the newest accepted time step is kept, and codes from it or before are refused. Codes are
  compared in constant time.
- Recovery codes are shown once and stored as SHA-256 (about 50 random bits each, and useless without the password:
  a fast hash is fine, as for API keys). Each one works once, in place of a code.
- "Don't ask again on this browser": a signed cookie bound to the person, to when two-step sign-in was turned on and
  to their password, so turning it off, an admin's reset or a new password forgets every browser.
- Wrong codes are limited like wrong passwords (users/auth_api.py, check_code).

API keys, sync passwords and phones' device tokens are separate credentials and never ask for a code; a phone is
asked once, when it signs in (apikeys/devices.py). Numbers: settings.TWO_FACTOR.
"""

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time
from urllib.parse import quote, urlencode, urlsplit

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils.crypto import salted_hmac
from ninja.errors import HttpError

from .models import TwoFactor

log = logging.getLogger(__name__)
PENDING = "two_factor_pending"  # session key: the key being set up, encrypted
RECOVERY_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"  # no 0/o or 1/i/l to confuse
TRUST_SALT = "nilaya.users.two_factor.trust"


class Unavailable(HttpError):
    """No totp_key.txt, or not the one the keys were stored with."""

    def __init__(self):
        super().__init__(503, "Two-step sign-in isn't set up on this server yet. Ask the person who runs it.")


def conf(name):
    return settings.TWO_FACTOR[name]


def available():
    return bool(settings.TWO_FACTOR_KEY)


def of(user):
    """The person's TwoFactor row, or None while two-step sign-in is off."""
    try:
        return user.two_factor
    except TwoFactor.DoesNotExist:
        return None


# ---------------------------------------------------------------- the key, encrypted at rest

def _fernet():
    from cryptography.fernet import Fernet

    if not available():
        raise Unavailable
    # Any long random string can be the file: Fernet's own key is derived from it.
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.TWO_FACTOR_KEY.encode()).digest()))


def _seal(key):
    return _fernet().encrypt(key).decode()


def _unseal(sealed):
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(sealed)
    except InvalidToken:
        log.error("A two-step sign-in key can't be decrypted: totp_key.txt isn't the one it was stored with")
        raise Unavailable from None


# ---------------------------------------------------------------- codes

def code_at(key, step):
    """The code for one time step: HOTP (RFC 4226) with HMAC-SHA1, as every authenticator app does it."""
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** conf("digits")).zfill(conf("digits"))


def _matching_step(key, code, now=None):
    """The time step whose code this is, within drift_steps of now, or None. Every step is compared."""
    step, drift = int((time.time() if now is None else now) // conf("step_seconds")), conf("drift_steps")
    found = None
    for s in range(step - drift, step + drift + 1):
        if hmac.compare_digest(code_at(key, s), code):
            found = s
    return found


def _normalise(code):
    """As typed or pasted: "123 456", "ABCDE-FGHJK"."""
    return "".join(code.split()).replace("-", "").lower()


def _is_app_code(code):
    return code.isascii() and code.isdigit() and len(code) == conf("digits")


def _digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


def verify(two_factor, code, now=None):
    """"app" or "recovery" when the code is right (using it up), else None."""
    code = _normalise(code)
    if _is_app_code(code):
        step = _matching_step(_unseal(two_factor.secret), code, now)
        # One update with the condition: of two requests carrying the same code, only one gets through.
        if step is not None and TwoFactor.objects.filter(pk=two_factor.pk, last_step__lt=step).update(last_step=step):
            two_factor.last_step = step
            return "app"
        return None
    digest = _digest(code)
    with transaction.atomic():
        row = TwoFactor.objects.select_for_update().filter(pk=two_factor.pk).first()
        hashes = row.recovery_codes if row else []
        left = [h for h in hashes if not hmac.compare_digest(h, digest)]
        if len(left) == len(hashes):
            return None
        row.recovery_codes = left
        row.save(update_fields=["recovery_codes"])
    two_factor.recovery_codes = left
    return "recovery"


def new_recovery_codes(two_factor):
    """Replaces the person's recovery codes; returns the new ones, to show once."""
    codes = ["".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10)) for _ in range(conf("recovery_codes"))]
    two_factor.recovery_codes = [_digest(c) for c in codes]
    two_factor.save(update_fields=["recovery_codes"])
    return [f"{c[:5]}-{c[5:]}" for c in codes]


# ---------------------------------------------------------------- turning it on and off

def start(request):
    """A new key for request.user, kept in the session until confirm(); the QR code, the key as text and the
    otpauth:// link (for an authenticator app on the same phone)."""
    import segno

    key = secrets.token_bytes(20)  # 160 bits, RFC 4226's recommendation
    request.session[PENDING] = _seal(key)
    text = base64.b32encode(key).decode()
    issuer = conf("issuer")
    account = f"{request.user.username}@{urlsplit(settings.SITE_URL).hostname}"
    uri = f"otpauth://totp/{quote(f'{issuer}:{account}', safe=':@')}?" + urlencode(
        {"secret": text, "issuer": issuer, "digits": conf("digits"), "period": conf("step_seconds")})
    return {"key": " ".join(text[i:i + 4] for i in range(0, len(text), 4)), "uri": uri,
            "qr": segno.make(uri, error="m").svg_data_uri(border=2, dark="#000", light="#fff")}


def confirm(request, code):
    """Turns two-step sign-in on when the code comes from the key start() made. Returns the recovery codes, or None
    for a wrong code. The code's step counts as used, so it can't sign anyone in afterwards."""
    sealed = request.session.get(PENDING)
    code = _normalise(code)
    step = _matching_step(_unseal(sealed), code) if sealed and _is_app_code(code) else None
    if step is None:
        return None
    two_factor = TwoFactor.objects.create(user=request.user, secret=sealed, last_step=step)
    del request.session[PENDING]
    tell(request.user, "Two-step sign-in turned on",
         "Signing in on a new browser or phone now also asks for a code from your authenticator app.")
    return new_recovery_codes(two_factor)


def turn_off(user, by=""):
    """Turns two-step sign-in off; remembered browsers are forgotten with it. `by`: who reset it for the person (an
    admin), logged; empty when they did it themselves. False if it was already off."""
    deleted, _ = TwoFactor.objects.filter(user=user).delete()
    if not deleted:
        return False
    if by:
        log.warning("Two-step sign-in of %s reset by %s", user.username, by)
        tell(user, "Two-step sign-in was reset",
             f"{by} turned it off for you. Signing in needs only your password until you turn it on again in Settings.")
    else:
        tell(user, "Two-step sign-in turned off",
             "Signing in needs only your password now. If this wasn't you, change your password and turn it on again.")
    return True


def tell(user, title, body):
    from nilaya.notifications.service import Priority, notify

    notify(user, title, body, source="Security", url="/settings#set-2fa", priority=Priority.HIGH)


# ---------------------------------------------------------------- "Don't ask again on this browser"

def _trust_cookie(user):
    return f"nilaya_trust_{user.pk.hex[:12]}"  # one per person, for a browser the family shares


def _fingerprint(two_factor):
    user = two_factor.user
    return salted_hmac(TRUST_SALT, f"{user.pk}|{two_factor.enabled_on.isoformat()}|{user.password}").hexdigest()


def trust(response, two_factor):
    """Remember this browser for trust_days. Only the browser sign-in (/api/v3/auth/) reads the cookie."""
    response.set_cookie(_trust_cookie(two_factor.user), signing.dumps(_fingerprint(two_factor), salt=TRUST_SALT),
                        max_age=conf("trust_days") * 86400, path="/api/v3/auth/", secure=settings.SESSION_COOKIE_SECURE,
                        httponly=True, samesite="Lax")


def trusted(request, two_factor):
    value = request.COOKIES.get(_trust_cookie(two_factor.user))
    try:
        remembered = signing.loads(value, salt=TRUST_SALT, max_age=conf("trust_days") * 86400) if value else ""
    except signing.BadSignature:
        return False
    return isinstance(remembered, str) and hmac.compare_digest(remembered, _fingerprint(two_factor))
