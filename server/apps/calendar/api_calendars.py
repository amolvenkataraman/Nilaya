"""/api/v3/calendar/: calendars, subscribing, members, invites, categories and your calendar settings."""

import datetime
import secrets
import string
import uuid
from typing import Literal, Optional

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from nilaya.colours import HexColourOrEmpty
from nilaya.sdk.text import plain
from nilaya.notifications.service import notify
from nilaya.users import preferences
from nilaya.users.preferences import valid_zone, zone_named
from nilaya.users.preferences import aware

from . import generators
from . import service as svc
from .api_common import (
    EDITOR_FIELDS,
    ICON,
    BusyDetail,
    Role,
    CalendarDetailOut,
    CalendarIn,
    CalendarOut,
    CalendarPatch,
    PreviewIn,
    SyncIn,
    _calendar_out,
    _check_source,
    _sub,
)
from .models import (
    ICONS,
    ROLES,
    SYNCED_EDITABLE,
    Calendar,
    Category,
    Event,
    Invite,
    Member,
    Settings,
    user_brief,
)

router = Router()  # tags come from calendar.api_v2.router


# ---------------------------------------------------------------- calendars

@router.get("/icons", summary="Icon keys for calendars, categories and events")
def icons(request):
    return list(ICONS)


class ProviderOut(Schema):
    key: str
    label: str
    description: str
    example: dict  # a spec to start from
    slow: bool


class KindsOut(Schema):
    synced_editable: list[str]  # EventPatch fields a synced event accepts (a sync never writes them)
    providers: list[ProviderOut]  # what generated calendars can be made from


@router.get("/kinds", response=KindsOut, summary="The fields a synced event accepts, and the providers of generated calendars")
def kinds(request):
    return {"synced_editable": sorted(SYNCED_EDITABLE),
            "providers": [{"key": k, "label": p["label"], "description": p.get("description", ""),
                           "example": p.get("example", {}), "slow": generators.slow(k)}
                          for k, p in generators.providers().items()]}


def _clean_generator(value):
    try:
        return generators.clean(value)
    except ValueError as ex:
        raise HttpError(400, str(ex))


@router.get("/calendars", response=list[CalendarOut],
            summary="Your calendars (generated=true: your generated calendars instead, which aren't in the list)")
def list_calendars(request, include_inactive: bool = False, generated: bool = False):
    subs = Member.objects.filter(user=request.user).select_related("calendar").order_by("calendar__name", "id")
    subs = subs.filter(calendar__kind="generated") if generated else subs.exclude(calendar__kind="generated")
    if not include_inactive:
        subs = subs.filter(calendar__active=True)
    return [_calendar_out(s) for s in subs]


@router.post("/calendars", response={201: CalendarOut})
def create_calendar(request, payload: CalendarIn):
    if payload.icon and payload.icon not in ICONS:
        raise HttpError(400, "Unknown icon")
    if payload.time_zone and not valid_zone(payload.time_zone):
        raise HttpError(400, "Unknown time zone")
    kind = payload.kind
    source = "ics" if kind == "subscribed" and not payload.source else payload.source
    url = _check_source(source, payload.calendar_url, kind)
    if (kind == "generated") != (payload.generator is not None):
        raise HttpError(400, "A generated calendar needs a generator, and only it has one")
    generator = _clean_generator(payload.generator.dict()) if payload.generator else None
    with transaction.atomic():
        c = Calendar.objects.create(name=plain(payload.name), colour=payload.colour, owner=request.user,
                                    icon=payload.icon, description=plain(payload.description),
                                    time_zone=payload.time_zone, tags=svc.clean_tags(payload.tags),
                                    source=source, calendar_url=url, kind=kind, generator=generator,
                                    auto_sync=payload.auto_sync and bool(source),
                                    sync_past_months=payload.sync_past_months, sync_future_months=payload.sync_future_months)
        sub = Member.objects.create(user=request.user, calendar=c, role="owner", colour=payload.colour)
    return 201, _calendar_out(sub)


@router.get("/calendars/{uuid:calendar_id}", response=CalendarDetailOut)
def get_calendar(request, calendar_id: uuid.UUID):
    return _calendar_out(_sub(request.user, calendar_id), detail=True)


