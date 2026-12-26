"""Shared parts of /api/v3/photos/: the photo, page, library and album schemas, the library a user can see
(hidden photos left out), the per-day rollup and keyset paging. Media URLs are the signed nginx paths
(/private/... thumbnails, /photo_cdn/... originals), percent-encoded and signed per request (signed.py)."""

import datetime
import uuid
from typing import Optional

from django.db.models import Exists, OuterRef, Q
from ninja import Field, Schema

from nilaya.users import preferences

from . import hidden as hidden_mode
from . import signed
from .models import Album, AlbumPhoto, Favourite, LibraryMember, Photo


class PhotoOut(Schema):
    id: uuid.UUID
    thumb_url: str
    url: str       # the library file (downloads, "open original")
    view_url: str  # what to show: the same file, or a JPEG of a HEIF photo (photos/imaging.py)
    live_url: Optional[str] = None  # the clip of a Live Photo or motion photo (photos/live.py)
    width: Optional[int]
    height: Optional[int]
    aspect: float
    date_taken: Optional[datetime.datetime]
    video: bool
    duration_s: Optional[int]
    city: Optional[str]  # the place: the city, or the national park (place_names.py)
    state: Optional[str]
    country: Optional[str]
    lat: Optional[float]
    lon: Optional[float]
    camera: Optional[str]
    library_id: int
    size_kb: Optional[int] = None        # optimized file (what the app serves)
    size_total_kb: Optional[int] = None  # including originals/RAW
    megapixels: Optional[float] = None
    has_raw: bool = False
    has_orig: bool = False
    blur: Optional[int] = None
    caption: str = ""
    favourite: bool = False  # yours; always false in album covers and shared links

    @staticmethod
    def resolve_thumb_url(obj):
        return signed.thumb_url(obj)

    @staticmethod
    def resolve_url(obj):
        return signed.file_url(obj)

    @staticmethod
    def resolve_view_url(obj):
        return signed.view_url(obj)

    @staticmethod
    def resolve_live_url(obj):
        return signed.live_url(obj)

    @staticmethod
    def resolve_aspect(obj):
        return round((obj.thumbnail_width or 200) / (obj.thumbnail_height or 200), 4)

    @staticmethod
    def resolve_city(obj):
        return obj.location_city

    @staticmethod
    def resolve_state(obj):
        return obj.location_admin1

    @staticmethod
    def resolve_country(obj):
        return obj.location_country

    @staticmethod
    def resolve_lat(obj):
        return obj.latitude

    @staticmethod
    def resolve_lon(obj):
        return obj.longitude

    @staticmethod
    def resolve_camera(obj):
        return " ".join(filter(None, (obj.camera_make, obj.camera_model))) or None

    @staticmethod
    def resolve_has_raw(obj):
        return bool(obj.raw_filepath)

    @staticmethod
    def resolve_has_orig(obj):
        return bool(obj.orig_filepath)

    @staticmethod
    def resolve_caption(obj):
        return obj.caption or ""

    @staticmethod
    def resolve_favourite(obj):
        return getattr(obj, "favourite", False)  # there when the query asked for it (with_favourite)

    @staticmethod
    def resolve_blur(obj):
        info = obj.ai_index_info or {}
        return info.get("blur_score") if isinstance(info, dict) else None


class PageOut(Schema):
    items: list[PhotoOut]
    next_before: Optional[datetime.datetime]
    next_before_id: Optional[uuid.UUID] = None  # pass both back: photos can share a timestamp


class LibraryOut(Schema):
    id: int
    name: str
    role: str
    visible: bool
    count: int
    faces: bool  # faces are looked for in it (Photos › People); owners and editors switch it


class AlbumOut(Schema):
    id: uuid.UUID
    name: str
    description: Optional[str]
    public: bool
    mine: bool
    owner: str = ""  # username
    count: int
    videos: int = 0
    size_kb: int = 0
    first: Optional[datetime.datetime] = None  # oldest and newest photo
    last: Optional[datetime.datetime] = None
    cover: Optional[PhotoOut]


class YearGroup(Schema):
    year: int
    items: list[PhotoOut]


class SummaryOut(Schema):
    photos: int
    videos: int
    size_kb: int
    first: Optional[datetime.datetime]
    last: Optional[datetime.datetime]
    countries: list[dict]
    cities: list[dict]
    per_year: list[dict]


