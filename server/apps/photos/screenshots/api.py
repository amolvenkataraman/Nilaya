"""/api/v3/photos/screenshots/: the Screenshots pages' API. Every query here starts from `shots()` (the Screenshot
proxy in the user's screenshot libraries), and nothing here returns a photo; the photo endpoints, in turn, can't
return a screenshot (photos/models.py, photos/test_screenshots_leak.py).

Screenshots are part of Photos for API keys too: a key's photos:read / photos:write scope reaches them (the app is
the URL's first part, apikeys.auth). Media URLs are the same signed paths as photos' (photos/signed.py)."""

import datetime
import uuid
from typing import Literal, Optional

from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import TruncMonth
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from nilaya.apikeys.models import ApiKey
from apps.photos import hidden as hidden_mode
from apps.photos import indeximg, models, signed
from apps.photos.api_common import IdsIn, PhotoOut, _page
from apps.photos.days import day_range, user_tz

from . import screens
from .models import Screenshot
from .moves import keep_as_photos, move_many

router = Router(tags=["screenshots"])


def libraries(user, kind=models.SCREENSHOTS, editable=False):
    """The user's libraries of this kind (ids), through their subscriptions (Album_Subscriber.all_kinds: the
    default manager lists photo libraries only)."""
    subs = models.Album_Subscriber.all_kinds.filter(user=user, album__kind=kind)
    if editable:
        subs = subs.filter(subscribe_type__in=(0, 1))
    return subs.values("album_id")


def shots(request, editable=False):
    """Every screenshot this request may see (hidden ones only in show-hidden mode)."""
    qs = Screenshot.objects.filter(album_id__in=libraries(request.user, editable=editable))
    return hidden_mode.visible(qs, request)


class ScreenshotOut(Schema):
    id: uuid.UUID
    thumb_url: str
    url: str       # the library file (downloads, copy)
    view_url: str  # what to show: the file, as for photos (signed.view_url)
    width: Optional[int]
    height: Optional[int]
    aspect: float
    date_taken: Optional[datetime.datetime]
    video: bool
    length: Optional[int]
    library_id: int
    library: str   # its screenshot library's name
    app: str       # from its name when the phone put the app there, or given by hand ("" for none)
    device: Literal["phone", "tablet", "computer", ""]  # whose screen it is ("" when unknown)
    monitors: list[list[int]]  # a capture of several: each monitor's x, y, w, h in 1/10000ths, left to right
    monitor: int   # the one its tile shows; len(monitors) for all of it
    size_kb: Optional[int]
    hidden: bool

    resolve_thumb_url = staticmethod(signed.thumb_url)
    resolve_url = staticmethod(signed.file_url)
    resolve_view_url = staticmethod(signed.view_url)
    resolve_aspect = staticmethod(PhotoOut.resolve_aspect)

    @staticmethod
    def resolve_library_id(obj):
        return obj.album_id

    @staticmethod
    def resolve_library(obj):
        return obj.album.name

    @staticmethod
    def resolve_device(obj):
        return screens.DEVICE_NAMES.get(obj.device, "")

    @staticmethod
    def resolve_monitors(obj):
        return (obj.monitors or {}).get("boxes") or []

    @staticmethod
    def resolve_monitor(obj):
        return (obj.monitors or {}).get("shown") or 0

    @staticmethod
    def resolve_size_kb(obj):
        return obj.size


class ScreenshotDetailOut(ScreenshotOut):
    filename: str
    mimetype: Optional[str]

    @staticmethod
    def resolve_filename(o): return o.filepath.rsplit("/", 1)[-1]


class ShotPageOut(Schema):
    items: list[ScreenshotOut]
    next_before: Optional[datetime.datetime]
    next_before_id: Optional[uuid.UUID] = None


@router.get("", response=ShotPageOut,
            summary="Screenshots, newest first (order=oldest: oldest first), keyset-paged like /photos/timeline")
def list_screenshots(request, before: Optional[datetime.datetime] = None, before_id: Optional[uuid.UUID] = None,
                     limit: int = 120, library: Optional[int] = None, app: str = "", no_app: bool = False,
                     device: Literal["phone", "tablet", "computer", "monitors", ""] = "", resolution: str = "",
                     start: Optional[datetime.date] = None, end: Optional[datetime.date] = None, q: str = "",
                     video: Optional[bool] = None, order: Literal["newest", "oldest"] = "newest"):
    """library: a screenshot library's id; app: an app's exact name, no_app: those without one; device: whose screen
    ("monitors": captures of several); resolution: "1080x2400" (all from /summary); start/end: the user's days;
    q: in the file name or the app."""
    qs = shots(request)
    if library:
        qs = qs.filter(album_id=library)
    if app:
        qs = qs.filter(app=app)
    elif no_app:
        qs = qs.filter(app="")
    if device == "monitors":
        qs = qs.filter(monitors__isnull=False)
    elif device:
        qs = qs.filter(device=screens.DEVICE_CODES[device])
    if resolution:
        w, _, h = resolution.partition("x")
        if not (w.isdigit() and h.isdigit()):
            raise HttpError(400, "resolution is width x height, e.g. 1080x2400")
        qs = qs.filter(width=int(w), height=int(h))
    if start or end:
        lo, hi = day_range(request.user, start or datetime.date(1970, 1, 1), end or datetime.date(2999, 12, 31))
        qs = qs.filter(date_taken__gte=lo, date_taken__lt=hi)
    if q := q.strip()[:128]:
        qs = qs.filter(Q(filepath__icontains=q) | Q(app__icontains=q))
    if video is not None:
        qs = qs.filter(video=video)
    return _page(qs, before, limit, before_id, oldest=order == "oldest")


