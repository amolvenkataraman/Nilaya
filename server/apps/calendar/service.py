"""Calendar domain logic shared by the API, feeds and reminders:
range queries with recurrence expansion, occurrence ids, series edits (this /
following / all), roles and invite use."""

import datetime as dt
import logging
import uuid
from collections import defaultdict

from django.db import transaction
from django.db.models import Q

from . import recurrence as rec
from .models import EDITORS, Attendee, Event, EventReminder, Member

log = logging.getLogger(__name__)

# Copied from a series onto an override or a split-off series.
_NOT_COPIED = {"id", "rrule", "exdates", "rdates", "recurrence_end", "recurrence_parent", "original_start", "sync_id",
               "created_at", "updated_at"}


def overlapping(start, end):
    """Events overlapping [start, end); deadlines (no end) count at their start."""
    return Q(start_at__lt=end) & (Q(end_at__gt=start) | Q(end_at__isnull=True, start_at__gte=start))


def overlaps(e, start, end):
    return e.start_at < end and ((e.end_at is not None and e.end_at > start)
                                  or (e.end_at is None and e.start_at >= start))


def _sort_key(e):
    return (e.start_at, -(e.end_at or e.start_at).timestamp(), e.name)


def events_in_range(calendar_ids, start, end, *, include_cancelled=False, extra=None, limit=5000,
                    related=("calendar", "category")):
    """Single events, expanded occurrences and overrides overlapping [start, end), sorted.

    Singles come from one indexed range query; series are prefiltered with
    recurrence_end and expanded only inside the range."""
    base = Event.objects.filter(calendar_id__in=calendar_ids, recurrence_parent__isnull=True)
    if not include_cancelled:
        base = base.exclude(status="cancelled")
    singles = base.filter(overlapping(start, end), rrule="")
    out = list((singles.filter(extra) if extra is not None else singles).select_related(*related)
               .order_by("start_at", "-end_at", "name")[:limit])
    # Series are found without ``extra``: a changed occurrence that matches a filter (a search, busy
    # only) must be listed even when its series doesn't, and one that doesn't must still hide the
    # occurrence it replaced (else it shows up again at its old time).
    series_qs = base.exclude(rrule="").filter(start_at__lt=end).filter(
        Q(recurrence_end__isnull=True) | Q(recurrence_end__gt=start))
    series = list(series_qs.select_related(*related))
    # A changed occurrence moved past either end of its series lies outside the series' span, so
    # its series isn't prefiltered in: also find changed occurrences by their own time (they share
    # the series' calendar, so the calendar+start index serves it). Same single query.
    moved = Q(calendar_id__in=calendar_ids, recurrence_parent__isnull=False) & overlapping(start, end)
    if not include_cancelled:
        moved &= ~Q(recurrence_parent__status="cancelled")  # a cancelled series hides all of it
    overrides_qs = Event.objects.filter(moved | (Q(recurrence_parent__in=[s.id for s in series]) & (
        overlapping(start, end) | Q(original_start__gte=start - dt.timedelta(days=400), original_start__lt=end))))
    overrides = list(overrides_qs.select_related(*related))
    if series or overrides:
        shown = (None if extra is None or not overrides else
                 set(overrides_qs.filter(extra).values_list("id", flat=True)))
        skip = defaultdict(set)
        for o in overrides:
            skip[o.recurrence_parent_id].add(rec.key(o.original_start))
            if (overlaps(o, start, end) and (include_cancelled or o.status != "cancelled")
                    and (shown is None or o.id in shown)):
                o.series_id, o.override_id = o.recurrence_parent_id, o.id
                out.append(o)
        matching = ({s.id for s in series} if extra is None or not series else
                    set(series_qs.filter(extra).values_list("id", flat=True)))
        for s in series:
            if s.id not in matching:
                continue
            try:
                out.extend(rec.expand(s, start, end, rec.event_zone(s), skip[s.id]))
            except Exception:  # one bad stored rule must not break every listing (or the reminder job)
                log.exception("Skipped series %s with repeat rule %r", s.id, s.rrule)
        out.sort(key=_sort_key)
    return out[:limit]


# ---------------------------------------------------------------- ids

def parse_ident(ident):
    """'<uuid>' or '<uuid>:<original start ISO>' → (uuid, aware UTC datetime or None). ValueError on junk."""
    s = str(ident)
    if ":" in s and len(s) > 36 and s[36] == ":":
        return uuid.UUID(s[:36]), rec.parse_moment(s[37:])
    return uuid.UUID(s), None


