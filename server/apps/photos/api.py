"""/api/v3/photos/: read-only library access (timeline, albums, on this day, summary).

Media URLs are signed nginx paths (/private/... thumbnails, /photo_cdn/... originals),
percent-encoded and signed per request (signed.py).
"""

import datetime
import uuid
from typing import Literal, Optional

from django.db.models import Count, F, Max, Min, Q, Sum
from django.shortcuts import get_object_or_404
from ninja import Field, Query, Router, Schema
from ninja.errors import HttpError

from nilaya.apikeys.models import ApiKey
from nilaya.sdk.text import plain
from nilaya.users import preferences as prefs

from . import api_albums, api_insights, api_libraries, api_people, api_trash, browse, captions, favourites
from . import cache as photo_cache
from . import hidden as hidden_mode
from . import trash as trash_bin
from .api_albums import albums
from .api_libraries import libraries
from .api_common import (
    AlbumOut,
    IdsIn,
    LibraryOut,
    PageOut,
    PhotoOut,
    SummaryOut,
    YearGroup,
    _editable_library,
    _page,
    _random_pick,
    daily,
    library,
    seen,
    with_favourite,
)
from .days import day_range, photo_day
from .models import BROKEN_GPS, Favourite, LibraryMember, Photo

router = Router(tags=["photos"])


def _blur_range(qs, min_blur, max_blur):
    """Sharpness (blur score, normalised to 12 MP so big and small photos compare), photos only."""
    from django.db.models import Case, FloatField, Value, When
    from django.db.models.fields.json import KeyTextTransform
    from django.db.models.functions import Cast
    mp = Case(When(megapixels__gt=0, then=F("megapixels")), default=Value(12.0), output_field=FloatField())
    qs = qs.filter(video=False, ai_index_info__blur_score__isnull=False).annotate(
        sharp=Cast(KeyTextTransform("blur_score", "ai_index_info"), output_field=FloatField()) * (12.0 / mp))
    if min_blur is not None:
        qs = qs.filter(sharp__gte=min_blur)
    if max_blur is not None:
        qs = qs.filter(sharp__lte=max_blur)
    return qs


@router.get("/timeline", response=PageOut,
            summary="Newest first (order=oldest: oldest first); pass next_before and next_before_id back to get the next page")
def timeline(request, before: Optional[datetime.datetime] = None, limit: int = 120,
             video: Optional[bool] = None, country: str = "", city: str = "", before_id: Optional[uuid.UUID] = None,
             camera: str = "", objects: str = "", after: Optional[datetime.datetime] = None,
             q: str = "", camera_make: str = "", north: Optional[float] = None, south: Optional[float] = None,
             east: Optional[float] = None, west: Optional[float] = None, min_blur: Optional[float] = None,
             max_blur: Optional[float] = None, order: Literal["newest", "oldest"] = "newest", favourites: bool = False):
    if favourites:  # also the ones in shared albums, which aren't in your libraries
        mine = Favourite.objects.filter(user=request.user).values("photo_id")
        qs = seen(request, listing=True).filter(id__in=mine)
    else:
        qs = library(request.user, request, listing=True)
    if after:
        qs = qs.filter(date_taken__gte=after)  # with before: a time range (e.g. an event's photos)
    if q.strip():  # free text: a place, a camera or a detected object
        text = q.strip()[:128]
        match = (Q(location_city__icontains=text) | Q(location_country__icontains=text)
                 | Q(camera_make__icontains=text) | Q(camera_model__icontains=text))
        ids = browse.object_ids([text])
        if ids:
            match |= Q(id__in=browse.with_objects(qs, ids).values("id"))
        qs = qs.filter(match)
    if camera_make:
        qs = qs.filter(camera_make__icontains=camera_make)
    if None not in (north, south, east, west):  # a map area ("Photos in this area")
        qs = qs.filter(latitude__gte=south, latitude__lte=north)
        qs = qs.filter(longitude__gte=west, longitude__lte=east) if west <= east else \
            qs.filter(Q(longitude__gte=west) | Q(longitude__lte=east))
    if min_blur is not None or max_blur is not None:
        qs = _blur_range(qs, min_blur, max_blur)
    if camera:
        qs = qs.filter(camera_model=camera)
    if objects:
        qs = browse.with_objects(qs, browse.object_ids(objects.split(",")))
    if video is not None:
        qs = qs.filter(video=video)
    if country:
        qs = qs.filter(location_country=country)
    if city:
        qs = qs.filter(location_city=city)
    if order == "oldest":  # `before` is then the cursor of the previous page (it pages forward in time)
        return _page(qs, before, limit, before_id, oldest=True, user=request.user)
    return _page(qs, before, limit, before_id, user=request.user)


