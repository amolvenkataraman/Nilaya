"""/api/v2/photos/screenshots/: the Screenshots pages' API. Every query here starts from `shots()` (the Screenshot
proxy in the user's screenshot libraries), and nothing here returns a photo; the photo endpoints, in turn, can't
return a screenshot (photos/models.py, photos/test_screenshots_leak.py).

Signed-in browsers only for now: an API key's `photos` scope must not reach screenshots, and a `screenshots` scope
(apikeys.models.APPS) is an open decision. Media URLs are the same signed paths as photos' (photos/signed.py)."""

import datetime
import uuid
from typing import Literal, Optional

from django.db import transaction
from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import TruncMonth
from ninja import Field, Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth

from photos import cache as photo_cache
from photos import hidden as hidden_mode
from photos import indeximg, models, signed
from photos.api_common import IdsIn, PhotoOut, _page
from photos.days import day_range, user_tz

from .models import Screenshot, ScreenshotCandidate

router = Router(tags=["screenshots"], auth=django_auth)


def libraries(user, editable=False):
    """The user's screenshot libraries (ids), through their subscriptions (Album_Subscriber.all_kinds: the
    default manager lists photo libraries only)."""
    subs = models.Album_Subscriber.all_kinds.filter(user=user, album__kind=models.SCREENSHOTS)
    if editable:
        subs = subs.filter(subscribe_type__in=(0, 1))
    return subs.values("album_id")


def shots(request, editable=False):
    """Every screenshot this request may see (hidden ones only in show-hidden mode)."""
    qs = Screenshot.objects.filter(album_id__in=libraries(request.user, editable)).select_related("shot")
    return hidden_mode.visible(qs, request)


class ScreenshotOut(Schema):
    id: uuid.UUID
    thumb_url: str
    url: str       # the library file (downloads, copy)
    view_url: str  # what to show (the same file today; a transcode for formats a browser can't decode)
    width: Optional[int]
    height: Optional[int]
    aspect: float
    date_taken: Optional[datetime.datetime]
    video: bool
    length: Optional[int]
    device: str
    app: str
    size_kb: Optional[int]
    hidden: bool

    resolve_thumb_url = staticmethod(signed.thumb_url)
    resolve_url = staticmethod(signed.file_url)
    resolve_view_url = staticmethod(signed.view_url)
    resolve_aspect = staticmethod(PhotoOut.resolve_aspect)

    @staticmethod
    def resolve_device(obj):
        info = getattr(obj, "shot", None)
        return info.device if info else "Unknown"

    @staticmethod
    def resolve_app(obj):
        info = getattr(obj, "shot", None)
        return info.app if info else ""

    @staticmethod
    def resolve_size_kb(obj):
        return obj.size


class ScreenshotDetailOut(ScreenshotOut):
    filename: str
    source_name: str
    library: str
    mimetype: Optional[str]
    arrived_kb: Optional[int]  # the file as it arrived, before compression

    @staticmethod
    def resolve_filename(o): return o.filepath.rsplit("/", 1)[-1]
    @staticmethod
    def resolve_source_name(o): return o.shot.source_name if hasattr(o, "shot") else o.filepath.rsplit("/", 1)[-1]
    @staticmethod
    def resolve_library(o): return o.album.name
    @staticmethod
    def resolve_arrived_kb(o): return o.shot.orig_size // 1024 if hasattr(o, "shot") and o.shot.orig_size else None


class ShotPageOut(Schema):
    items: list[ScreenshotOut]
    next_before: Optional[datetime.datetime]
    next_before_id: Optional[uuid.UUID] = None


@router.get("", response=ShotPageOut,
            summary="Screenshots, newest first (order=oldest: oldest first), keyset-paged like /photos/timeline")
def list_screenshots(request, before: Optional[datetime.datetime] = None, before_id: Optional[uuid.UUID] = None,
                     limit: int = 120, device: str = "", app: str = "", start: Optional[datetime.date] = None,
                     end: Optional[datetime.date] = None, q: str = "", video: Optional[bool] = None,
                     order: Literal["newest", "oldest"] = "newest"):
    """device and app: exact names (from /summary); start/end: the user's days; q: in the file name (as it
    arrived), the app or the device."""
    qs = shots(request)
    if device:
        qs = qs.filter(shot__device=device)
    if app:
        qs = qs.filter(shot__app=app)
    if start or end:
        lo, hi = day_range(request.user, start or datetime.date(1970, 1, 1), end or datetime.date(2999, 12, 31))
        qs = qs.filter(date_taken__gte=lo, date_taken__lt=hi)
    if q.strip():
        text = q.strip()[:128]
        qs = qs.filter(Q(shot__source_name__icontains=text) | Q(shot__app__icontains=text)
                       | Q(shot__device__icontains=text))
    if video is not None:
        qs = qs.filter(video=video)
    return _page(qs, before, limit, before_id, oldest=order == "oldest")


class ShotCountOut(Schema):
    name: str
    count: int
    last: Optional[datetime.datetime] = None