def resolve(ident, qs=None):
    """(row, original_start). For an override's own uuid, returns its series and its original start. A changed
    occurrence left behind by a series that no longer repeats is its own row (original None), never the series:
    editing or deleting it must not edit or delete the whole event."""
    try:
        eid, original = parse_ident(ident)
    except (ValueError, TypeError):
        return None, None
    e = (qs if qs is not None else Event.objects).select_related("calendar").filter(id=eid).first()
    if e is not None and e.recurrence_parent_id and original is None:
        series = Event.objects.select_related("calendar").get(id=e.recurrence_parent_id)
        if not series.rrule:
            return e, None
        e, original = series, e.original_start
    if e is not None and original is not None and not e.rrule:
        left = override_for(e, original) if not e.recurrence_parent_id else None
        if left is not None:
            return left, None
        original = None  # a plain event addressed with a time: it's just the event
    return e, original


def override_for(series, original):
    return Event.objects.filter(recurrence_parent=series, original_start=original).first()


def occurrence_view(series, original):
    """What the occurrence looks like now: its override row, or the generated occurrence."""
    o = override_for(series, original)
    if o is not None:
        o.series_id, o.override_id = series.id, o.id
        return o
    return rec.occurrence_at(series, original, rec.event_zone(series))


# ---------------------------------------------------------------- series edits

def _clone(src, **changes):
    e = Event()
    for f in Event._meta.concrete_fields:
        if f.name not in _NOT_COPIED:
            setattr(e, f.attname, getattr(src, f.attname))
    e.custom_info = dict(src.custom_info or {})
    e.tags = list(src.tags or [])
    for k, v in changes.items():
        setattr(e, k, v)
    return e


def _copy_children(src, dst):
    EventReminder.objects.bulk_create([EventReminder(event=dst, minutes_before=r.minutes_before)
                                       for r in src.reminders.all()])
    Attendee.objects.bulk_create([Attendee(event=dst, contact_ref=a.contact_ref, user_id=a.user_id, name=a.name,
                                           email=a.email, rsvp=a.rsvp, is_organizer=a.is_organizer)
                                  for a in src.attendees.all()])


def make_override(series, original):
    """The override row for one occurrence (created from the series if needed)."""
    o = override_for(series, original)
    if o is not None:
        return o
    occ = rec.occurrence_at(series, original, rec.event_zone(series))
    if occ is None or rec.key(original) in (series.exdates or []):
        raise LookupError("No such occurrence")
    o = _clone(series, recurrence_parent=series, original_start=original, start_at=occ.start_at,
               end_at=occ.end_at, start_on=occ.start_on, end_on=occ.end_on)
    o.calendar = series.calendar
    o.save()
    return o


def lock_series(series):
    """Re-read a series' recurrence under a row lock (call inside a transaction): two quick edits of one series, like
    deleting two occurrences, would otherwise each save their own copy of its exdates and lose the other's."""
    fresh = Event.objects.select_for_update().only("rrule", "exdates", "rdates").get(pk=series.pk)
    series.rrule, series.exdates, series.rdates = fresh.rrule, fresh.exdates, fresh.rdates
    return series


def cancel_occurrence(series, original):
    """Delete one occurrence: an EXDATE on the series (and its override row goes)."""
    with transaction.atomic():
        lock_series(series)
        Event.objects.filter(recurrence_parent=series, original_start=original).delete()
        k = rec.key(original)
        if k not in (series.exdates or []):
            series.exdates = sorted(set(series.exdates or []) | {k})
            series.save(update_fields=["exdates"])


def split(series, original):
    """'This and following': end the series before ``original`` and start a new one there
    (Google's approach). Returns the new series, or the same one if ``original`` is its first."""
    tz = rec.event_zone(series)
    if original <= series.start_at:
        return series
    with transaction.atomic():
        lock_series(series)
        occ = rec.occurrence_at(series, original, tz)
        if occ is None:
            raise LookupError("No such occurrence")
        k = rec.key(original)
        p = rec.parts(series.rrule)
        rule = series.rrule
        if "COUNT" in p:
            done = rec.rule_count_before(series, tz, original)  # RDATEs don't count towards COUNT
            p["COUNT"] = str(max(1, int(p["COUNT"]) - done))
            rule = rec.join_parts(p)
        new = _clone(series, start_at=occ.start_at, end_at=occ.end_at, start_on=occ.start_on,
                     end_on=occ.end_on, rrule=rule,
                     exdates=[x for x in (series.exdates or []) if x >= k],
                     rdates=[x for x in (series.rdates or []) if x >= k])
        new.calendar = series.calendar
        new.save()
        series.exdates = [x for x in (series.exdates or []) if x < k]
        series.rdates = [x for x in (series.rdates or []) if x < k]
        series.rrule = rec.until_rule(series.rrule, original)
        series.save()
        Event.objects.filter(recurrence_parent=series, original_start__gte=original).update(recurrence_parent=new)
        _copy_children(series, new)
    return new


