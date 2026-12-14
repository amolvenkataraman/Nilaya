"""What the calendar does when another app's rows its events point at go (nilaya.sdk.signals): connected with ctx.on
in app.py while Calendar is on."""

from .models import Attendee, Event


def place_deleted(sender, owner, ids, **kwargs):
    """Events at a deleted place keep their location text but lose the place. Anyone's events: a public place can be
    on events of people other than its owner."""
    Event.objects.filter(place_ref__in=ids).update(place_ref=None)


def contact_deleted(sender, owner, ids, **kwargs):
    """Attendees who were a deleted contact stay, by name and email."""
    Attendee.objects.filter(contact_ref__in=ids).update(contact_ref=None)


def contacts_merged(sender, owner, ids, into, **kwargs):
    """Events the merged contacts attended now list `into`. Where both attended the same event, `into`'s row stays
    and the other goes."""
    both = Attendee.objects.filter(contact_ref=into).values("event_id")
    Attendee.objects.filter(contact_ref__in=ids, event_id__in=both).delete()
    Attendee.objects.filter(contact_ref__in=ids).update(contact_ref=into)

