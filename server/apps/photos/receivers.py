"""What Photos does when something changes: connected with ctx.on in app.py while Photos is on.

- Contacts rows its people point at go (nilaya.sdk.signals): the people are unlinked or moved.
- A photo is saved or deleted: the cached library aggregates are stale (cache.py).
- Someone is given a library: the faces in it are grouped into their people (people.py)."""

from django.db import transaction

from .cache import bump
from .models import FacePerson


def contact_deleted(sender, owner, ids, **kwargs):
    """People linked to a deleted contact stay, with their own name."""
    FacePerson.objects.filter(owner=owner, contact_ref__in=ids).update(contact_ref=None)


def contacts_merged(sender, owner, ids, into, **kwargs):
    """People linked to the merged contacts are linked to `into`."""
    FacePerson.objects.filter(owner=owner, contact_ref__in=ids).update(contact_ref=into)


def photo_changed(**kwargs):
    bump()


def library_given(instance, created, **kwargs):
    if created:
        from .tasks import group_faces
        transaction.on_commit(lambda: group_faces.delay(instance.user_id))
