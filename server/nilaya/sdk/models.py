"""Model bases shared by every app."""

from django.conf import settings
from django.db import models

from nilaya.ids import uuid7


def uuid_pk():
    """A UUID primary key, time-ordered for new rows (nilaya.ids)."""
    return models.UUIDField(primary_key=True, default=uuid7, editable=False, verbose_name="ID")


class Member(models.Model):
    """Someone's access to one shared thing (a calendar, a project, a library, an album): every app's member table
    has this shape. The subclass adds the thing's foreign key, a unique (thing, user) constraint and its own
    `role` choices. A person on a paired server is a users.User of kind "remote", so sharing with them needs
    nothing new."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="%(app_label)s_%(class)s")
    role = models.CharField(max_length=12)
    visible = models.BooleanField(default=True)  # shown in the member's own lists

    class Meta:
        abstract = True
