"""/api/v3/calendar/events: events and occurrences (create, edit with scope, duplicate, delete) and attendees."""

import datetime
import uuid
from typing import Literal, Optional

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from ninja import Field, Query, Router, Schema
from ninja.errors import HttpError

from nilaya import registry
from nilaya.text import plain
from nilaya.colours import HexColourOrEmpty
from nilaya.users import preferences
from nilaya.users.preferences import valid_zone
from nilaya.users.preferences import aware

from . import generators
from . import recurrence as rec
from . import service as svc
from .api_common import ICON, Scope, _bad, _sub
from .models import SYNCED_EDITABLE, Attendee, Category, Event, EventReminder, Member

router = Router()  # tags come from calendar.api_v2.router


# ---------------------------------------------------------------- events: schemas

class PlaceOut(Schema):
    id: str
    name: str
    lat: float
    lon: float
    latitude: float   # = lat
    longitude: float  # = lon


class EventOut(Schema):
    id: str                       # uuid, or "<series>:<original start>" for an occurrence
    series_id: Optional[str]      # the repeating event it belongs to
    override_id: Optional[str]    # the row holding this occurrence's changes, if any
    recurring: bool
    original_start: Optional[datetime.datetime]
    calendar_id: uuid.UUID
    name: str
    kind: Literal["event", "all_day", "deadline"]
    start_at: datetime.datetime
    end_at: Optional[datetime.datetime]
    start_on: Optional[datetime.date]   # all-day events: dates, end exclusive
    end_on: Optional[datetime.date]
    category_id: Optional[uuid.UUID]
    category: Optional[dict]              # {id, name, colour, icon}
    location: Optional[str]
    place: Optional[PlaceOut]             # the saved place (place_ref) it's at, when Places is on
    meeting_url: str
    description: str
    status: Literal["confirmed", "tentative", "cancelled"]
    transparency: Literal["busy", "free"]
    visibility: Literal["default", "public", "private"]
    colour: str                           # its own colour ("" = none)
    icon: str
    display_colour: str                   # event → category → your calendar colour → calendar colour
    tags: list[str]
    rrule: Optional[str]
    recurrence_text: str                  # "Every week on Mon, Wed until Dec 31, 2026" ("" = doesn't repeat)
    time_zone: str                        # the zone it repeats in (the event's own, else the calendar's)
    exdates: list[str]
    rdates: list[str]
    recurrence_end: Optional[datetime.datetime]
    priority: int                         # 0–20, as a task's: 15 and up remind as high priority
    created_at: datetime.datetime
    updated_at: datetime.datetime
    created_by: Optional[str]
    masked: bool = False                  # a private event you can only see as busy
    # What you may change: full; limited (it comes from its calendar's source: only GET /calendar/kinds'
    # synced_editable fields); none (no edit rights, or a subscribed or generated calendar's event)
    access: Literal["full", "limited", "none"]


class AttendeeOut(Schema):
    id: int
    contact_ref: Optional[uuid.UUID]
    user_id: Optional[str]
    name: str
    email: str
    rsvp: Literal["needs_action", "accepted", "declined", "tentative"]
    is_organizer: bool


class EventDetailOut(EventOut):
    reminders: list[int]          # minutes before; [] = the global reminder setting
    attendees: list[AttendeeOut]
    task_id: Optional[str] = None  # the task made from it (Tasks → from-event), if any


