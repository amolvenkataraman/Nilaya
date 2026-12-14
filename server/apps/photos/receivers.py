"""What Photos does when Contacts rows its people point at go (nilaya.sdk.signals): connect() runs in
apps.PhotosConfig.ready()."""

from nilaya.sdk.signals import contact_deleted, contacts_merged

from .models import FacePerson


def _contact_deleted(sender, owner, ids, **kwargs):
    """People linked to a deleted contact stay, with their own name."""
    FacePerson.objects.filter(owner=owner, contact_ref__in=ids).update(contact_ref=None)


def _contacts_merged(sender, owner, ids, into, **kwargs):
    """People linked to the merged contacts are linked to `into`."""
    FacePerson.objects.filter(owner=owner, contact_ref__in=ids).update(contact_ref=into)


def connect():
    contact_deleted.connect(_contact_deleted, dispatch_uid="photos.contact_deleted")
    contacts_merged.connect(_contacts_merged, dispatch_uid="photos.contacts_merged")
