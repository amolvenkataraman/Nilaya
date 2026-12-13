"""/api/v2/photos/screenshots/: the Screenshots pages' API. Every query here starts from `shots()` (the Screenshot
proxy in the user's screenshot libraries), and nothing here returns a photo; the photo endpoints, in turn, can't
return a screenshot (photos/models.py, photos/test_screenshots_leak.py).

Screenshots are part of Photos for API keys too: a key's photos:read / photos:write scope reaches them (the app is
the URL's first part, apikeys.auth). Media URLs are the same signed paths as photos' (photos/signed.py)."""

import datetime
import uuid
from typing import Literal, Optional

from django.db import transaction
from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import TruncMonth
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from photos import cache as photo_cache
from photos import hidden as hidden_mode
from photos import indeximg, models, signed
from photos.api_common import IdsIn, PhotoOut, _page
from photos.days import day_range, user_tz

from . import detect
from .models import Screenshot

router = Router(tags=["screenshots"])


def libraries(user, editable=False):
    """The user's screenshot libraries (ids), through their subscriptions (Album_Subscriber.all_kinds: the
    default manager lists photo libraries only)."""
    subs = models.Album_Subscriber.all_kinds.filter(user=user, album__kind=models.SCREENSHOTS)
    if editable:
        subs = subs.filter(subscribe_type__in=(0, 1))
    return subs.values("album_id")


def shots(request, editable=False):
    """Every screenshot this request may see (hidden ones only in show-hidden mode)."""
    qs = Screenshot.objects.filter(album_id__in=libraries(request.user, editable))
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
    app: str       # from its name, when the phone put the app there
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
    def resolve_app(obj):
        return detect.app_from_name(obj.filepath.rsplit("/", 1)[-1])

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
                     limit: int = 120, library: Optional[int] = None, app: str = "",
                     start: Optional[datetime.date] = None, end: Optional[datetime.date] = None, q: str = "",
                     video: Optional[bool] = None, order: Literal["newest", "oldest"] = "newest"):
    """library: a screenshot library's id and app: an app's exact name (both from /summary); start/end: the user's
    days; q: in the path (the file name, with the app in it)."""
    qs = shots(request)
    if library:
        qs = qs.filter(album_id=library)
    if app:
        qs = qs.filter(filepath__contains=f"_{app}.")  # Samsung's "Screenshot_20260806_144414_One UI Home.jpg"
    if start or end:
        lo, hi = day_range(request.user, start or datetime.date(1970, 1, 1), end or datetime.date(2999, 12, 31))
        qs = qs.filter(date_taken__gte=lo, date_taken__lt=hi)
    if q.strip():
        text = q.strip()[:128]
        qs = qs.filter(filepath__icontains=text)
    if video is not None:
        qs = qs.filter(video=video)
    return _page(qs, before, limit, before_id, oldest=order == "oldest")


class ShotCountOut(Schema):
    name: str
    count: int
    last: Optional[datetime.datetime] = None


class ShotLibraryOut(ShotCountOut):
    id: int


class ShotSummaryOut(Schema):
    count: int
    videos: int
    size_kb: int
    first: Optional[datetime.datetime]
    last: Optional[datetime.datetime]
    libraries: list[ShotLibraryOut]  # every screenshot library the user has, empty ones too (none: how to make one)
    apps: list[ShotCountOut]
    months: list[ShotCountOut]  # "2026-07", newest first (the scrubber)
    review: int             # photos waiting on the review list


def _counts(rows, n):
    """[{name, count, last}] of the n biggest groups, from (name, date) pairs."""
    groups = {}
    for name, when in rows:
        count, last = groups.get(name, (0, None))
        groups[name] = (count + 1, when if last is None or (when and when > last) else last)
    biggest = sorted(groups.items(), key=lambda g: -g[1][0])[:n]
    return [{"name": name, "count": count, "last": last} for name, (count, last) in biggest]


@router.get("/summary", response=ShotSummaryOut, summary="Counts: in all, per library, per app and per month; the review list")
def summary(request):
    qs = shots(request)
    counts = {r["album_id"]: r for r in qs.values("album_id").annotate(count=Count("id"), last=Max("date_taken"))
              .order_by()}
    libs = [{"id": a.id, "name": a.name, "count": 0, "last": None, **counts.get(a.id, {})}
            for a in models.Album.objects.filter(id__in=libraries(request.user)).order_by("name")]
    agg = qs.aggregate(n=Count("id"), videos=Count("id", filter=Q(video=True)), size=Sum("size_total"),
                       first=Min("date_taken"), last=Max("date_taken"))
    months = [{"name": r["m"].strftime("%Y-%m"), "count": r["c"]} for r in
              qs.exclude(date_taken=None).annotate(m=TruncMonth("date_taken", tzinfo=user_tz(request.user)))
              .values("m").annotate(c=Count("id")).order_by("-m") if r["m"]]
    # Apps are in the names: one pass over them (short strings, a few ms for thousands).
    apps = ((detect.app_from_name(path.rsplit("/", 1)[-1]), when) for path, when in qs.values_list("filepath", "date_taken"))
    return {"count": agg["n"], "videos": agg["videos"], "size_kb": agg["size"] or 0, "first": agg["first"],
            "last": agg["last"], "libraries": libs, "apps": _counts(((app, when) for app, when in apps if app), 30),
            "months": months, "review": _review(request.user).count()}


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


def _routed(user):
    """Photos the user may move to screenshots: in a photo library they own or edit that sends its screenshots to a
    screenshot library they own or edit (Album.screenshots_to). Libraries that send them nowhere have no review."""
    return models.Photo.objects.filter(album_id__in=_photo_libraries(user),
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
    from .moves import move_many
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
    from .moves import keep_as_photos
    mine = models.Photo.objects.filter(album_id__in=_photo_libraries(request.user), id__in=payload.ids)
    return {"kept": keep_as_photos(mine.values("id"))}


class MoveBackIn(IdsIn):
    # A photo library you own or edit. Default: the one that sends its screenshots to the screenshot's library,
    # else your first.
    library_id: Optional[int] = None


@router.post("/move-to-photos", summary="Move screenshots to a photo library (they become photos)")
def move_to_photos(request, payload: MoveBackIn):
    libs = models.Album.objects.filter(id__in=_photo_libraries(request.user)).order_by("id")
    chosen = libs.filter(id=payload.library_id).first() if payload.library_id else None
    if (payload.library_id and chosen is None) or not libs.exists():
        raise HttpError(400, "No photo library of yours to move them to")
    items = list(shots(request, editable=True).filter(id__in=payload.ids).select_related("album"))
    groups = [(chosen or libs.filter(screenshots_to=source).first() or libs.first(), group)
              for source, group in _grouped(items, lambda s: s.album)]
    out = _move(groups)
    if out["moved"]:
        transaction.on_commit(photo_cache.bump)
    return out