class EventIn(Schema):
    calendar_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=256)
    # default: all_day with start_on and no start_at; else a deadline without end_at, an event with one
    kind: Optional[Literal["event", "all_day", "deadline"]] = None
    start_at: Optional[datetime.datetime] = None
    end_at: Optional[datetime.datetime] = None  # none = a deadline (unless kind says otherwise)
    start_on: Optional[datetime.date] = None  # all-day events
    end_on: Optional[datetime.date] = None    # exclusive
    category_id: Optional[uuid.UUID] = None   # one of the calendar owner's (none = their default)
    location: Optional[str] = Field(None, max_length=256)
    place_ref: Optional[uuid.UUID] = None     # a saved place (Places)
    meeting_url: str = Field("", max_length=500)
    description: str = ""
    status: Literal["confirmed", "tentative", "cancelled"] = "confirmed"
    transparency: Optional[Literal["busy", "free"]] = None  # default: busy, deadlines free
    visibility: Literal["default", "public", "private"] = "default"
    colour: HexColourOrEmpty = ""
    icon: str = Field("", pattern=ICON)
    tags: list[str] = []
    time_zone: str = ""  # "" = the calendar's
    rrule: str = ""
    exdates: list[str] = []
    rdates: list[str] = []
    reminders: Optional[list[int]] = None  # minutes before; none = the global setting
    priority: int = Field(10, ge=0, le=20)


class EventPatch(Schema):
    calendar_id: Optional[uuid.UUID] = None
    name: Optional[str] = Field(None, min_length=1, max_length=256)
    kind: Optional[Literal["event", "all_day", "deadline"]] = None
    start_at: Optional[datetime.datetime] = None
    end_at: Optional[datetime.datetime] = None
    start_on: Optional[datetime.date] = None
    end_on: Optional[datetime.date] = None
    category_id: Optional[uuid.UUID] = None
    location: Optional[str] = Field(None, max_length=256)
    place_ref: Optional[uuid.UUID] = None
    meeting_url: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = None
    status: Optional[Literal["confirmed", "tentative", "cancelled"]] = None
    transparency: Optional[Literal["busy", "free"]] = None
    visibility: Optional[Literal["default", "public", "private"]] = None
    colour: Optional[HexColourOrEmpty] = None
    icon: Optional[str] = Field(None, pattern=ICON)
    tags: Optional[list[str]] = None
    time_zone: Optional[str] = None
    rrule: Optional[str] = None
    exdates: Optional[list[str]] = None
    rdates: Optional[list[str]] = None
    reminders: Optional[list[int]] = None
    priority: Optional[int] = Field(None, ge=0, le=20)


# ---------------------------------------------------------------- events: helpers

# What a private event shown only as busy (service.masked_for) leaves out: everything but its times, status and
# calendar. Its category, icon and colour say what it is ("Therapy"), its repeat rule and exceptions how it's kept;
# occurrences come expanded and their ids still name the series (recurring, series_id).
MASKED = {"name": "Busy", "description": "", "location": None, "place": None, "meeting_url": "", "tags": [],
          "category_id": None, "category": None, "colour": "", "icon": "", "rrule": None,
          "recurrence_text": "", "exdates": [], "rdates": [], "priority": 10, "created_by": None}


def places_for(events):
    """{place_ref: the place's output} for the events' saved places, in one query; {} while Places is off. A place
    that's gone (its ref not cleared yet) is left out."""
    refs = {e.place_ref for e in events if e.place_ref}
    if not refs or not registry.on("calendar.places"):
        return {}
    from apps.places.models import Place
    return {p.id: {"id": str(p.id), "name": p.name, "lat": float(p.latitude), "lon": float(p.longitude),
                   "latitude": float(p.latitude), "longitude": float(p.longitude)}
            for p in Place.objects.filter(id__in=refs).only("id", "name", "latitude", "longitude")}