@router.get("/on-this-day", response=list[YearGroup], summary="Photos from today's date in earlier years")
def on_this_day(request, per_year: int = 12):
    tz = prefs.zone(request.user)
    today = prefs.today(request.user, tz)  # the user's day (their time zone and day start), not the server's
    per_year = max(1, min(per_year, 50))
    lib = with_favourite(library(request.user, request, listing=True), request.user).select_related("library")
    rollup = daily(request)
    if rollup is not None:
        # Month/day filters can't use an index (every call scanned the library): find the matching
        # days in the small per-day view, then read each day's photos by date range (indexed).
        days = sorted(set(rollup.filter(day__month=today.month, day__day=today.day, day__year__lt=today.year)
                          .values_list("day", flat=True)), reverse=True)
        out = []
        for d in days:
            lo, hi = day_range(request.user, d, d, tz)
            items = list(lib.filter(date_taken__gte=lo, date_taken__lt=hi).order_by("-date_taken")[:per_year])
            if items:
                out.append({"year": d.year, "items": items})
        return out
    qs = (lib.annotate(day=photo_day(request.user, tz))
          .filter(day__month=today.month, day__day=today.day, day__year__lt=today.year).order_by("-date_taken"))
    groups = {}
    for p in qs[:600]:
        bucket = groups.setdefault(p.day.year, [])
        if len(bucket) < per_year:
            bucket.append(p)
    return [{"year": y, "items": items} for y, items in sorted(groups.items(), reverse=True)]


@router.get("/summary", response=SummaryOut)
def summary(request):
    return photo_cache.cached(request, "summary:v2", lambda: _summary(request))  # v2: places leave out plane photos


def _summary(request):
    qs = library(request.user, request, listing=True)
    agg = qs.aggregate(photos=Count("id", filter=Q(video=False)), videos=Count("id", filter=Q(video=True)),
                       size=Sum("size_total_kb"), first=Min("date_taken"), last=Max("date_taken"))
    from .models import PLANE_ALTITUDE_M
    ground = qs.exclude(altitude__gte=PLANE_ALTITUDE_M)  # a flyover city isn't a place visited (NULL altitude = ground)
    top = lambda field: [{"name": r[field], "count": r["n"]} for r in
                         ground.exclude(**{f"{field}__isnull": True}).values(field).annotate(n=Count("id")).order_by("-n")[:8]]
    per_year = [{"year": r["date_taken__year"], "count": r["n"]} for r in
                qs.exclude(date_taken__isnull=True).values("date_taken__year").annotate(n=Count("id")).order_by("date_taken__year")]
    return {"photos": agg["photos"], "videos": agg["videos"], "size_kb": agg["size"] or 0,
            "first": agg["first"], "last": agg["last"], "countries": top("location_country"),
            "cities": top("location_city"), "per_year": per_year}


def _check_range(start, end, longest=400):
    if end < start or (end - start).days > longest:
        raise HttpError(400, f"Pick a range of up to {longest} days")


def _day_rows(request, start, end):
    """The user's days start..end from the live table, grouped by day (when the per-day view can't be used)."""
    tz = prefs.zone(request.user)
    lo, hi = day_range(request.user, start, end, tz)
    return (library(request.user, request, listing=True).filter(date_taken__gte=lo, date_taken__lt=hi)
            .annotate(day=photo_day(request.user, tz)).values("day"))


