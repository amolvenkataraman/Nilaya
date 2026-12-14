"""Shared parts of /api/v3/calendar/: validation patterns, calendar schemas, role checks and the
calendar/subscription output used by calendars, events and insights."""

import datetime
import uuid
from typing import Literal, Optional

from django.conf import settings
from ninja import Field, Schema
from ninja.errors import HttpError

from nilaya.colours import HexColour, HexColourOrEmpty

from . import generators
from .models import EDITORS, Member, user_brief

ICON = r"^[a-z0-9-]{0,24}$"
Scope = Literal["this", "following", "all"]
Kind = Literal["own", "subscribed", "generated"]
Role = Literal["owner", "admin", "viewer"]
BusyDetail = Literal["none", "type", "all"]  # what you share as availability: nothing, work events' times, all times
# Where a calendar's events sync from: nothing, an iCalendar link, a public Google calendar (its ID), UWaterloo WCMS
Source = Literal["", "ics", "google", "wcms"]


def _bad(ex):
    raise HttpError(400, str(ex) or "Invalid value")


# ---------------------------------------------------------------- schemas: calendars

class SubscriptionOut(Schema):
    colour: str  # "" = the calendar colour
    visible: bool
    notify: bool
    busy_detail: BusyDetail


class SyncOut(Schema):
    url: Optional[str] = None  # owners/admins only
    auto_sync: bool
    past_months: int
    future_months: int
    last_synced_at: Optional[datetime.datetime]
    last_error: str
    last_sync_error: str  # = last_error


class SyncPatch(Schema):
    url: Optional[str] = Field(None, max_length=256)
    auto_sync: Optional[bool] = None
    past_months: Optional[int] = Field(None, ge=0, le=120)
    future_months: Optional[int] = Field(None, ge=0, le=120)


class GeneratorIn(Schema):
    provider: str  # a key of GET /calendar/kinds' providers
    spec: dict = {}


class GeneratorOut(GeneratorIn):
    label: str
    slow: bool  # measured slow: load its events after the rest


class CalendarOut(Schema):
    id: uuid.UUID
    name: str
    colour: str              # your colour for it (falls back to the calendar colour)
    calendar_colour: str
    icon: str
    description: str
    role: Role
    visible: bool
    notify: bool
    active: bool
    public: bool
    source: Source
    kind: Kind  # own (yours), subscribed (a read-only copy of an online source), generated (computed on request)
    generator: Optional[GeneratorOut]  # generated calendars
    synced: bool
    can_edit: bool
    owner_id: str
    time_zone: str
    tags: list[str]


class CalendarDetailOut(CalendarOut):
    my_colour: str  # your own colour for it ("" = the calendar colour)
    owner: dict
    subscription: SubscriptionOut
    sync: SyncOut
    member_count: int


class CalendarIn(Schema):
    name: str = Field(..., min_length=1, max_length=64)
    colour: HexColour = "#1a73e8"
    icon: str = Field("", pattern=ICON)
    description: str = Field("", max_length=2000)
    time_zone: str = ""
    tags: list[str] = []
    kind: Kind = "own"  # subscribed: a source (default ics) and its link; generated: a generator
    generator: Optional[GeneratorIn] = None
    source: Source = ""  # a synced calendar's: its link (or Google calendar ID) is calendar_url
    calendar_url: str = Field("", max_length=256)
    auto_sync: bool = False
    sync_past_months: int = Field(1, ge=0, le=120)
    sync_future_months: int = Field(6, ge=0, le=120)


def _check_source(source, url, kind="own"):
    """A synced calendar needs a source; links must be http(s) or webcal (Google takes a calendar ID). A subscribed
    calendar follows one source, whichever kind; a generated one has no source."""
    url = (url or "").strip()
    if kind == "subscribed" and not source:
        raise HttpError(400, "A subscribed calendar follows a source: an iCalendar link, a Google calendar, …")
    if kind == "generated" and (source or url):
        raise HttpError(400, "A generated calendar has no source")
    if not source:
        return ""
    if not url:
        raise HttpError(400, "A synced calendar needs a link (or a Google calendar ID)")
    if source in ("ics", "wcms") and not url.lower().startswith(("http://", "https://", "webcal://", "webcals://")):
        raise HttpError(400, "Use an http(s) or webcal link")
    return url


