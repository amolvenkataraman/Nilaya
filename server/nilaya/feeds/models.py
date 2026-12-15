"""Private ICS feed URLs (subscribe from a phone's calendar app). The URL is the secret:
only its SHA-256 is stored, it's shown once, and it can be revoked."""

import uuid

from django.conf import settings
from django.db import models

from nilaya.tokens import HashedToken


class Feed(HashedToken):
    KIND = "f"            # f_<prefix>_<secret>: short, it sits in a URL
    SECRET_BYTES = 24
    KINDS = [("calendar", "Calendar events"), ("tasks", "Tasks with due dates")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feeds")
    kind = models.CharField(max_length=8, choices=KINDS)
    name = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    last_fetched_at = models.DateTimeField(null=True, blank=True)
    fetches = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def issue(cls, user, kind, name):
        token, stored = cls.mint()
        return cls.objects.create(user=user, kind=kind, name=name, **stored), token