class ShotCountOut(Schema):
    name: str
    count: int
    last: Optional[datetime.datetime] = None


class ShotLibraryOut(ShotCountOut):
    id: int
    editable: bool  # the user owns or edits it: may set apps, pick monitors, hide, move and delete


class ShotSummaryOut(Schema):
    count: int
    videos: int
    size_kb: int
    first: Optional[datetime.datetime]
    last: Optional[datetime.datetime]
    libraries: list[ShotLibraryOut]  # every screenshot library the user has, empty ones too (none: how to make one)
    apps: list[ShotCountOut]  # every app, most screenshots first
    no_app: int               # screenshots without an app
    devices: list[ShotCountOut]  # "phone", "tablet", "computer" and "monitors" (captures of several), with any
    resolutions: list[ShotCountOut]  # "1080x2400", most screenshots first (the 40 commonest)
    months: list[ShotCountOut]  # "2026-07", newest first (the scrubber)
    review: int             # photos waiting on the review list


@router.get("/summary", response=ShotSummaryOut, summary="Counts: in all, per library, per app and per month; the review list")
def summary(request):
    qs = shots(request)
    counts = {r["album_id"]: r for r in qs.values("album_id").annotate(count=Count("id"), last=Max("date_taken"))
              .order_by()}
    editable = set(libraries(request.user, editable=True).values_list("album_id", flat=True))
    libs = [{"id": a.id, "name": a.name, "count": 0, "last": None, "editable": a.id in editable,
             **counts.get(a.id, {})}
            for a in models.Album.objects.filter(id__in=libraries(request.user)).order_by("name")]
    agg = qs.aggregate(n=Count("id"), videos=Count("id", filter=Q(video=True)), size=Sum("size_total"),
                       first=Min("date_taken"), last=Max("date_taken"))
    months = [{"name": r["m"].strftime("%Y-%m"), "count": r["c"]} for r in
              qs.exclude(date_taken=None).annotate(m=TruncMonth("date_taken", tzinfo=user_tz(request.user)))
              .values("m").annotate(c=Count("id")).order_by("-m") if r["m"]]
    apps = [{"name": r["app"], "count": r["c"], "last": r["last"]} for r in
            qs.exclude(app="").values("app").annotate(c=Count("id"), last=Max("date_taken")).order_by("-c", "app")]
    by_device = dict(qs.values_list("device").annotate(c=Count("id")).order_by())
    devices = [{"name": name, "count": by_device[code]} for code, name in screens.DEVICE_NAMES.items()
               if by_device.get(code)]
    if several := qs.filter(monitors__isnull=False).count():
        devices.append({"name": "monitors", "count": several})
    resolutions = [{"name": f"{r['width']}x{r['height']}", "count": r["c"]} for r in
                   qs.exclude(width=None).exclude(height=None).values("width", "height").annotate(c=Count("id"))
                   .order_by("-c")[:40]]
    return {"count": agg["n"], "videos": agg["videos"], "size_kb": agg["size"] or 0, "first": agg["first"],
            "last": agg["last"], "libraries": libs, "apps": apps, "no_app": qs.filter(app="").count(),
            "devices": devices, "resolutions": resolutions, "months": months, "review": _review(request.user).count()}


@router.get("/{uuid:shot_id}", response=ScreenshotDetailOut, summary="One screenshot, with what's known about it")
def screenshot(request, shot_id: uuid.UUID):
    shot = shots(request).select_related("album").filter(id=shot_id).first()
    if shot is None:
        raise HttpError(404, "Not found")
    return shot


@router.post("/delete", summary="Delete screenshots (their files too; owners/editors of the library)")
def delete(request, payload: IdsIn):
    if isinstance(getattr(request, "auth", None), ApiKey):
        raise HttpError(403, "Deleting screenshots needs a signed-in browser session")
    items = list(shots(request, editable=True).filter(id__in=payload.ids).select_related("album"))
    indeximg.delete_photos(items)
    return {"deleted": len(items)}


class ShotAppIn(Schema):
    ids: list[uuid.UUID] = Field(..., max_length=1000)
    app: str = Field("", max_length=64)  # "" takes it off


@router.post("/app", summary="Set the app these screenshots were taken in, or take it off (owners/editors of the "
                             "library)")