def _event_out(e, role, member_colour="", detail=False, user=None, places=None):
    """An event as the API sends it. places: places_for() of the list it's in (looked up here when not given)."""
    masked = svc.masked_for(e, user, role)
    cat = e.category if e.category_id else None
    if places is None:
        places = places_for([e])
    series = e.series()
    occ = getattr(e, "is_occurrence", False) or bool(e.recurrence_parent_id)
    out = {
        "id": e.ident(), "series_id": str(series) if series else None,
        "override_id": str(e.id) if e.recurrence_parent_id else None, "recurring": bool(series),
        "original_start": e.original_start if occ else None, "calendar_id": e.calendar_id, "name": e.name,
        "kind": e.kind, "start_at": e.start_at, "end_at": e.end_at,
        "start_on": e.start_on, "end_on": e.end_on, "category_id": e.category_id,
        "category": cat.brief() if cat else None, "location": e.location, "place": places.get(e.place_ref),
        "meeting_url": e.meeting_url, "description": e.description, "status": e.status,
        "transparency": e.transparency, "visibility": e.visibility, "colour": e.colour, "icon": e.icon,
        "display_colour": e.display_colour(member_colour), "tags": e.tags or [], "rrule": e.rrule or None,
        "recurrence_text": rec.describe(e.rrule, rec.event_zone(e)) if e.rrule else "",
        "time_zone": e.time_zone or e.calendar.time_zone or settings.TIME_ZONE,
        "exdates": e.exdates or [], "rdates": e.rdates or [], "recurrence_end": e.recurrence_end,
        "priority": e.priority, "created_at": e.created_at, "updated_at": e.updated_at,
        "created_by": str(e.created_by_id) if e.created_by_id else None, "masked": masked,
        "access": svc.event_access(e, role),
    }
    if masked:
        out.update(MASKED, display_colour=e.display_colour(member_colour, masked=True))
    if detail and e._state.adding:  # a generated event: nothing is stored about it
        out.update(reminders=[], attendees=[], task_id=None)
    elif detail:
        src = e.recurrence_parent_id or e.pk  # occurrences share their series' reminders and attendees
        out["reminders"] = list(EventReminder.objects.filter(event_id=src).values_list("minutes_before", flat=True))
        out["attendees"] = [] if masked else [_attendee_out(a) for a in Attendee.objects.filter(event_id=src)]
        if user is not None and registry.on("calendar.tasks"):
            from apps.tasks.models import Task
            t = Task.objects.filter(owner=user, event_ref=out["id"]).values_list("id", flat=True).first()
            out["task_id"] = str(t) if t else None
    return out


def _out_for(user, e, detail=False):
    sub = Member.objects.filter(user=user, calendar_id=e.calendar_id).select_related("calendar").first()
    return _event_out(e, sub.role if sub else e.calendar.role_of(user), sub.colour if sub else "", detail, user)


def _aware_times(data, tz):
    for k in ("start_at", "end_at"):
        if data.get(k) is not None:
            data[k] = aware(data[k], tz)
    return data


def _resolve(user, event_id, editor=False):
    """(row, original_start, subscription) for an event id the user can see (404 otherwise)."""
    if editor and generators.parse_ident(event_id):
        raise HttpError(403, _READ_ONLY["generated"])
    e, original = svc.resolve(event_id, Event.objects.filter(calendar__members__user=user))
    if e is None:
        raise HttpError(404, "Event not found")
    sub = _sub(user, e.calendar_id, editor=editor)
    return e, original, sub


_READ_ONLY = {"subscribed": "A subscribed calendar's events come from its link: they can't be added, changed or deleted",
              "generated": "A generated calendar's events can't be added, changed or deleted"}


def _own(cal):
    """Only own calendars take new events (403 otherwise)."""
    if cal.kind != "own":
        raise HttpError(403, _READ_ONLY[cal.kind])


def _check_access(e, sub, need):
    """The user's access to the event ("full" or "limited"); 403 when it's less than ``need``."""
    access = svc.event_access(e, sub.role)
    if access == "none":
        _own(e.calendar)
        raise HttpError(403, "Read-only calendar")
    if access == "limited" and need == "full":
        raise HttpError(403, "This event comes from the calendar's source: it can't be moved or deleted here")
    return access


