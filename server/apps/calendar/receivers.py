"""What the calendar does when another app's rows its events point at go (nilaya.sdk.signals): connect() runs in
apps.CalendarConfig.ready()."""

from nilaya.sdk.signals import contact_deleted, contacts_merged, place_deleted

from .models import Attendee, Event


def _place_deleted(sender, owner, ids, **kwargs):
    """Events at a deleted place keep their location text but lose the place. Anyone's events: a public place can be
    on events of people other than its owner."""
    Event.objects.filter(place_ref__in=ids).update(place_ref=None)


def _contact_deleted(sender, owner, ids, **kwargs):
    """Attendees who were a deleted contact stay, by name and email."""
    Attendee.objects.filter(contact_ref__in=ids).update(contact_ref=None)


def _contacts_merged(sender, owner, ids, into, **kwargs):
    """Events the merged contacts attended now list `into`. Where both attended the same event, `into`'s row stays
    and the other goes."""
    both = Attendee.objects.filter(contact_ref=into).values("event_id")
    Attendee.objects.filter(contact_ref__in=ids, event_id__in=both).delete()
    Attendee.objects.filter(contact_ref__in=ids).update(contact_ref=into)


def connect():
    place_deleted.connect(_place_deleted, dispatch_uid="calendar.place_deleted")
    contact_deleted.connect(_contact_deleted, dispatch_uid="calendar.contact_deleted")
    contacts_merged.connect(_contacts_merged, dispatch_uid="calendar.contacts_merged")