@router.patch("/calendars/{uuid:calendar_id}", response=CalendarDetailOut)
def update_calendar(request, calendar_id: uuid.UUID, payload: CalendarPatch):
    data = payload.dict(exclude_unset=True)
    nested = data.pop("sync", None) or {}
    for k, flat in (("url", "calendar_url"), ("auto_sync", "auto_sync"), ("past_months", "sync_past_months"),
                    ("future_months", "sync_future_months")):
        if nested.get(k) is not None:
            data[flat] = nested[k]
    sub = _sub(request.user, calendar_id, editor=bool(EDITOR_FIELDS & set(data)))
    if data.get("my_colour") is not None:
        sub.colour = data["my_colour"]
    for k in ("visible", "notify", "busy_detail"):
        if k in data and data[k] is not None:
            setattr(sub, k, data[k])
    sub.save()
    c = sub.calendar
    changed = []
    for k, v in data.items():
        if k not in EDITOR_FIELDS or v is None:
            continue
        if k == "icon" and v and v not in ICONS:
            raise HttpError(400, "Unknown icon")
        if k == "time_zone" and v and not valid_zone(v):
            raise HttpError(400, "Unknown time zone")
        if k == "kind" and c.kind == "generated":
            raise HttpError(400, "A generated calendar stays generated")
        if k == "generator":
            if c.kind != "generated":
                raise HttpError(400, "Only generated calendars have a generator")
            v = _clean_generator(v)
        if k == "calendar_url":
            v = _check_source(data.get("source", c.source), v) if v.strip() else ""
            if v != c.calendar_url:
                c.sync_etag, c.sync_last_modified = "", ""
                changed += ["sync_etag", "sync_last_modified"]
        if k in ("name", "description"):
            v = plain(v)
        if k == "tags":
            v = svc.clean_tags(v)
        field = "colour" if k == "calendar_colour" else k
        setattr(c, field, v)
        changed.append(field)
    if c.kind != "own":  # a subscription keeps its link, a generated calendar has none
        _check_source(c.source, c.calendar_url, c.kind)
    if changed:
        old_tz = zone_named(Calendar.objects.filter(pk=c.pk).values_list("time_zone", flat=True).first())
        with transaction.atomic():
            c.save(update_fields=changed)
            if "time_zone" in changed:
                svc.rezone_calendar(c, old_tz)
    return _calendar_out(sub, detail=True)


@router.delete("/calendars/{uuid:calendar_id}", response={204: None}, summary="Delete a calendar and all its events")
def delete_calendar(request, calendar_id: uuid.UUID, confirm: str):
    sub = _sub(request.user, calendar_id, owner=True)
    if confirm != sub.calendar.name:
        raise HttpError(400, "Type the calendar's name in `confirm` to delete it")
    sub.calendar.delete()
    return 204, None


@router.post("/preview-source", summary="Read a calendar link (or public Google calendar ID) without saving: name, counts, next events")
def preview_source(request, payload: PreviewIn):
    from .sync import preview_source as preview
    if not settings.ONLINE_MODE:
        raise HttpError(503, "The server is in offline mode")
    _check_source(payload.source, payload.url)
    try:
        tz = preferences.zone(request.user)
        return preview(payload.source, payload.url, tz)
    except ValueError as ex:
        raise HttpError(422, str(ex))


@router.post("/calendars/{uuid:calendar_id}/sync", summary="Sync a calendar from its source now (its window, or a chosen range of months)")
def sync_now(request, calendar_id: uuid.UUID):
    """Body optional: {start, end, token} (SyncIn). Without one, the calendar's own window."""
    from pydantic import ValidationError

    from .sync import sync_calendar

    try:
        is_json = request.content_type == "application/json" and request.body.strip()
        payload = SyncIn.model_validate_json(request.body) if is_json else None
    except ValidationError as ex:
        raise HttpError(422, ex.errors(include_url=False, include_context=False)[0]["msg"])

    c = _sub(request.user, calendar_id, editor=True).calendar
    if not c.source:
        raise HttpError(400, "This calendar has no source")
    if not c.calendar_url:
        raise HttpError(400, "Add the calendar's link first")
    if c.kind == "subscribed" and payload and (payload.start or payload.end):
        raise HttpError(400, "A subscribed calendar always copies its whole feed")
    if not settings.ONLINE_MODE:
        raise HttpError(503, "The server is in offline mode")
    start = end = None
    if payload and (payload.start or payload.end):
        if not (payload.start and payload.end) or payload.end <= payload.start:
            raise HttpError(400, "Pick a start month before the end month")
        if (payload.end - payload.start).days > 3 * 366:
            raise HttpError(400, "Sync up to three years at a time")
        at = lambda d: datetime.datetime(d.year, d.month, d.day, tzinfo=c.tz).isoformat()
        start, end = at(payload.start), at(payload.end)
    status = sync_calendar(c, start, end, token=(payload.token or None) if payload else None, conditional=False)
    if status == "busy":
        raise HttpError(409, "This calendar is already syncing")
    c.refresh_from_db(fields=["last_synced_at", "last_sync_error"])
    return {"ok": bool(status), "not_modified": status == "not_modified", "last_synced_at": c.last_synced_at,
            "last_sync_error": c.last_sync_error}