def _apply(e, data, user):
    """Copy validated payload fields onto an Event (not saved)."""
    cal = e.calendar
    tz = cal.tz
    try:
        if "calendar_id" in data and data["calendar_id"] != e.calendar_id:
            new_cal = _sub(user, data["calendar_id"], editor=True).calendar
            _own(new_cal)
            if e.category_id and new_cal.owner_id != cal.owner_id and "category_id" not in data:
                # Categories are the calendar owner's: theirs with the same starter key (whatever they renamed it
                # to), else theirs of the same name (made if missing).
                old = e.category
                Category.default_for(new_cal.owner_id)  # the starter set, the first time
                same = Category.objects.filter(owner_id=new_cal.owner_id, key=old.key).first() if old.key else None
                e.category = same or Category.objects.get_or_create(
                    owner_id=new_cal.owner_id, name=old.name, key="",
                    defaults={"colour": old.colour, "icon": old.icon})[0]
            e.calendar = cal = new_cal
            tz = cal.tz
        if data.get("name") is None:
            data.pop("name", None)  # required: null leaves it as it is
        for k in ("name", "location"):
            if k in data:
                setattr(e, k, plain(data[k]) if data[k] else data[k])
        if "description" in data:
            e.description = plain(data["description"] or "")
        if data.get("category_id") is not None:
            c = Category.objects.filter(id=data["category_id"], owner_id=cal.owner_id).first()
            if c is None:
                raise HttpError(400, "Unknown category (use one of the calendar owner's)")
            e.category = c
        if "place_ref" in data and registry.on("calendar.places"):  # Places off: there's no place to set
            from apps.places.models import Place
            if data["place_ref"] is not None and not Place.objects.filter(
                    Q(group__owner=user) | Q(group__public=True), id=data["place_ref"]).exists():
                raise HttpError(400, "Unknown place")
            e.place_ref = data["place_ref"]
        if "meeting_url" in data:
            e.meeting_url = svc.clean_url(data["meeting_url"])
        for k in ("status", "transparency", "visibility"):
            if data.get(k) is not None:
                setattr(e, k, data[k])
        if "colour" in data:
            e.colour = data["colour"] or ""
        if "icon" in data:
            e.icon = svc.clean_icon(data["icon"])
        if data.get("tags") is not None:
            e.tags = svc.clean_tags(data["tags"])
        if data.get("priority") is not None:
            e.priority = data["priority"]

        # time
        kind = data.get("kind")
        if kind is None and "end_at" in data and data["end_at"] is None and e.kind == "event":
            kind = "deadline"
        if kind is None and data.get("end_at") is not None and e.kind == "deadline":
            kind = "event"
        if "start_at" in data and data["start_at"] is not None:
            e.start_at = data["start_at"]
        if "end_at" in data:
            e.end_at = data["end_at"]
        if kind is not None:
            e.kind = kind
        if e.kind == "all_day":
            if data.get("start_on"):
                e.start_on = data["start_on"]
                e.end_on = data.get("end_on") or (e.end_on if e.end_on and e.end_on > e.start_on else None)
                e.start_at = rec.local_midnight(e.start_on, tz)
            elif data.get("end_on") and e.start_on:
                e.end_on = data["end_on"]
            elif "start_at" in data or "end_at" in data:
                e.start_on = e.end_on = None  # recompute from the datetimes
            if e.start_at is None:
                raise HttpError(400, "An all-day event needs start_on (or start_at)")
        elif e.kind == "deadline":
            e.end_at = None
        elif e.end_at is None and e.start_at is not None:
            e.end_at = e.start_at + datetime.timedelta(hours=1)
        if e.start_at is None:
            raise HttpError(400, "start_at is required")
        if e.end_at is not None and e.end_at < e.start_at:
            raise HttpError(400, "The end is before the start")
        if e.kind == "all_day" and e.end_on and e.start_on and e.end_on <= e.start_on:
            raise HttpError(400, "end_on is exclusive and must be after start_on")

        if data.get("time_zone") is not None:
            if data["time_zone"] and not valid_zone(data["time_zone"]):
                raise HttpError(400, "Unknown time zone")
            e.time_zone = data["time_zone"]
        if "rrule" in data and data["rrule"] is not None and not e.recurrence_parent_id:
            e.rrule = rec.normalize_rrule(data["rrule"], rec.event_zone(e))
        if data.get("exdates") is not None:
            e.exdates = rec.normalize_keys(data["exdates"], tz)
        if data.get("rdates") is not None:
            e.rdates = rec.normalize_keys(data["rdates"], tz)
    except ValueError as ex:
        _bad(ex)