def set_app(request, payload: ShotAppIn):
    app = " ".join(payload.app.split())  # no stray or doubled spaces: "Chrome " and "Chrome" are one app
    if app:  # and "chrome" is the account's "Chrome", when it has one
        same = list(Screenshot.objects.filter(album_id__in=libraries(request.user), app__iexact=app)
                    .values_list("app", flat=True).distinct().order_by())
        app = app if app in same else next(iter(same), app)
    changed = shots(request, editable=True).filter(id__in=payload.ids).exclude(app=app).update(app=app)
    return {"changed": changed, "app": app}


class ShotMonitorIn(Schema):
    monitor: int = Field(..., ge=0)  # len(monitors) for all of it


@router.post("/{uuid:shot_id}/monitor", summary="Which monitor of a capture of several its tile shows (owners/"
                                                "editors of the library)")
def set_monitor(request, shot_id: uuid.UUID, payload: ShotMonitorIn):
    shot = shots(request, editable=True).filter(id=shot_id).first()
    if shot is None or not shot.monitors:
        raise HttpError(404, "Not a capture of several monitors you can change")
    if payload.monitor > len(shot.monitors["boxes"]):
        raise HttpError(400, "No such monitor")
    shot.monitors = {**shot.monitors, "shown": payload.monitor}
    shot.save_fields(["monitors"])
    return {"monitor": payload.monitor}


class ShotHideIn(Schema):
    ids: list[uuid.UUID] = Field(..., max_length=1000)
    hidden: bool = True


@router.post("/hide", summary="Hide or unhide screenshots (shown only in show-hidden mode, like hidden photos)")
def hide(request, payload: ShotHideIn):
    changed = Screenshot.objects.filter(hidden_mode.controls(request.user), id__in=payload.ids,
                                        album_id__in=libraries(request.user)) \
        .exclude(hidden=payload.hidden).update(hidden=payload.hidden)
    return {"changed": changed}


# ---------------------------------------------------------------- the review list and moves


def _routed(user):
    """Photos the user may move to screenshots: in a photo library they own or edit that sends its screenshots to a
    screenshot library they own or edit (Album.screenshots_to). Libraries that send them nowhere have no review."""
    return models.Photo.objects.filter(album_id__in=libraries(user, models.PHOTOS, editable=True),
                                       album__screenshots_to__in=libraries(user, editable=True))


def _review(user):
    """The review list: those of them listed as maybe screenshots and not decided yet."""
    return _routed(user).filter(screenshot_review__isnull=False, screenshot_review__verdict=None)


def _grouped(items, key):
    groups = {}
    for item in items:
        groups.setdefault(key(item), []).append(item)
    return groups.items()


def _move(groups):
    """move_many for each (target, items) group: one answer for them all."""
    moved, failed = [], {}
    for target, items in groups:
        done, why = move_many(items, target)
        moved += done
        failed |= why
    return {"moved": [str(i) for i in moved], "failed": failed}


class CandidateOut(PhotoOut):
    reason: str

    @staticmethod
    def resolve_reason(obj):
        return obj.screenshot_review.reason


@router.get("/review", response=list[CandidateOut],
            summary="Photos that may be screenshots (medium signals), waiting for you to move them or keep them")
def review(request, limit: int = 200):
    qs = _review(request.user).select_related("album", "screenshot_review")
    return list(qs.order_by("-date_taken")[:max(1, min(limit, 500))])


@router.post("/review/move", summary="Move photos (from the review list, or any in a library that sends its "
                                     "screenshots somewhere) to the screenshot library their library sends them to")
def move_to_screenshots(request, payload: IdsIn):
    items = list(_routed(request.user).filter(id__in=payload.ids).select_related("album__screenshots_to"))
    out = _move(_grouped(items, lambda p: p.album.screenshots_to))
    found = {str(p.id) for p in items}
    out["failed"] |= {str(i): "Its library doesn't send screenshots to one of yours"
                      for i in payload.ids if str(i) not in found}
    return out


@router.post("/review/keep", summary="Keep these as photos: they leave the review list for good")
def keep(request, payload: IdsIn):
    mine = models.Photo.objects.filter(album_id__in=libraries(request.user, models.PHOTOS, editable=True),
                                       id__in=payload.ids)
    return {"kept": keep_as_photos(mine.values("id"))}


class MoveBackIn(IdsIn):
    # A photo library you own or edit. Default: the one that sends its screenshots to the screenshot's library,
    # else your first.
    library_id: Optional[int] = None


@router.post("/move-to-photos", summary="Move screenshots to a photo library (they become photos)")
def move_to_photos(request, payload: MoveBackIn):
    libs = models.Album.objects.filter(id__in=libraries(request.user, models.PHOTOS, editable=True)).order_by("id")
    chosen = libs.filter(id=payload.library_id).first() if payload.library_id else None
    if (payload.library_id and chosen is None) or not libs.exists():
        raise HttpError(400, "No photo library of yours to move them to")
    items = list(shots(request, editable=True).filter(id__in=payload.ids).select_related("album"))
    groups = [(chosen or libs.filter(screenshots_to=source).first() or libs.first(), group)
              for source, group in _grouped(items, lambda s: s.album)]
    return _move(groups)
