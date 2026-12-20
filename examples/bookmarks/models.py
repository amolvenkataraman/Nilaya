# SPDX-License-Identifier: MIT
"""One table: a person's bookmarks."""

from django.db import models
from django.utils import timezone

from nilaya.sdk.models import Owned


class Bookmark(Owned):  # id (a time-ordered UUID) and owner, from the SDK
    title = models.CharField(max_length=200)
    url = models.URLField(max_length=2000)
    note = models.TextField(blank=True, default="")
    tags = models.JSONField(default=list, blank=True)  # lower-case words (api.py TAG)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "-created_at"], name="bookmarks_owner_newest")]

    def __str__(self):
        return self.title