def _set_reminders(e, minutes):
    if minutes is None:
        return
    clean = sorted({int(m) for m in minutes if 0 <= int(m) <= 40320})[:5]  # up to 5, at most 4 weeks
    EventReminder.objects.filter(event=e).exclude(minutes_before__in=clean).delete()
    have = set(EventReminder.objects.filter(event=e).values_list("minutes_before", flat=True))
    EventReminder.objects.bulk_create([EventReminder(event=e, minutes_before=m) for m in clean if m not in have])


def _save(e):
    try:
        e.save()
    except ValueError as ex:
        _bad(ex)


# ---------------------------------------------------------------- events

@router.get("/events", response=list[EventOut],
            summary="Events overlapping [start, end), repeating events expanded. Generated calendars only when asked for")
def list_events(request, start: datetime.datetime, end: datetime.datetime,
                calendar: list[uuid.UUID] = Query([]), include_hidden: bool = False, q: str = "", tag: str = "",
                include_cancelled: bool = False, include_inactive: bool = False):
    tz = preferences.zone(request.user)
    start, end = aware(start, tz), aware(end, tz)
    if end <= start or end - start > datetime.timedelta(days=400):
        raise HttpError(400, "Pick a range of up to 400 days")
    # Inactive (disabled) calendars stay out of the normal view, but asking for one by id, or with
    # include_inactive, shows its events (to look something up before re-enabling it). Generated calendars are
    # listed only by id (calendar=…), so a slow one never holds up the rest.
    subs = svc.visible_calendar_ids(request.user, include_hidden=include_hidden or bool(calendar),
                                    include_inactive=include_inactive or bool(calendar)).select_related("calendar")
    subs = subs.filter(calendar_id__in=calendar) if calendar else subs.exclude(calendar__kind="generated")
    subs = {s.calendar_id: s for s in subs}
    stored = [i for i, s in subs.items() if s.calendar.kind != "generated"]
    extra = Q(name__icontains=q) if q else None
    events = svc.events_in_range(stored, start, end, include_cancelled=include_cancelled, extra=extra) if stored else []
    made = [e for s in subs.values() if s.calendar.kind == "generated" for e in generators.events(s.calendar, start, end)
            if q.lower() in e.name.lower()]
    if made:
        events = sorted(events + made, key=svc._sort_key)
    if tag:
        events = [e for e in events if svc.in_tags(e, tag)]
    # q and tag only match what the caller can see: a masked event ("Busy", no tags) never matches,
    # or a search could spell out a private title letter by letter.
    shown = [(e, subs[e.calendar_id]) for e in events]
    shown = [(e, s) for e, s in shown if not ((q or tag) and svc.masked_for(e, request.user, s.role))]
    places = places_for([e for e, _ in shown])
    return [_event_out(e, s.role, s.colour, places=places) for e, s in shown]


@router.post("/events", response={201: EventDetailOut})
def create_event(request, payload: EventIn):
    sub = _sub(request.user, payload.calendar_id, editor=True)
    _own(sub.calendar)
    data = payload.dict()
    if data["start_at"] is None and data["start_on"] is None:
        raise HttpError(400, "start_at (or start_on for an all-day event) is required")
    if data["kind"] is None and data["start_on"] and data["start_at"] is None:
        data["kind"] = "all_day"
    _aware_times(data, sub.calendar.tz)
    e = Event(calendar=sub.calendar, created_by=request.user)
    if data["transparency"] is None:
        data.pop("transparency")  # model default: busy, deadlines free
    _apply(e, data, request.user)
    with transaction.atomic():
        _save(e)
        _set_reminders(e, data.get("reminders"))
    return 201, _event_out(e, sub.role, sub.colour, detail=True)