class ShotSummaryOut(Schema):
    count: int
    videos: int
    size_kb: int
    first: Optional[datetime.datetime]
    last: Optional[datetime.datetime]
    devices: list[ShotCountOut]
    apps: list[ShotCountOut]
    months: list[ShotCountOut]  # "2026-07", newest first (the scrubber)
    review: int             # photos waiting on the review list
    libraries: int          # screenshot libraries the user has (0: show how to set one up)


@router.get("/summary", response=ShotSummaryOut, summary="Counts: in all, per device, per app and per month; the review list")
def summary(request):
    qs = shots(request)
    agg = qs.aggregate(n=Count("id"), videos=Count("id", filter=Q(video=True)), size=Sum("size_total"),
                       first=Min("date_taken"), last=Max("date_taken"))
    group = lambda field, n=50: [{"name": r[field] or "Unknown", "count": r["c"], "last": r["l"]} for r in  # noqa: E731
                                 qs.values(field).annotate(c=Count("id"), l=Max("date_taken")).order_by("-c")[:n]]
    months = [{"name": r["m"].strftime("%Y-%m"), "count": r["c"]} for r in
              qs.exclude(date_taken=None).annotate(m=TruncMonth("date_taken", tzinfo=user_tz(request.user)))
              .values("m").annotate(c=Count("id")).order_by("-m") if r["m"]]
    review = ScreenshotCandidate.objects.filter(verdict=None, photo__album_id__in=_photo_libraries(request.user)).count()
    return {"count": agg["n"], "videos": agg["videos"], "size_kb": agg["size"] or 0, "first": agg["first"],
            "last": agg["last"], "devices": group("shot__device"),
            "apps": [a for a in group("shot__app", 30) if a["name"] != "Unknown"], "months": months, "review": review, "libraries": libraries(request.user).count()}


@router.get("/{uuid:shot_id}", response=ScreenshotDetailOut, summary="One screenshot, with what's known about it")
def screenshot(request, shot_id: uuid.UUID):
    shot = shots(request).select_related("album").filter(id=shot_id).first()
    if shot is None:
        raise HttpError(404, "Not found")
    return shot


@router.post("/delete", summary="Delete screenshots (their files too; owners/editors of the library)")
def delete(request, payload: IdsIn):
    items = list(shots(request, editable=True).filter(id__in=payload.ids).select_related("album"))
    indeximg.delete_photos(items)
    return {"deleted": len(items)}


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


def _photo_libraries(user, editable=True):
    subs = models.Album_Subscriber.objects.filter(user=user)  # photo libraries only
    return (subs.filter(subscribe_type__in=(0, 1)) if editable else subs).values("album_id")


class CandidateOut(PhotoOut):
    reason: str

    @staticmethod
    def resolve_reason(obj):
        return obj.screenshot_review.reason


@router.get("/review", response=list[CandidateOut],
            summary="Photos that may be screenshots (medium signals), waiting for you to move them or keep them")
def review(request, limit: int = 200):
    qs = models.Photo.objects.filter(album_id__in=_photo_libraries(request.user), screenshot_review__verdict=None,
                                     screenshot_review__isnull=False)
    return list(qs.select_related("album", "screenshot_review").order_by("-date_taken")[:max(1, min(limit, 500))])


@router.post("/review/move", summary="Move photos from the review list (or any you own or edit) to your screenshot library")
def move_to_screenshots(request, payload: IdsIn):
    from .moves import move_many
    target = models.Album.objects.filter(id__in=libraries(request.user, editable=True)).order_by("id").first()
    if target is None:
        raise HttpError(400, "You have no screenshot library to move them to")
    items = list(models.Photo.objects.filter(album_id__in=_photo_libraries(request.user), id__in=payload.ids)
                 .select_related("album"))
    moved, failed = move_many(items, target)
    return {"moved": [str(i) for i in moved], "failed": failed}


@router.post("/review/keep", summary="Keep these as photos: they leave the review list for good")
def keep(request, payload: IdsIn):
    from .moves import keep_as_photos
    mine = models.Photo.objects.filter(album_id__in=_photo_libraries(request.user), id__in=payload.ids)
    return {"kept": keep_as_photos(mine.values("id"))}


class MoveBackIn(IdsIn):
    library_id: Optional[int] = None  # a photo library you own or edit; default: your first


@router.post("/move-to-photos", summary="Move screenshots to a photo library (they become photos)")
def move_to_photos(request, payload: MoveBackIn):
    from .moves import move_many
    libs = models.Album.objects.filter(id__in=_photo_libraries(request.user)).order_by("id")
    target = libs.filter(id=payload.library_id).first() if payload.library_id else libs.first()
    if target is None:
        raise HttpError(400, "No photo library of yours to move them to")
    items = list(shots(request, editable=True).filter(id__in=payload.ids).select_related("album"))
    moved, failed = move_many(items, target)
    if moved:
        transaction.on_commit(photo_cache.bump)
    return {"moved": [str(i) for i in moved], "failed": failed}