@router.get("/counts", response=dict[str, int], summary="Photos per day in [start, end] (the user's days; max 400)")
def counts(request, start: datetime.date, end: datetime.date):
    _check_range(start, end)
    rollup = daily(request)
    if rollup is None:
        rows = _day_rows(request, start, end).annotate(n=Count("id"))
    else:  # fast path: the materialized per-day view
        rows = rollup.filter(day__gte=start, day__lte=end).values("day").annotate(n=Sum("photos") + Sum("videos"))
    return {r["day"].isoformat(): r["n"] for r in rows if r["n"]}


@router.get("/points", summary="Photo locations in a map box, pre-aggregated (for heatmaps); [{lat, lng, count}]")
def points(request, south: float, west: float, north: float, east: float, year: Optional[int] = None,
           include_planes: bool = False, until_year: bool = False, max_alt: Optional[float] = None,
           library_id: Optional[int] = None):
    """year with until_year: every year up to and including it. max_alt: only photos taken at or below
    that altitude (metres; unknown altitude counts). library_id: one library only."""
    from .models import PhotoLocationCache
    if hidden_mode.show_hidden(request) or max_alt is not None:  # the view has no altitudes or hidden photos
        qs = library(request.user, request).exclude(latitude__isnull=True).exclude(longitude__isnull=True).exclude(BROKEN_GPS)
        qs = qs.filter(latitude__gte=south, latitude__lte=north)
        qs = qs.filter(longitude__gte=west, longitude__lte=east) if west <= east else \
            qs.filter(Q(longitude__gte=west) | Q(longitude__lte=east))
        if year:
            qs = qs.filter(date_taken__year__lte=year) if until_year else qs.filter(date_taken__year=year)
        if library_id:
            qs = qs.filter(library_id=library_id)
        if max_alt is not None:
            qs = qs.filter(Q(altitude__lte=max_alt) | Q(altitude__isnull=True))
        if not include_planes:
            from .models import PLANE_ALTITUDE_M
            qs = qs.exclude(altitude__gte=PLANE_ALTITUDE_M)
        rows = qs.values("latitude", "longitude").annotate(n=Count("id"))[:20000]
        return [{"lat": round(r["latitude"], 5), "lng": round(r["longitude"], 5), "count": r["n"]} for r in rows]
    libraries = LibraryMember.objects.filter(user=request.user).values("library_id")
    qs = PhotoLocationCache.objects.filter(library_id__in=libraries, lat__gte=south, lat__lte=north)
    qs = qs.filter(lng__gte=west, lng__lte=east) if west <= east else qs.filter(Q(lng__gte=west) | Q(lng__lte=east))
    if year:
        qs = qs.filter(dt_year__lte=year) if until_year else qs.filter(dt_year=year)
    if library_id:
        qs = qs.filter(library_id=library_id)
    if not include_planes:
        qs = qs.filter(Q(on_plane=False) | Q(on_plane__isnull=True))  # NULL altitude = unknown, not "on a plane"
    rows = qs.values("lat", "lng").annotate(n=Sum("cnt"))[:20000]
    return [{"lat": float(r["lat"]), "lng": float(r["lng"]), "count": int(r["n"])} for r in rows]


@router.get("/days", summary="Per day in [start, end] (the user's days): photos, videos, size_kb (day headers)")
def days(request, start: datetime.date, end: datetime.date):
    _check_range(start, end, longest=40_000)  # a page of the timeline can span decades where photos are few
    rollup = daily(request)
    if rollup is None:
        rows = _day_rows(request, start, end).annotate(
            photos=Count("id", filter=Q(video=False)), videos=Count("id", filter=Q(video=True)), size_kb=Sum("size_total_kb"))
    else:
        rows = rollup.filter(day__gte=start, day__lte=end).values("day").annotate(
            photos=Sum("photos"), videos=Sum("videos"), size_kb=Sum("size_total_kb"))
    return {r["day"].isoformat(): {"photos": r["photos"], "videos": r["videos"], "size_kb": r["size_kb"] or 0} for r in rows}


class Md5In(Schema):
    md5: list[str] = Field(..., min_length=1, max_length=1000)
    owned: bool = Field(False, description="Only count libraries you own, not ones shared with you (whose owner can "
                                           "delete the photo or stop sharing it)")