@router.get("/events/{event_id}", response=EventDetailOut, summary="One event or occurrence")
def get_event(request, event_id: str):
    gen = generators.parse_ident(event_id)
    if gen:
        sub = _sub(request.user, gen[0])
        e = generators.find(sub.calendar, gen[1]) if sub.calendar.kind == "generated" else None
        if e is None:
            raise HttpError(404, "Event not found")
        return _event_out(e, sub.role, sub.colour, detail=True, user=request.user)
    e, original, sub = _resolve(request.user, event_id)
    if original is not None:
        e = svc.occurrence_view(e, original)
        if e is None:
            raise HttpError(404, "No such occurrence")
    return _event_out(e, sub.role, sub.colour, detail=True, user=request.user)


def _shift_data(data, occ, series):
    """Turn an occurrence's new times into the series' new times (same offset), for scope=all."""
    delta = datetime.timedelta()
    if data.get("start_at") is not None:
        delta = data["start_at"] - occ.start_at
        length = (data["end_at"] - data["start_at"]) if data.get("end_at") is not None else (
            (occ.end_at - occ.start_at) if occ.end_at else None)
        data["start_at"] = series.start_at + delta
        if "end_at" in data or length is not None:
            data["end_at"] = data["start_at"] + length if length is not None else None
    elif data.get("end_at") is not None and occ.end_at is not None:
        data["end_at"] = series.start_at + (data["end_at"] - occ.start_at)
    if data.get("start_on") and occ.start_on:
        days = data["start_on"] - occ.start_on
        length = ((data["end_on"] - data["start_on"]) if data.get("end_on")
                  else (occ.end_on - occ.start_on))
        data["start_on"] = series.start_on + days
        data["end_on"] = data["start_on"] + length
        delta = datetime.timedelta(days=days.days)
    return delta


_NON_TIME = ("name", "description", "location", "category_id", "place_ref", "meeting_url",
             "transparency", "visibility", "colour", "icon", "tags")
# Changes that can leave a series' exceptions off its occurrences (shift_series re-keys a plain move first)
_REPEAT = {"rrule", "rdates", "start_at", "end_at", "start_on", "end_on", "kind", "time_zone"}


@router.patch("/events/{event_id}", response=EventDetailOut,
              summary="Edit; for repeating events scope = this (one occurrence), following or all")