@router.post("/subscribe", response=CalendarOut, summary="Subscribe with an invite code")
def subscribe(request, code: str):
    invite = Invite.objects.select_related("calendar").filter(code=code).first()
    if invite is None:
        raise HttpError(404, "Invalid invite code")
    existed = Member.objects.filter(user=request.user, calendar=invite.calendar).exists()
    sub, err = svc.join(request.user, invite)
    if err:
        raise HttpError(404 if err == "Invite code is not active" else 410, err)
    if not existed and invite.calendar.owner_id != request.user.id:
        notify(invite.calendar.owner, f"{request.user.get_full_name() or request.user.username} "
               f"subscribed to {invite.calendar.name}", source="Calendar", url="/calendar")
    return _calendar_out(Member.objects.select_related("calendar").get(pk=sub.pk))


@router.delete("/calendars/{uuid:calendar_id}/subscription", response={204: None}, summary="Unsubscribe")
def unsubscribe(request, calendar_id: uuid.UUID):
    sub = _sub(request.user, calendar_id)
    if sub.role == "owner":
        raise HttpError(400, "Owners can't unsubscribe from their own calendar")
    sub.delete()
    return 204, None


# ---------------------------------------------------------------- members

class MemberOut(Schema):
    id: int
    user: dict
    role: Role
    busy_detail: BusyDetail


class MemberPatch(Schema):
    role: Optional[Literal["admin", "viewer"]] = None
    busy_detail: Optional[BusyDetail] = None  # only for your own row (it's your privacy setting)


def _member_out(s):
    return {"id": s.id, "user": user_brief(s.user), "role": s.role, "busy_detail": s.busy_detail}


@router.get("/calendars/{uuid:calendar_id}/members", response=list[MemberOut])
def list_members(request, calendar_id: uuid.UUID):
    _sub(request.user, calendar_id, editor=True)
    subs = Member.objects.filter(calendar_id=calendar_id).select_related("user", "calendar")
    return sorted((_member_out(s) for s in subs), key=lambda s: (ROLES.index(s["role"]), s["user"]["username"]))


def _target_sub(request, calendar_id, sub_id):
    me = _sub(request.user, calendar_id, editor=True)
    s = get_object_or_404(Member.objects.select_related("user", "calendar"), id=sub_id, calendar_id=calendar_id)
    return me, s


@router.patch("/calendars/{uuid:calendar_id}/members/{int:sub_id}", response=MemberOut)
def update_member(request, calendar_id: uuid.UUID, sub_id: int, payload: MemberPatch):
    me, s = _target_sub(request, calendar_id, sub_id)
    data = payload.dict(exclude_unset=True)
    if data.get("role"):
        if s.role == "owner":
            raise HttpError(400, "The owner's role can't change")
        if me.role != "owner" and (s.role == "admin" or data["role"] == "admin"):
            raise HttpError(403, "Only the owner can add or remove admins")
        s.role = data["role"]
    if data.get("busy_detail") is not None:
        if s.user_id != request.user.id:
            raise HttpError(403, "Busy sharing is each person's own setting")
        s.busy_detail = data["busy_detail"]
    s.save()
    return _member_out(s)