@router.post("/have", response=dict[str, uuid.UUID],
             summary="Which of these files are already in your libraries: {md5: photo id} for the ones that are "
                     "(MD5 of the file bytes, hex; up to 1000). A lookup sent as POST for the body size: photos:read is enough")
def have(request, payload: Md5In):
    """For the phone app: which of the phone's files the server already holds, and as which photo, so the two
    show as one. Hidden photos and libraries switched off in Sources count too: the question is whether the
    bytes are on the server, not whether they're showing."""
    wanted = {m.lower() for m in payload.md5 if len(m) == 32}
    mine = LibraryMember.objects.filter(user=request.user)
    if payload.owned:
        mine = mine.filter(library__owner=request.user)
    held = Photo.objects.filter(Q(md5_hash__in=wanted) | Q(live_md5__in=wanted), library_id__in=mine.values("library_id"))
    # A Live Photo's clip is held as its photo.
    return {md5: pk for pk, *both in held.values_list("id", "md5_hash", "live_md5") for md5 in both if md5 in wanted}


class SidebarOut(Schema):
    summary: SummaryOut
    albums: list[AlbumOut]
    libraries: list[LibraryOut]
    hidden_mode: dict
    trash: api_trash.TrashSummaryOut


@router.get("/sidebar", response=SidebarOut,
            summary="Summary, shared albums, libraries, show-hidden mode and Trash's size in one request")
def sidebar(request):
    return {"summary": summary(request), "albums": albums(request), "libraries": libraries(request),
            "hidden_mode": get_hidden_mode(request), "trash": api_trash.trash_summary(request)}


@router.post("/ingest", response={202: dict},
             summary="Import new files from your libraries' Ingest folders, screenshot libraries included "
                     "(owners/editors)")
def ingest(request):
    from .tasks import ingest_all_photos
    # Any kind of library: the task ingests screenshot libraries too.
    if not LibraryMember.all_kinds.filter(user=request.user).editing().exists():
        raise HttpError(403, "You don't own or edit any library")
    ingest_all_photos.delay(user_id=request.user.id)
    return 202, {"status": "started"}


@router.post("/{uuid:photo_id}/delete-original", summary="Delete the original/RAW kept next to a photo (owners/editors, browser only)")
def delete_original(request, photo_id: uuid.UUID):
    import os

    from django.db import transaction
    if isinstance(getattr(request, "auth", None), ApiKey):
        raise HttpError(403, "Deleting files needs a signed-in browser session")
    p = Photo.objects.select_related("library").filter(id=photo_id).first()
    if p is None:
        raise HttpError(404, "Not found")
    if not request.user.is_superuser and not _editable_library(request.user).filter(id=p.id).exists():
        raise HttpError(403, "Only owners and editors of this library can delete originals.")
    freed_kb = 0
    # Only a separate original: never the optimized file the app shows (same path, or resolving to it).
    if p.orig_filepath and p.orig_filepath != p.filepath:
        if p.library and p.library.path:
            orig = os.path.normpath(os.path.join(p.library.path, p.orig_filepath))
            shown = os.path.normpath(os.path.join(p.library.path, p.filepath))
            if orig != shown and os.path.exists(orig):
                try:
                    freed_kb = os.path.getsize(orig) // 1024
                    os.remove(orig)
                except OSError:
                    pass
        # The original's own row (if it was ever imported as an item); never p itself.
        Photo.objects.filter(library=p.library, filepath=p.orig_filepath).exclude(id=p.id).delete()
        p.orig_filepath = None
        p.update_file_sizes()
        p.save()
        transaction.on_commit(photo_cache.schedule_matview_refresh)  # sizes per day
    return {"size_kb": p.size_kb, "size_total_kb": p.size_total_kb, "freed_kb": freed_kb}


class ObjectOut(Schema):
    id: int
    name: str