def library(user, request=None, listing=False):
    """Every photo the user can see through the libraries they are members of.
    Hidden photos are left out unless the owner has show-hidden mode on (pass the request).
    listing=True also leaves out libraries switched off in Sources (the timeline and other listings);
    direct access to a photo ignores that switch."""
    subs = LibraryMember.objects.filter(user=user)
    if listing:
        subs = subs.filter(visible=True)
    # file_not_available is a stale flag from old scripts; those files exist (owner, 2026-11-05), so they
    # count and show like any other photo.
    qs = Photo.objects.filter(library_id__in=subs.values("library_id"))
    return hidden_mode.visible(qs, request)


def seen(request, listing=False):
    """library(), and the photos of shared albums the user owns or was added to."""
    albums = Album.objects.filter(Q(owner=request.user) | Q(members__user=request.user))
    subs = LibraryMember.objects.filter(user=request.user)
    if listing:
        subs = subs.filter(visible=True)
    return hidden_mode.visible(Photo.objects.filter(
        Q(library_id__in=subs.values("library_id"))
        | Q(id__in=AlbumPhoto.objects.filter(album__in=albums).values("photo_id"))), request)


def with_favourite(qs, user):
    """Each photo's `favourite`: whether `user` gave it a heart (PhotoOut reads it), in the same query."""
    return qs.annotate(favourite=Exists(Favourite.objects.filter(user=user, photo=OuterRef("pk"))))


def daily(request):
    """The per-day rollup view for this user's libraries, or None when it can't be used: show-hidden mode needs
    the live table, and the view's days are in settings.TIME_ZONE and begin at PhotoDaily.DAY_OFFSET (the default
    day start), so another time zone or day start reads the live table (days.photo_day)."""
    from django.conf import settings

    from nilaya.users.preferences import day_offset

    from .days import same_zone
    from .models import PhotoDaily
    if hidden_mode.show_hidden(request) or not same_zone(preferences.zone(request.user).key, settings.TIME_ZONE):
        return None
    if day_offset(request.user) != PhotoDaily.DAY_OFFSET:
        return None
    libraries = LibraryMember.objects.filter(user=request.user, visible=True).values("library_id")  # Sources switch, like listing=True
    return PhotoDaily.objects.filter(library_id__in=libraries)


def _random_pick(qs):
    """A random row without ORDER BY random() (which sorts the whole library): photo ids are random
    UUIDs, so take the first one at or after a random UUID, wrapping around."""
    pivot = uuid.uuid4()
    return qs.filter(id__gte=pivot).order_by("id").first() or qs.filter(id__lt=pivot).order_by("-id").first()


def _page(qs, before, limit, before_id=None, oldest=False, user=None):
    """Newest first (or oldest first), keyset-paged on (date_taken, id) so photos with the same timestamp
    aren't skipped. The cursor (next_before, next_before_id) is the last item returned either way. `user`: whose
    hearts the photos carry."""
    qs = qs.exclude(date_taken__isnull=True)
    anchor = qs.filter(id=before_id).values_list("date_taken", flat=True).first() if before_id else None
    past = "gt" if oldest else "lt"
    if anchor:  # the exact stored timestamp (JSON rounds to milliseconds, so don't trust the echoed one)
        qs = qs.filter(Q(**{f"date_taken__{past}": anchor}) | Q(date_taken=anchor, **{f"id__{past}": before_id}))
    elif before:
        qs = qs.filter(**{f"date_taken__{past}": before})
    limit = max(1, min(limit, 300))
    order = ("date_taken", "id") if oldest else ("-date_taken", "-id")
    if user:
        qs = with_favourite(qs, user)
    items = list(qs.select_related("library").order_by(*order)[: limit + 1])
    more = len(items) > limit
    items = items[:limit]
    last = items[-1] if more and items else None
    return {"items": items, "next_before": last.date_taken if last else None, "next_before_id": last.id if last else None}


def _editable_library(user):
    """Photos in libraries the user owns or edits (viewers can't change or delete)."""
    return Photo.objects.filter(library_id__in=LibraryMember.objects.filter(user=user).editing().values("library_id"))


class IdsIn(Schema):
    ids: list[uuid.UUID] = Field(..., min_length=1, max_length=1000)