def shift_series(series, delta):
    """Move a series by ``delta`` (``series.start_at`` is already the new start): its exdates,
    rdates and changed occurrences move with it, by the same wall-clock amount in its zone, so
    their keys still match the occurrences when the move crosses a DST change (a week later can
    be 169 hours later)."""
    if not delta:
        return
    tz = rec.event_zone(series)
    naive = lambda m: m.astimezone(tz).replace(tzinfo=None)  # noqa: E731
    wall = naive(series.start_at) - naive(series.start_at - delta)
    move = lambda m: (naive(m) + wall).replace(tzinfo=tz).astimezone(rec.UTC)  # noqa: E731
    series.exdates = [rec.key(move(rec.parse_moment(x))) for x in (series.exdates or [])]
    series.rdates = [rec.key(move(rec.parse_moment(x))) for x in (series.rdates or [])]
    # One at a time, starting from the far end: moving by exactly one period would otherwise put an
    # override on its neighbour's not-yet-moved original_start (unique per series). The changed
    # occurrences' own times move too (else one renamed earlier stays behind, next to the moved one).
    order = "-original_start" if delta > dt.timedelta() else "original_start"
    days = dt.timedelta(days=round(wall / dt.timedelta(days=1)))
    cal_tz = series.calendar.tz
    for o in Event.objects.filter(recurrence_parent=series).order_by(order):
        if o.kind == "all_day" and o.start_on:  # dates are the truth; times are their local midnights
            sd, ed = o.start_on + days, (o.end_on or o.start_on + dt.timedelta(days=1)) + days
            times = {"start_on": sd, "end_on": ed, "start_at": rec.local_midnight(sd, cal_tz),
                     "end_at": rec.local_midnight(ed, cal_tz)}
        else:
            times = {"start_at": move(o.start_at), "end_at": move(o.end_at) if o.end_at else None}
        Event.objects.filter(pk=o.pk).update(original_start=move(o.original_start), **times)


def drop_stale_exceptions(series):
    """After a series' rule or times change for all (or following) occurrences: changed occurrences and EXDATEs that
    no longer fall on an occurrence are dropped, as Google does, instead of staying behind as ghosts (listed, but
    belonging to nothing). One that still matches keeps its changes. A series that no longer repeats keeps none.
    Sets series.exdates/rdates in memory (the caller saves the series)."""
    overrides = Event.objects.filter(recurrence_parent=series)
    if not series.rrule:
        overrides.delete()
        series.exdates, series.rdates = [], []
        return
    if not rec.well_formed(series.rrule):  # an old row's unusable rule: no occurrence would match, keep everything
        return
    tz = rec.event_zone(series)
    exists = lambda m: rec.occurrence_at(series, m, tz) is not None  # noqa: E731
    series.exdates = [k for k in series.exdates or [] if exists(rec.parse_moment(k))]
    stale = [pk for pk, original in overrides.values_list("pk", "original_start") if not exists(original)]
    Event.objects.filter(pk__in=stale).delete()


def rezone_calendar(cal, old_tz):
    """After a calendar's time zone changed (``cal`` has the new one): all-day events' times become the new zone's
    midnights (their dates are the truth), and series repeating in the calendar's zone (no zone of their own) move
    their exdates, rdates and changed occurrences to the same wall-clock occurrences in the new zone, as
    shift_series does for a move, so deleted and changed occurrences stay deleted and changed. Timed events keep
    their instants."""
    new_tz = cal.tz
    if str(new_tz) == str(old_tz):
        return
    naive = lambda m, tz: m.astimezone(tz).replace(tzinfo=None)  # noqa: E731
    midnight = lambda d: dt.datetime.combine(d, dt.time())  # noqa: E731
    with transaction.atomic():
        series = list(Event.objects.select_for_update().filter(calendar=cal, recurrence_parent__isnull=True,
                                                               time_zone="").exclude(rrule="").select_related("calendar"))
        for s in series:
            # The same occurrence = the same wall-clock distance from the series' start.
            all_day = s.kind == "all_day" and s.start_on
            old0 = midnight(s.start_on) if all_day else naive(s.start_at, old_tz)
            new0 = midnight(s.start_on) if all_day else naive(s.start_at, new_tz)
            move = lambda m: (new0 + (naive(m, old_tz) - old0)).replace(tzinfo=new_tz).astimezone(rec.UTC)  # noqa: E731
            s.exdates = [rec.key(move(rec.parse_moment(x))) for x in s.exdates or []]
            s.rdates = [rec.key(move(rec.parse_moment(x))) for x in s.rdates or []]
            s.calendar = cal
            s.save(update_fields=["exdates", "rdates"])  # recurrence_end and all-day times follow (normalize)
            rows = list(Event.objects.filter(recurrence_parent=s).order_by("original_start")
                        .values_list("pk", "original_start"))
            moved = [(pk, move(o)) for pk, o in rows]
            if moved and moved[0][1] > rows[0][1]:  # from the far end, so no key lands on one not yet moved
                moved.reverse()
            for pk, o in moved:
                Event.objects.filter(pk=pk).update(original_start=o)
        days = list(Event.objects.filter(calendar=cal, kind="all_day", start_on__isnull=False))
        for e in days:
            e.start_at = rec.local_midnight(e.start_on, new_tz)
            e.end_at = rec.local_midnight(e.end_on or e.start_on + dt.timedelta(days=1), new_tz)
        Event.objects.bulk_update(days, ["start_at", "end_at"], batch_size=500)