class PhotoDetailOut(PhotoOut):
    filename: str
    library: str
    mimetype: Optional[str]
    size_kb: Optional[int]
    size_total_kb: Optional[int]
    megapixels: Optional[float]
    camera_make: Optional[str]
    camera_model: Optional[str]
    exposure: Optional[str]
    fnumber: Optional[str]
    isospeed: Optional[str]
    shutterspeed: Optional[str]
    aperture: Optional[str]
    flash: Optional[str]
    focallength: Optional[str]
    altitude: Optional[float]
    framerate: Optional[int]
    bitrate: Optional[int]
    colour: str
    has_raw: bool
    has_orig: bool
    blur: Optional[int]
    objects: list[ObjectOut]
    faces: list[api_people.PhotoFaceOut]  # who's in it, for you (not the faces you hid)
    hidden: bool
    mine: bool

    # Camera details come from exif (photofile.EXIF_FIELDS); the names here stay as they were.
    @staticmethod
    def resolve_exposure(o): return o.camera_detail("exposure")
    @staticmethod
    def resolve_fnumber(o): return o.camera_detail("fnumber")
    @staticmethod
    def resolve_isospeed(o): return o.camera_detail("isospeed")
    @staticmethod
    def resolve_shutterspeed(o): return o.camera_detail("shutterspeed")
    @staticmethod
    def resolve_aperture(o): return o.camera_detail("aperture")
    @staticmethod
    def resolve_flash(o): return o.camera_detail("flash")
    @staticmethod
    def resolve_focallength(o): return o.camera_detail("focallength")
    @staticmethod
    def resolve_filename(o): return o.filepath.rsplit("/", 1)[-1]
    @staticmethod
    def resolve_library(o): return o.library.name
    @staticmethod
    def resolve_megapixels(o): return o.megapixels if o.megapixels is not None else o.calculate_megapixels()
    @staticmethod
    def resolve_has_raw(o): return bool(o.raw_filepath)
    @staticmethod
    def resolve_has_orig(o): return bool(o.orig_filepath)
    @staticmethod
    def resolve_objects(o):
        ids = sorted(set((o.ai_index_info or {}).get("objects") or []))
        # A retired label's id isn't shown.
        return [{"id": i, "name": browse.object_label(i)} for i in ids if i in browse.ID_TO_NAMES]
    @staticmethod
    def resolve_faces(o, context): return api_people.photo_faces(o, context["request"].user)
    @staticmethod
    def resolve_mine(o, context): return hidden_mode.can_control(o, context["request"].user)  # may hide/unhide


@router.get("/game/round", response=PhotoOut, summary="Geoguessr: a random geotagged photo from your libraries")
def game_round(request):
    p = (with_favourite(library(request.user, request, listing=True), request.user).exclude(latitude__isnull=True).exclude(longitude__isnull=True)
         .exclude(BROKEN_GPS).filter(video=False).select_related("library"))
    p = _random_pick(p)
    if p is None:
        raise HttpError(404, "No geotagged photos yet")
    return p


@router.get("/locate/next", response=PhotoOut, summary="Location entry: the next photo without a location (optionally a year/month)")
def locate_next(request, year: Optional[int] = None, month: Optional[int] = None, zero: bool = False,
                exclude: list[uuid.UUID] = Query([], max_length=200, description="Photos skipped this session")):
    qs = with_favourite(library(request.user, request, listing=True), request.user).select_related("library")
    if exclude:
        qs = qs.exclude(id__in=exclude)
    if year:
        qs = qs.filter(date_taken__year=year)
    if month:
        qs = qs.filter(date_taken__month=month)
    qs = qs.filter(BROKEN_GPS).order_by("-date_taken") if zero else \
        qs.filter(Q(latitude__isnull=True) | Q(longitude__isnull=True))
    p = qs.first() if zero else _random_pick(qs)
    if p is None:
        raise HttpError(404, "Every photo here has a location")
    return p


class LocationIn(Schema):
    """Both null clears the location."""
    lat: Optional[float] = Field(..., ge=-90, le=90)
    lng: Optional[float] = Field(..., ge=-180, le=180)