class PreviewIn(Schema):
    source: Literal["ics", "google"] = "ics"
    url: str = Field(..., min_length=1, max_length=256)


class SyncIn(Schema):
    """A one-off sync of a chosen range. Months: [start, end)."""
    start: Optional[datetime.date] = None
    end: Optional[datetime.date] = None
    token: Optional[str] = Field(None, max_length=4096)  # Google OAuth access token for a private calendar


class CalendarPatch(Schema):
    # yours (anyone subscribed)
    my_colour: Optional[HexColourOrEmpty] = None  # "" = back to the calendar colour
    visible: Optional[bool] = None
    notify: Optional[bool] = None
    busy_detail: Optional[BusyDetail] = None
    # the calendar's (owners/admins)
    name: Optional[str] = Field(None, min_length=1, max_length=64)
    calendar_colour: Optional[HexColour] = None
    icon: Optional[str] = Field(None, pattern=ICON)
    description: Optional[str] = Field(None, max_length=2000)
    active: Optional[bool] = None
    public: Optional[bool] = None
    time_zone: Optional[str] = None
    tags: Optional[list[str]] = None
    source: Optional[Source] = None
    calendar_url: Optional[str] = Field(None, max_length=256)
    auto_sync: Optional[bool] = None
    sync_past_months: Optional[int] = Field(None, ge=0, le=120)
    sync_future_months: Optional[int] = Field(None, ge=0, le=120)
    sync: Optional[SyncPatch] = None  # nested form of calendar_url/auto_sync/sync_*_months
    kind: Optional[Literal["own"]] = None  # a subscribed calendar becomes your own (its events stay, still synced)
    generator: Optional[GeneratorIn] = None  # generated calendars


EDITOR_FIELDS = {"name", "calendar_colour", "icon", "description", "active", "public", "time_zone", "tags",
                 "source", "calendar_url", "auto_sync", "sync_past_months", "sync_future_months", "kind",
                 "generator"}


def _generator_out(c):
    if c.kind != "generated" or not c.generator:
        return None
    key = c.generator.get("provider", "")
    return {"provider": key, "spec": c.generator.get("spec") or {}, "slow": generators.slow(key),
            "label": generators.providers().get(key, {}).get("label", key)}


def _calendar_out(sub, detail=False, member_count=None):
    c = sub.calendar
    role = sub.role
    out = {"id": c.id, "name": c.name, "colour": sub.colour or c.colour, "calendar_colour": c.colour, "icon": c.icon,
           "description": c.description, "role": role, "visible": sub.visible, "notify": sub.notify,
           "active": c.active, "public": c.public, "source": c.source, "kind": c.kind,
           "generator": _generator_out(c), "synced": bool(c.source),
           "can_edit": role in EDITORS, "owner_id": str(c.owner_id), "time_zone": c.time_zone or settings.TIME_ZONE,
           "tags": c.tags or []}
    if detail:
        out.update({
            "my_colour": sub.colour,
            "owner": user_brief(c.owner),
            "subscription": {"colour": sub.colour, "visible": sub.visible, "notify": sub.notify,
                             "busy_detail": sub.busy_detail},
            "sync": {"url": c.calendar_url if role in EDITORS else None, "auto_sync": c.auto_sync,
                     "past_months": c.sync_past_months, "future_months": c.sync_future_months,
                     "last_synced_at": c.last_synced_at, "last_error": c.last_sync_error,
                     "last_sync_error": c.last_sync_error},
            "member_count": member_count if member_count is not None else c.members.count(),
        })
    return out


def _sub(user, calendar_id, editor=False, owner=False):
    sub = Member.objects.select_related("calendar", "calendar__owner").filter(user=user, calendar_id=calendar_id).first()
    if sub is None:
        raise HttpError(404, "Calendar not found")
    if owner and sub.role != "owner":
        raise HttpError(403, "Only the owner can do that")
    if editor and sub.role not in EDITORS:
        raise HttpError(403, "Read-only calendar")
    return sub


def _aware(value, tz):
    """A datetime sent without a zone is local time in ``tz`` (comparing it with stored times would 500)."""
    if isinstance(value, datetime.datetime) and value.tzinfo is None:
        return value.replace(tzinfo=tz)
    return value
