"""Personal API keys for the API, scoped per app (read or write): the apps on this server ("scopes" in their
manifests, registry.active.scopes). A key's scopes for an app that's off are kept but grant nothing.

Tokens are stored hashed (nilaya/tokens.py)."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from nilaya import registry
from nilaya.tokens import HashedToken


class Device(HashedToken):
    """A phone signed in to the mobile apps. Each app on it holds its own ApiKey, limited to that app.
    The device token (kept on the phone, stored hashed here like a key) does one thing: get those app
    keys, so a second app doesn't ask for the password. Deleting a device revokes all of its keys."""

    KIND = "nld"
    READ_ONLY_APPS = {"photos"}  # the phone app shows the library; the little it may change is in auth.PHONE_POSTS

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devices")
    name = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)  # last time an app asked for a key

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"device:{self.id}"

    @classmethod
    def issue(cls, user, name):
        token, stored = cls.mint()
        return cls.objects.create(user=user, name=name, **stored), token

    def app_key(self, app):
        """A new key for one app on this device: access to that app (read-only for READ_ONLY_APPS, else
        write), plus reading the profile. It replaces the key that app had here, so reinstalling an app
        doesn't leave a stale one."""
        for key in self.keys.all():
            if {f"{app}:read", f"{app}:write"} & set(key.scopes):
                key.delete()
        self.last_used_at = timezone.now()
        self.save(update_fields=["last_used_at"])
        level = "read" if app in self.READ_ONLY_APPS else "write"
        return ApiKey.issue(self.user, f"{self.name} · {registry.active.scopes[app]}"[:64], [f"{app}:{level}", "me:read"],
                            device=self)

    @staticmethod
    def phone_apps():
        """Apps a phone can ask a key for: every app a key can be scoped to but the profile."""
        return [a for a in registry.active.scopes if a != "me"]


class ApiKey(HashedToken):
    KIND = "nly"
    ACCEPTS = r"[a-z]{3}"  # keys made before the rename to Nilaya had another 3-letter kind; the hash covers it

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_keys")
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="keys", null=True, blank=True)
    name = models.CharField(max_length=64)
    scopes = models.JSONField(default=list)  # e.g. ["tasks:write", "calendar:read"]
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_used_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "API key"

    def __str__(self):  # also the throttle identity
        return f"apikey:{self.id}"

    @classmethod
    def issue(cls, user, name, scopes, expires_at=None, device=None):
        token, stored = cls.mint()
        key = cls.objects.create(user=user, name=name, scopes=sorted(set(scopes)), expires_at=expires_at,
                                 device=device, **stored)
        return key, token

    def usable(self):
        return self.user.is_active and not (self.expires_at and self.expires_at <= timezone.now())

    def allows(self, app, write):
        if app not in registry.active.scopes:
            return False  # an app that's off: its scopes grant nothing
        return f"{app}:write" in self.scopes or (not write and f"{app}:read" in self.scopes)
