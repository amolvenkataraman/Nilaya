"""The calendar feed (ctx.feed("calendar", build), apps/calendar/app.py): your visible calendars' events from 60 days
ago to 400 days ahead. Repeating events are sent once with RRULE/EXDATE (the subscribing app expands them);
cancelled events are left out. An event gets a COLOR only when it was given its own, different from its calendar's
(never when masked)."""

import datetime

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from nilaya.feeds import ics

from . import ical
from . import recurrence as rec
from .models import Event, Member
from .service import masked_for


def build(feed, request):
    now = timezone.now()
    subs = {s.calendar_id: s for s in Member.objects.filter(user=feed.user, visible=True, calendar__active=True)
            .select_related("calendar")}
    lo, hi = now - datetime.timedelta(days=60), now + datetime.timedelta(days=400)
    base = Event.objects.filter(calendar_id__in=list(subs)).exclude(status="cancelled").select_related(
        "calendar", "category")
    singles = base.filter(recurrence_parent__isnull=True, rrule="", start_at__gte=lo, start_at__lte=hi)
    series = list(base.filter(recurrence_parent__isnull=True, start_at__lte=hi).exclude(rrule="")
                  .filter(Q(recurrence_end__isnull=True) | Q(recurrence_end__gte=lo)))
    overrides = list(Event.objects.filter(recurrence_parent__in=[s.id for s in series])
                     .select_related("calendar", "category"))
    cancelled = {}
    for o in overrides:
        if o.status == "cancelled":
            cancelled.setdefault(o.recurrence_parent_id, []).append(rec.key(o.original_start))
    zones, bodies = {}, []

    parents = {s.id: s for s in series}

    def add(e, **kw):
        s = subs[e.calendar_id]
        src = parents.get(e.recurrence_parent_id, e)  # an override uses its series' zone (RECURRENCE-ID)
        name = src.time_zone or src.calendar.time_zone or settings.TIME_ZONE
        tz = rec.event_zone(src)
        if e.rrule or e.recurrence_parent_id:
            y = zones.setdefault(name, [tz, e.start_at.year, e.start_at.year])
            y[1] = min(y[1], e.start_at.year)
        masked = masked_for(e, feed.user, s.role)
        own = None if masked or e.colour == s.calendar.colour else e.colour  # only a colour of its own
        bodies.extend(ical.vevent(e, calendar_name=s.calendar.name, colour=own, tz=tz,
                                  tzid=name, stamp=e.updated_at or now, masked=masked, **kw))

    for e in singles.iterator():
        add(e)
    for e in series:
        add(e, extra_exdates=cancelled.get(e.id, ()))
    for o in overrides:
        if o.status != "cancelled":
            add(o)
    header = []
    for name, (tz, first, _) in zones.items():
        header += ical.vtimezone(name, tz, first, now.year + 10)
    return ics.calendar_text("Nilaya Calendar", header + bodies)