def update_event(request, event_id: str, payload: EventPatch, scope: Optional[Scope] = None):
    e, original, sub = _resolve(request.user, event_id, editor=True)
    data = _aware_times(payload.dict(exclude_unset=True), e.calendar.tz)
    if data.get("calendar_id") == e.calendar_id:
        data.pop("calendar_id")
    if _check_access(e, sub, "limited") == "limited":
        locked = sorted(set(data) - SYNCED_EDITABLE)
        if locked:
            raise HttpError(403, f"Set by the calendar's source: {', '.join(locked)}. A synced event takes only "
                                 f"{', '.join(sorted(SYNCED_EDITABLE))}")
        if e.rrule and (scope == "following" or (original is not None and scope != "all"
                                                 and svc.override_for(e, original) is None)):
            raise HttpError(403, "This series comes from the calendar's source: change all of its events")
    reminders = data.pop("reminders", None)
    if "calendar_id" in data and data["calendar_id"] != e.calendar_id and (original is not None or e.rrule):
        if original is not None and (scope or "this") == "this":
            raise HttpError(400, "Move the whole series (scope=all) to change its calendar")
    if not e.rrule:  # a plain event
        _apply(e, data, request.user)
        with transaction.atomic():
            _save(e)
            _set_reminders(e, reminders)
        return _out_for(request.user, e, detail=True)

    scope = scope or ("this" if original is not None else "all")
    if scope in ("this", "following") and original is None:
        raise HttpError(400, "Pass an occurrence id (<series>:<start>) for scope=this/following")
    with transaction.atomic():
        svc.lock_series(e)  # a concurrent occurrence delete's EXDATE isn't overwritten by this save
        if scope == "this":
            try:
                o = svc.make_override(e, original)
            except LookupError:
                raise HttpError(404, "No such occurrence")
            data.pop("rrule", None)
            _apply(o, data, request.user)
            _save(o)
            return _out_for(request.user, o, detail=True)
        # times sent for an occurrence move the series by the same offset
        occ = rec.occurrence_at(e, original, rec.event_zone(e)) if original is not None else e
        if occ is None:
            raise HttpError(404, "No such occurrence")
        if scope == "following":
            if data.get("rrule") and rec.parts(data["rrule"]) == rec.parts(e.rrule or ""):
                data.pop("rrule")  # an unchanged rule from the form must not undo split()'s adjusted COUNT
            try:
                e = svc.split(e, original)
            except LookupError:
                raise HttpError(404, "No such occurrence")
        before = e.start_at
        if occ is not e:
            _shift_data(data, occ, e)
        _apply(e, data, request.user)
        svc.shift_series(e, e.start_at - before)
        _save(e)
        if _REPEAT & data.keys():  # after the save, so all-day dates and the rule are normalized
            svc.drop_stale_exceptions(e)
            _save(e)
        # non-time changes reach the series' existing overrides too
        changed = {k: data[k] for k in _NON_TIME if k in data}
        if changed:
            for o in Event.objects.filter(recurrence_parent=e).select_related("calendar"):
                _apply(o, changed, request.user)
                _save(o)
        _set_reminders(e, reminders)
    return _out_for(request.user, e, detail=True)


@router.post("/events/{event_id}/duplicate", response={201: EventDetailOut})
def duplicate_event(request, event_id: str, days: int = 0):
    e, original, sub = _resolve(request.user, event_id, editor=True)
    _check_access(e, sub, "limited")  # a copy of a synced event is your own
    src = svc.occurrence_view(e, original) if original is not None else e
    if src is None:
        raise HttpError(404, "No such occurrence")
    if abs(days) > 36600:
        raise HttpError(400, "Shift by up to 100 years")
    shift = datetime.timedelta(days=days)
    copy = svc._clone(src, start_at=src.start_at + shift, end_at=src.end_at + shift if src.end_at else None,
                      start_on=src.start_on + shift if src.start_on else None,
                      end_on=src.end_on + shift if src.end_on else None,
                      rrule="" if original is not None else e.rrule, created_by=request.user)
    copy.calendar = e.calendar
    _save(copy)
    return 201, _event_out(copy, sub.role, sub.colour, detail=True)


@router.delete("/events/{event_id}", response={204: None},
               summary="Delete; for repeating events scope = this (one occurrence), following or all")
def delete_event(request, event_id: str, scope: Optional[Scope] = None):
    e, original, sub = _resolve(request.user, event_id, editor=True)
    _check_access(e, sub, "full")
    scope = scope or ("this" if original is not None else "all")
    if original is None or scope == "all":
        e.delete()
    elif scope == "this":
        svc.cancel_occurrence(e, original)
    else:
        svc.delete_following(e, original)
    return 204, None


# ---------------------------------------------------------------- attendees

class AttendeeIn(Schema):
    contact_ref: Optional[uuid.UUID] = None  # one of your contacts (Contacts)
    user_id: Optional[uuid.UUID] = None
    name: str = Field("", max_length=200)
    email: str = Field("", max_length=254)
    rsvp: Literal["needs_action", "accepted", "declined", "tentative"] = "needs_action"
    is_organizer: bool = False