@router.delete("/calendars/{uuid:calendar_id}/members/{int:sub_id}", response={204: None})
def remove_member(request, calendar_id: uuid.UUID, sub_id: int):
    me, s = _target_sub(request, calendar_id, sub_id)
    if s.role == "owner":
        raise HttpError(400, "The owner can't be removed")
    if s.role == "admin" and me.role != "owner" and s.user_id != request.user.id:
        raise HttpError(403, "Only the owner can remove admins")
    s.delete()
    return 204, None


# ---------------------------------------------------------------- invites

class InviteOut(Schema):
    id: int
    code: str
    uses: int
    active: bool
    expires_at: Optional[datetime.datetime]
    max_uses: Optional[int]
    role: Literal["admin", "viewer"]
    usable: bool


class InviteIn(Schema):
    code: Optional[str] = Field(None, min_length=4, max_length=8, pattern=r"^[A-Za-z0-9_-]+$")  # none = random
    expires_in_days: Optional[int] = Field(None, ge=1, le=3650)  # or expires_at
    expires_at: Optional[datetime.datetime] = None
    max_uses: Optional[int] = Field(None, ge=1)
    role: Literal["admin", "viewer"] = "viewer"


class InvitePatch(Schema):
    active: Optional[bool] = None
    expires_in_days: Optional[int] = Field(None, ge=1, le=3650)
    expires_at: Optional[datetime.datetime] = None  # null = never
    max_uses: Optional[int] = Field(None, ge=1)
    role: Optional[Literal["admin", "viewer"]] = None


def _invite_out(i):
    return {"id": i.id, "code": i.code, "uses": i.uses, "active": i.active, "expires_at": i.expires_at,
            "max_uses": i.max_uses, "role": i.role, "usable": i.problem() is None}


@router.get("/calendars/{uuid:calendar_id}/invites", response=list[InviteOut])
def list_invites(request, calendar_id: uuid.UUID):
    _sub(request.user, calendar_id, editor=True)
    return [_invite_out(i) for i in Invite.objects.filter(calendar_id=calendar_id).order_by("-id")]


@router.post("/calendars/{uuid:calendar_id}/invites", response={201: InviteOut})
def create_invite(request, calendar_id: uuid.UUID, payload: InviteIn):
    me = _sub(request.user, calendar_id, editor=True)
    if payload.role == "admin" and me.role != "owner":
        raise HttpError(403, "Only the owner can create admin invites")
    code = payload.code
    if code and Invite.objects.filter(code=code).exists():
        raise HttpError(409, "That invite code is already in use")
    while not code or Invite.objects.filter(code=code).exists():
        code = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(8))
    expires = aware(payload.expires_at, me.calendar.tz)
    if payload.expires_in_days:
        from django.utils import timezone
        expires = timezone.now() + datetime.timedelta(days=payload.expires_in_days)
    i = Invite.objects.create(calendar_id=calendar_id, code=code, expires_at=expires,
                              max_uses=payload.max_uses, role=payload.role)
    return 201, _invite_out(i)


@router.patch("/calendars/{uuid:calendar_id}/invites/{int:invite_id}", response=InviteOut)
def update_invite(request, calendar_id: uuid.UUID, invite_id: int, payload: InvitePatch):
    me = _sub(request.user, calendar_id, editor=True)
    i = get_object_or_404(Invite, id=invite_id, calendar_id=calendar_id)
    data = {k: v for k, v in payload.dict(exclude_unset=True).items() if v is not None or k in ("expires_at", "max_uses")}
    days = data.pop("expires_in_days", None)
    if data.get("expires_at") is not None:
        data["expires_at"] = aware(data["expires_at"], me.calendar.tz)
    if days:
        from django.utils import timezone
        data["expires_at"] = timezone.now() + datetime.timedelta(days=days)
    # Admin invites grant admin: only the owner may change them in any way (or make one).
    if (data.get("role") == "admin" or i.role == "admin") and me.role != "owner":
        raise HttpError(403, "Only the owner can change admin invites")
    for k, v in data.items():
        setattr(i, k, v)
    i.save()
    return _invite_out(i)


@router.delete("/calendars/{uuid:calendar_id}/invites/{int:invite_id}", response={204: None})
def delete_invite(request, calendar_id: uuid.UUID, invite_id: int):
    me = _sub(request.user, calendar_id, editor=True)
    i = get_object_or_404(Invite, id=invite_id, calendar_id=calendar_id)
    if i.role == "admin" and me.role != "owner":
        raise HttpError(403, "Only the owner can delete admin invites")
    i.delete()
    return 204, None