@router.post("/{uuid:photo_id}/location", response=PhotoOut, summary="Set a photo's location (library owners/editors)")
def set_location(request, photo_id: uuid.UUID, payload: LocationIn):
    from django.db import transaction
    if (payload.lat is None) != (payload.lng is None):
        raise HttpError(422, "Give both lat and lng, or both null to clear")
    p = get_object_or_404(with_favourite(_editable_library(request.user), request.user).select_related("library").distinct(),
                          id=photo_id)
    p.set_location(payload.lat, payload.lng)
    # Only the heat-map view has locations (photos_photo_daily doesn't change). Queued and coalesced:
    # saving one location after another refreshes the view once per burst, not once per save.
    transaction.on_commit(lambda: photo_cache.schedule_matview_refresh(("photos_photo_location_cache",)))
    return p


class CaptionIn(Schema):
    caption: str = Field(..., max_length=captions.MAX, description="Empty clears it")


@router.post("/{uuid:photo_id}/caption", response=PhotoOut,
             summary="Write a photo's caption (library owners/editors); the file isn't changed")
def set_caption(request, photo_id: uuid.UUID, payload: CaptionIn):
    p = get_object_or_404(with_favourite(_editable_library(request.user), request.user).select_related("library"), id=photo_id)
    p.caption = plain(payload.caption)
    Photo.objects.filter(id=p.id).update(caption=p.caption)  # no save: the cached totals don't have captions
    return p


def _viewable(request, photo_id):
    """One photo from your libraries, or from a shared album you own or were added to."""
    p = with_favourite(seen(request), request.user).select_related("library").filter(id=photo_id).first()
    if p is None:
        raise HttpError(404, "Not found")
    return p


@router.get("/{uuid:photo_id}/details", response=PhotoDetailOut, summary="Everything known about one photo (info panel); trash=true: one in Trash")
def photo_details(request, photo_id: uuid.UUID, trash: bool = False):
    if trash:
        return get_object_or_404(trash_bin.visible(request).select_related("library"), id=photo_id)
    return _viewable(request, photo_id)


@router.get("/{uuid:photo_id}", response=PhotoOut, summary="One photo (from your libraries or a shared album you're in)")
def photo(request, photo_id: uuid.UUID):
    return _viewable(request, photo_id)


# ---------------------------------------------------------------- hidden photos


class HideIn(Schema):
    ids: list[uuid.UUID] = Field(..., max_length=1000)
    hidden: bool = True


class HiddenModeIn(Schema):
    show: bool




@router.post("/delete", summary="Put photos in Trash, restorable for a while (library owners/editors, from a browser or a signed-in phone)")
def delete_photos(request, payload: IdsIn):
    key = getattr(request, "auth", None)
    if isinstance(key, ApiKey) and not key.device_id:
        raise HttpError(403, "Deleting photos needs a signed-in browser session or phone")
    photos = list(_editable_library(request.user).filter(id__in=payload.ids).select_related("library").distinct())
    if photos:
        trash_bin.put(photos)
    return {"deleted": len(photos)}


@router.post("/hide", summary="Hide or unhide photos in a library you own, or that you imported to one you still own or edit")
def hide(request, payload: HideIn):
    changed = Photo.objects.filter(hidden_mode.controls(request.user), id__in=payload.ids) \
        .exclude(hidden=payload.hidden).update(hidden=payload.hidden)
    if changed:
        from django.db import transaction
        transaction.on_commit(photo_cache.schedule_matview_refresh)  # both views leave hidden photos out
    return {"changed": changed}


@router.get("/hidden-mode", summary="Whether show-hidden mode is on for this browser session")
def get_hidden_mode(request):
    return {"show": hidden_mode.show_hidden(request), "minutes": int(hidden_mode.WINDOW.total_seconds() // 60)}


@router.post("/hidden-mode", summary="Turn show-hidden mode on or off (browser session only; off after 30 minutes)")
def set_hidden_mode(request, payload: HiddenModeIn):
    if isinstance(getattr(request, "auth", None), ApiKey):
        raise HttpError(403, "Show-hidden mode can only be turned on from a signed-in browser")
    return {"show": hidden_mode.set_show_hidden(request, payload.show)}


# Shared albums, Trash and browse/stats/storage/superlatives live in their own modules.
router.add_router("", api_albums.router)
router.add_router("", favourites.router)
router.add_router("", api_libraries.router)
router.add_router("", api_insights.router)
router.add_router("", api_people.router)
router.add_router("", api_trash.router)