class AttendeePatch(Schema):
    rsvp: Optional[Literal["needs_action", "accepted", "declined", "tentative"]] = None
    is_organizer: Optional[bool] = None
    name: Optional[str] = Field(None, max_length=200)
    email: Optional[str] = Field(None, max_length=254)


def _attendee_out(a):
    return {"id": a.id, "contact_ref": a.contact_ref,
            "user_id": str(a.user_id) if a.user_id else None, "name": a.name, "email": a.email, "rsvp": a.rsvp,
            "is_organizer": a.is_organizer}


def _attendee_event(request, event_id, editor):
    """Attendees belong to the series (or the plain event); a synced event's too (a sync never writes them)."""
    e, original, sub = _resolve(request.user, event_id, editor=editor)
    if editor:
        _check_access(e, sub, "limited")
    return e, original, sub


@router.get("/events/{event_id}/attendees", response=list[AttendeeOut])
def list_attendees(request, event_id: str):
    e, _, sub = _attendee_event(request, event_id, editor=False)
    if svc.masked_for(e, request.user, sub.role):
        return []
    return [_attendee_out(a) for a in e.attendees.all()]


@router.post("/events/{event_id}/attendees", response={201: AttendeeOut},
             summary="Add an attendee (a contact, a user, or a name/email)")
def add_attendee(request, event_id: str, payload: AttendeeIn):
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email
    from django.utils import timezone

    e, original, _ = _attendee_event(request, event_id, editor=True)
    a = Attendee(event=e, name=plain(payload.name), email=payload.email.strip(), rsvp=payload.rsvp,
                      is_organizer=payload.is_organizer)
    contact = None
    if payload.contact_ref:
        if not registry.on("calendar.contacts"):
            raise HttpError(400, "Unknown contact")
        from apps.contacts.models import Contact
        contact = Contact.objects.filter(id=payload.contact_ref, owner=request.user).first()
        if contact is None:
            raise HttpError(400, "Unknown contact")
        a.contact_ref = contact.id
        a.name = a.name or contact.name
        if not a.email and contact.emails:
            a.email = (contact.emails[0] or {}).get("value", "")[:254]
    if payload.user_id:
        from nilaya.users.models import User
        u = User.objects.filter(id=payload.user_id).first()
        if u is None:
            raise HttpError(400, "Unknown user")
        a.user = u
        a.name = a.name or (u.get_full_name() or u.username)
    if a.email:
        try:
            validate_email(a.email)
        except ValidationError:
            raise HttpError(400, "Invalid email")
    if not (a.name or a.email):
        raise HttpError(400, "An attendee needs a contact, a user, a name or an email")
    a.save()
    # Meeting a contact counts as contact: move their last-contacted date forward.
    when = (svc.occurrence_view(e, original).start_at if original is not None else e.start_at)
    if contact is not None and when <= timezone.now():
        day = timezone.localtime(when, e.calendar.tz).date()
        if contact.last_contacted is None or contact.last_contacted < day:
            contact.last_contacted = day
            contact.save(update_fields=["last_contacted"])
    return 201, _attendee_out(a)


@router.patch("/events/{event_id}/attendees/{int:attendee_id}", response=AttendeeOut)
def update_attendee(request, event_id: str, attendee_id: int, payload: AttendeePatch):
    e, _, _ = _attendee_event(request, event_id, editor=True)
    a = get_object_or_404(Attendee, id=attendee_id, event=e)
    for k, v in payload.dict(exclude_unset=True).items():
        if v is not None:
            setattr(a, k, plain(v) if k == "name" else v)
    a.save()
    return _attendee_out(a)


@router.delete("/events/{event_id}/attendees/{int:attendee_id}", response={204: None})
def remove_attendee(request, event_id: str, attendee_id: int):
    e, _, _ = _attendee_event(request, event_id, editor=True)
    get_object_or_404(Attendee, id=attendee_id, event=e).delete()
    return 204, None