# ---------------------------------------------------------------- categories

class CategoryOut(Schema):
    id: uuid.UUID
    name: str
    colour: str
    icon: str
    position: int
    default: bool  # the owner's "Uncategorized": events without a category get it; it can't be deleted


class CategoryIn(Schema):
    name: str = Field(..., min_length=1, max_length=64)
    colour: HexColourOrEmpty = ""  # "" = use the calendar colour
    icon: str = Field("", pattern=ICON)
    position: Optional[int] = None


class CategoryPatch(Schema):
    name: Optional[str] = Field(None, min_length=1, max_length=64)
    colour: Optional[HexColourOrEmpty] = None
    icon: Optional[str] = Field(None, pattern=ICON)
    position: Optional[int] = None


def _category_out(c):
    return {"id": c.id, "name": c.name, "colour": c.colour, "icon": c.icon, "position": c.position,
            "default": c.default}


@router.get("/categories", response=list[CategoryOut], summary="Event categories (yours, or a calendar owner's)")
def categories(request, calendar: Optional[uuid.UUID] = None):
    owner_id = _sub(request.user, calendar).calendar.owner_id if calendar is not None else request.user.id
    Category.ensure_defaults(owner_id)
    return [_category_out(c) for c in Category.objects.filter(owner_id=owner_id)]


@router.post("/categories", response={201: CategoryOut})
def create_category(request, payload: CategoryIn):
    if payload.icon and payload.icon not in ICONS:
        raise HttpError(400, "Unknown icon")
    Category.ensure_defaults(request.user.id)
    pos = payload.position
    if pos is None:
        pos = (Category.objects.filter(owner=request.user).order_by("-position").values_list("position", flat=True)
               .first() or 0) + 1
    c = Category.objects.create(owner=request.user, name=plain(payload.name), colour=payload.colour,
                                icon=payload.icon, position=pos)
    return 201, _category_out(c)


@router.patch("/categories/{uuid:category_id}", response=CategoryOut)
def update_category(request, category_id: uuid.UUID, payload: CategoryPatch):
    c = get_object_or_404(Category, id=category_id, owner=request.user)
    for k, v in payload.dict(exclude_unset=True).items():
        if v is None:
            continue
        if k == "icon" and v and v not in ICONS:
            raise HttpError(400, "Unknown icon")
        setattr(c, k, plain(v) if k == "name" else v)
    c.save()
    return _category_out(c)


@router.delete("/categories/{uuid:category_id}", response={204: None},
               summary="Delete; its events get your default category (which can't be deleted)")
def delete_category(request, category_id: uuid.UUID):
    c = get_object_or_404(Category, id=category_id, owner=request.user)
    if c.default:
        raise HttpError(400, "The default category can't be deleted")
    with transaction.atomic():
        Event.objects.filter(category=c).update(category=Category.default_for(request.user.id))
        c.delete()
    return 204, None


# ---------------------------------------------------------------- settings

class SettingsOut(Schema):
    event_minutes: int         # remind this long before events without their own reminders (0 = off)
    deadline_minutes: int      # … and before deadlines
    daily_agenda: bool         # a morning notification with the day's events
    agenda_time: datetime.time
    deadlines_to_tasks: bool   # copy upcoming deadlines into Tasks (calendar.tasks)


class SettingsPatch(Schema):
    event_minutes: Optional[int] = Field(None, ge=0, le=10080)
    deadline_minutes: Optional[int] = Field(None, ge=0, le=10080)
    daily_agenda: Optional[bool] = None
    agenda_time: Optional[datetime.time] = None
    deadlines_to_tasks: Optional[bool] = None


@router.get("/settings", response=SettingsOut, summary="Your automatic calendar reminder settings (0 minutes = off)")
def get_settings(request):
    return Settings.for_user(request.user)


@router.patch("/settings", response=SettingsOut)
def update_settings(request, payload: SettingsPatch):
    st = Settings.for_user(request.user)
    for key, value in payload.dict(exclude_unset=True).items():
        if value is not None:
            setattr(st, key, value)
    st.save()
    return st