def delete_following(series, original):
    if original <= series.start_at:
        series.delete()
        return
    with transaction.atomic():
        lock_series(series)
        Event.objects.filter(recurrence_parent=series, original_start__gte=original).delete()
        series.rrule = rec.until_rule(series.rrule, original)
        series.save()


# ---------------------------------------------------------------- roles and invites

def subscription(user, calendar_id):
    return Member.objects.select_related("calendar").filter(user=user, calendar_id=calendar_id).first()


def role(sub):
    return sub.role if sub is not None else None


def join(user, invite):
    """Subscribe ``user`` through ``invite`` with its role. Returns (sub, error)."""
    err = invite.problem()
    if err:
        return None, err
    cal = invite.calendar
    with transaction.atomic():
        sub = Member.objects.filter(user=user, calendar=cal).first()
        if sub is not None:
            return sub, None
        if not invite.claim():
            return None, "Invite code has been used up"
        sub = Member.objects.create(user=user, calendar=cal, role=invite.role, colour=cal.colour)
    return sub, None


def sync_window(cal, now=None):
    """(start, end) of a calendar's sync window as aware datetimes in its zone."""
    from django.utils import timezone
    tz = cal.tz
    local = timezone.localtime(now or timezone.now(), tz)
    m = local.year * 12 + local.month - 1
    first = lambda months: dt.datetime(months // 12, months % 12 + 1, 1, tzinfo=tz)
    return first(m - cal.sync_past_months), first(m + cal.sync_future_months)


def visible_calendar_ids(user, include_hidden=False, include_inactive=False):
    subs = Member.objects.filter(user=user)
    if not include_inactive:
        subs = subs.filter(calendar__active=True)
    if not include_hidden:
        subs = subs.filter(visible=True)
    return subs


def event_access(e, role_):
    """What an owner or admin may change: "full"; "limited" for an event its calendar's source keeps up to date (only
    models.SYNCED_EDITABLE, the fields a sync never writes; a disconnected calendar's events are its own again); or
    "none" (anyone else, and every event of a subscribed or generated calendar)."""
    cal = e.calendar
    if role_ not in EDITORS or cal.kind != "own":
        return "none"
    return "limited" if e.sync_id and cal.source else "full"


def masked_for(e, user, role_):
    """A private event shows only as busy to everyone but the calendar's owner and admins: plain
    subscribers, visitors of a public calendar and anonymous users (role None). It doesn't depend on
    created_by, which synced and pre-migration events don't have."""
    return e.visibility == "private" and role_ not in EDITORS


# ---------------------------------------------------------------- input cleaning (both APIs)

def clean_tags(values):
    """Short strings, trimmed, case-insensitively unique, at most 20 of 32 characters."""
    out, seen = [], set()
    for v in values or []:
        t = " ".join(str(v).split())[:32]
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:20]


def clean_icon(value):
    from .models import ICONS
    if value in (None, ""):
        return ""
    if value not in ICONS:
        raise ValueError("Unknown icon (see /api/v3/calendar/icons)")
    return value


def clean_url(value):
    from urllib.parse import urlsplit
    if not value:
        return ""
    value = str(value).strip()
    u = urlsplit(value)
    if u.scheme not in ("http", "https") or not u.netloc or len(value) > 500:
        raise ValueError("The meeting link must be an http(s) URL")
    return value


def in_tags(e, tag):
    t = tag.strip().lower()
    return any(x.lower() == t for x in (e.tags or []))


# ---------------------------------------------------------------- for other apps

class CalendarService:
    """What Calendar offers other apps (services.get("calendar"): None while Calendar is off)."""

    def event(self, user, ident):
        """An event, or one occurrence of a series ('<series id>:<start>'), as the user sees it, for copying
        elsewhere (a task from an event): {"id": its ident, "name", "description", "start_at", "priority"}. None when
        the user can't see it, or it's someone else's private event (they see only "Busy")."""
        series, original = resolve(ident, Event.objects.filter(calendar__members__user=user))
        e = occurrence_view(series, original) if series is not None and original is not None else series
        if e is None or masked_for(e, user, role(subscription(user, e.calendar_id))):
            return None
        return {"id": e.ident(), "name": e.name, "description": e.description, "start_at": e.start_at,
                "priority": e.priority}
