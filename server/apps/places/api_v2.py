"""/api/v3/places/: saved places in groups (your own groups plus public ones, read-only).

Photo-derived features (photos here, visits, suggestions, most visited) live in places/api_photos.py, mounted only
while the places.photos integration is on (nilaya/registry.py).
Stats are places data, so a places-only API key gets them, with most visited (from photos) left empty.
"""

import datetime
import json
import math
import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Literal, Optional

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from ninja import Field, File, Form, Query, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile
from placewise.geo import distance as _distance

from nilaya import registry
from nilaya.apikeys.auth import allows_also
from nilaya.sdk.signals import place_deleted
from nilaya.users import preferences

from .importers import ALTITUDE_LIMIT, CATEGORIES, STATUSES, _parse_geojson, _parse_kml
from .models import Group, Place

router = Router(tags=["places"])
Status = Literal["saved", "want_to_go", "visited"]

DUPLICATE_M = 50           # import: same name this close = duplicate
CELL = 1000                # photo grid cells per degree (0.001 deg = ~111 m of latitude)
CELL_M = 111_320 / CELL
MAX_IMPORT_BYTES = 5 * 1024 * 1024


class GroupOut(Schema):
    id: uuid.UUID
    name: str
    description: str
    public: bool
    mine: bool
    count: int
    visible: bool = False   # shown on my map (per person; hidden by default)
    archived: bool = False  # set by the owner


class GroupIn(Schema):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    public: bool = False


class GroupPatch(Schema):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    public: Optional[bool] = None
    archived: Optional[bool] = None


class VisibilityIn(Schema):
    visible: bool


class PlaceOut(Schema):
    id: uuid.UUID
    group_id: uuid.UUID
    name: str
    description: str
    latitude: float
    longitude: float
    altitude: Optional[float]
    category: str
    address: str
    rating: Optional[int]
    notes: str
    status: Status
    visited_on: Optional[datetime.date]
    updated_at: datetime.datetime


class PlaceIn(Schema):
    group_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=200)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    altitude: Optional[float] = Field(None, ge=-ALTITUDE_LIMIT, le=ALTITUDE_LIMIT)
    category: str = "other"
    description: str = ""
    address: str = ""
    rating: Optional[int] = Field(None, ge=1, le=5)
    notes: str = ""
    status: Status = "saved"
    visited_on: Optional[datetime.date] = None


class PlacePatch(Schema):
    group_id: Optional[uuid.UUID] = None
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    altitude: Optional[float] = Field(None, ge=-ALTITUDE_LIMIT, le=ALTITUDE_LIMIT)
    category: Optional[str] = None
    description: Optional[str] = None
    address: Optional[str] = None
    rating: Optional[int] = Field(None, ge=0, le=5)  # 0 clears the rating
    notes: Optional[str] = None
    status: Optional[Status] = None
    visited_on: Optional[datetime.date] = None


class CategoryCount(Schema):
    key: str
    label: str
    count: int


class VisitedPlace(Schema):
    id: uuid.UUID
    name: str
    category: str
    visits: int
    last_visit: Optional[datetime.date]


class StatsOut(Schema):
    total: int
    by_status: dict[str, int]
    by_category: list[CategoryCount]
    most_visited: list[VisitedPlace]


class ImportOut(Schema):
    format: str
    found: int
    new: int
    duplicates: int
    invalid: int
    created: int
    sample: list[str]


# ---------- helpers ----------

def _visible_groups(user):
    return Group.objects.filter(Q(owner=user) | Q(public=True))


def _own_group(user, group_id):
    return get_object_or_404(Group, id=group_id, owner=user)


def _clean(data):
    if "category" in data and data["category"] not in CATEGORIES:
        raise HttpError(400, "Unknown category")
    for key in ("latitude", "longitude", "altitude"):
        if data.get(key) is not None:
            data[key] = Decimal(str(data[key])).quantize(Decimal("0.000001"))
    if data.get("rating") == 0:
        data["rating"] = None
    return data


def _dist_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in metres (placewise.geo, haversine)."""
    return _distance(lat1, lon1, lat2, lon2, units="m")


def _cell(lat, lon):
    return round(lat * CELL), round(lon * CELL)


def _index(rows):
    """Grid index of (lat, lon, ...) tuples for fast "anything within r metres" lookups."""
    idx = defaultdict(list)
    for row in rows:
        idx[_cell(row[0], row[1])].append(row)
    return idx


def _near(idx, lat, lon, r):
    """Rows of a grid index within r metres of (lat, lon)."""
    cy, cx = _cell(lat, lon)
    ky = math.ceil(r / CELL_M)
    kx = min(math.ceil(r / (CELL_M * max(math.cos(math.radians(lat)), 0.01))), 60)
    for dy in range(-ky, ky + 1):
        for dx in range(-kx, kx + 1):
            for row in idx.get((cy + dy, cx + dx), ()):
                if _dist_m(lat, lon, row[0], row[1]) <= r:
                    yield row


# ---------- groups ----------

@router.get("/categories", summary="Place categories")
def categories(request):
    return [{"key": k, "label": v} for k, v in Place.CATEGORY_CHOICES]


@router.get("/groups", response=list[GroupOut])
def list_groups(request, include_archived: bool = False):
    from .models import GroupPreference
    groups = _visible_groups(request.user).annotate(count=Count("places")).order_by("name")
    if not include_archived:
        groups = groups.filter(archived=False)
    shown = set(GroupPreference.objects.filter(user=request.user, visible=True).values_list("group_id", flat=True))
    return [{**{f: getattr(g, f) for f in ("id", "name", "description", "public", "count", "archived")},
             "mine": g.owner_id == request.user.id, "visible": g.id in shown} for g in groups]


def _set_visible(user, group_id, visible):
    from .models import GroupPreference
    get_object_or_404(_visible_groups(user), id=group_id)
    GroupPreference.objects.update_or_create(user=user, group_id=group_id, defaults={"visible": visible})


@router.put("/groups/{uuid:group_id}/visibility", summary="Show or hide a group's places on your map")
def set_group_visibility(request, group_id: uuid.UUID, payload: VisibilityIn):
    _set_visible(request.user, group_id, payload.visible)
    return {"id": group_id, "visible": payload.visible}


@router.post("/groups/{uuid:group_id}/only", summary="Show only this group on your map")
def only_group(request, group_id: uuid.UUID):
    from .models import GroupPreference
    _set_visible(request.user, group_id, True)
    GroupPreference.objects.filter(user=request.user).exclude(group_id=group_id).update(visible=False)
    return {"id": group_id, "visible": True}


@router.post("/groups", response={201: GroupOut})
def create_group(request, payload: GroupIn):
    from .models import GroupPreference
    g = Group.objects.create(owner=request.user, **payload.dict())
    GroupPreference.objects.create(user=request.user, group=g, visible=True)  # a new group shows on its creator's map
    return 201, {**payload.dict(), "id": g.id, "mine": True, "count": 0, "visible": True}


@router.patch("/groups/{uuid:group_id}", response=GroupOut)
def update_group(request, group_id: uuid.UUID, payload: GroupPatch):
    g = _own_group(request.user, group_id)
    for key, value in payload.dict(exclude_unset=True).items():
        if value is not None:  # every field is required: null leaves it as it is
            setattr(g, key, value)
    g.save()
    from .models import GroupPreference
    shown = GroupPreference.objects.filter(user=request.user, group=g, visible=True).exists()
    return {**{f: getattr(g, f) for f in ("id", "name", "description", "public", "archived")},
            "mine": True, "count": g.places.count(), "visible": shown}


@router.delete("/groups/{uuid:group_id}", response={204: None})
def delete_group(request, group_id: uuid.UUID):
    group = _own_group(request.user, group_id)
    with transaction.atomic():
        ids = list(group.places.values_list("id", flat=True))
        group.delete()
        if ids:
            place_deleted.send(sender=Place, owner=request.user, ids=ids)
    return 204, None


@router.get("/groups/{uuid:group_id}/export", summary="Download a group as GeoJSON")
def export_group(request, group_id: uuid.UUID):
    group = get_object_or_404(_visible_groups(request.user), id=group_id)
    features = []
    for p in group.places.all():
        coords = [float(p.longitude), float(p.latitude)] + ([float(p.altitude)] if p.altitude is not None else [])
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": coords}, "properties": {
            "name": p.name, "category": p.category, "status": p.status,
            "visited_on": p.visited_on.isoformat() if p.visited_on else None, "rating": p.rating,
            "address": p.address or None, "description": p.description, "notes": p.notes}})
    body = json.dumps({"type": "FeatureCollection", "name": group.name, "features": features},
                      ensure_ascii=False, indent=1)
    response = HttpResponse(body, content_type="application/geo+json")
    response["Content-Disposition"] = f'attachment; filename="{slugify(group.name) or "places"}.geojson"'
    return response


# ---------- import ----------

@router.post("/import", response=ImportOut,
             summary="Import GeoJSON, Google Takeout 'Saved Places.json' or KML into one of your groups")
def import_places(request, file: File[UploadedFile], group_id: Form[uuid.UUID], dry_run: Form[bool] = False):
    group = _own_group(request.user, group_id)
    if file.size > MAX_IMPORT_BYTES:
        raise HttpError(413, f"File is too large (the limit is {MAX_IMPORT_BYTES // (1024 * 1024)} MB)")
    data = file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise HttpError(413, "File is too large")
    if data.lstrip()[:1] == b"<" or (file.name or "").lower().endswith(".kml"):
        fmt, items = _parse_kml(data)
    else:
        try:
            fmt, items = _parse_geojson(data.decode("utf-8-sig"))
        except UnicodeDecodeError:
            raise HttpError(400, "The file must be UTF-8 text")
    norm = lambda s: " ".join(s.lower().split())  # noqa: E731
    seen = _index((float(la), float(lo), norm(n)) for n, la, lo in
                  group.places.values_list("name", "latitude", "longitude"))
    new, duplicates = [], 0
    for it in filter(None, items):
        lat, lon, key = float(it["latitude"]), float(it["longitude"]), norm(it["name"])
        if any(row[2] == key for row in _near(seen, lat, lon, DUPLICATE_M)):
            duplicates += 1
            continue
        seen[_cell(lat, lon)].append((lat, lon, key))
        new.append(it)
    created = 0
    if not dry_run and new:
        with transaction.atomic():
            created = len(Place.objects.bulk_create([Place(group=group, **it) for it in new]))
    return {"format": fmt, "found": len(items), "new": len(new), "duplicates": duplicates,
            "invalid": sum(1 for it in items if it is None), "created": created,
            "sample": [it["name"] for it in new[:8]]}


@router.get("/stats", response=StatsOut, summary="Your places by category and status, and the most visited "
            "(an API key needs photos access too for most visited, else it's empty)")
def stats(request):
    own = Place.objects.filter(group__owner=request.user)
    by_status = dict.fromkeys(STATUSES, 0)
    by_status.update({r["status"]: r["n"] for r in own.values("status").annotate(n=Count("id")).order_by()})
    by_category = [{"key": r["category"], "label": CATEGORIES.get(r["category"], r["category"]), "count": r["n"]}
                   for r in own.values("category").annotate(n=Count("id")).order_by("-n", "category")]
    visited = []
    if registry.on("places.photos") and allows_also(request, "photos"):  # most visited: from your photos
        from .api_photos import most_visited
        visited = most_visited(request.user, own)
    return {"total": sum(by_status.values()), "by_status": by_status, "by_category": by_category,
            "most_visited": visited}


class PinOut(Schema):
    """Just what the map draws; the rest comes from GET /places/{id} when a place is opened."""
    id: uuid.UUID
    group_id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    category: str
    status: Status
    rating: Optional[int]
    address: str  # list rows show it
    visited_on: Optional[datetime.date]


@router.get("/pins", response=list[PinOut], summary="Map pins: like the list (same filters) with only the fields a map needs")
def list_pins(request, group: Optional[uuid.UUID] = None, category: Optional[str] = None, q: str = "",
              status: Optional[Status] = None, min_rating: Optional[int] = Query(None, ge=1, le=5),
              south: Optional[float] = None, west: Optional[float] = None,
              north: Optional[float] = None, east: Optional[float] = None, visible: bool = False):
    # About a tenth of the full list's size with thousands of places, and no model objects built.
    qs = _places(request, group, category, q, status, min_rating, south, west, north, east, visible)
    return list(qs.order_by("name").values(*PinOut.model_fields))


@router.get("", response=list[PlaceOut], summary="Places (optionally one group, a category, a search or a map box)")
def list_places(request, group: Optional[uuid.UUID] = None, category: Optional[str] = None, q: str = "",
                status: Optional[Status] = None, min_rating: Optional[int] = Query(None, ge=1, le=5),
                south: Optional[float] = None, west: Optional[float] = None,
                north: Optional[float] = None, east: Optional[float] = None, visible: bool = False):
    return list(_places(request, group, category, q, status, min_rating, south, west, north, east, visible).order_by("name"))


def _places(request, group, category, q, status, min_rating, south, west, north, east, visible):
    groups = _visible_groups(request.user)
    if visible:  # only the groups I've turned on (and never archived ones): the map's normal load
        from .models import GroupPreference
        groups = groups.filter(archived=False, id__in=GroupPreference.objects.filter(
            user=request.user, visible=True).values("group_id"))
    qs = Place.objects.filter(group__in=groups)
    if group is not None:
        qs = qs.filter(group_id=group)
    if category:
        qs = qs.filter(category=category)
    if status:
        qs = qs.filter(status=status)
    if min_rating:
        qs = qs.filter(rating__gte=min_rating)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(address__icontains=q) | Q(notes__icontains=q) | Q(description__icontains=q))
    if None not in (south, west, north, east):
        qs = qs.filter(latitude__gte=south, latitude__lte=north)
        qs = qs.filter(longitude__gte=west, longitude__lte=east) if west <= east else \
            qs.filter(Q(longitude__gte=west) | Q(longitude__lte=east))  # box crosses the antimeridian
    return qs


@router.post("", response={201: PlaceOut})
def create_place(request, payload: PlaceIn):
    data = _clean(payload.dict())
    data["group"] = _own_group(request.user, data.pop("group_id"))
    if data["status"] == "visited" and not data["visited_on"]:
        data["visited_on"] = preferences.local_date(request.user)
    return 201, Place.objects.create(**data)


@router.get("/{uuid:place_id}", response=PlaceOut)
def get_place(request, place_id: uuid.UUID):
    return get_object_or_404(Place, id=place_id, group__in=_visible_groups(request.user))


@router.patch("/{uuid:place_id}", response=PlaceOut)
def update_place(request, place_id: uuid.UUID, payload: PlacePatch):
    place = get_object_or_404(Place, id=place_id, group__owner=request.user)
    nullable = {"altitude", "address", "rating", "visited_on", "status"}  # status: dropped below
    data = _clean({k: v for k, v in payload.dict(exclude_unset=True).items() if v is not None or k in nullable})
    if "address" in data and data["address"] is None:
        data["address"] = ""  # null clears it
    if "group_id" in data:
        data["group"] = _own_group(request.user, data.pop("group_id"))
    if data.get("status") is None:
        data.pop("status", None)  # status can't be cleared, only changed
    elif data["status"] == "visited" and "visited_on" not in data and not place.visited_on:
        data["visited_on"] = preferences.local_date(request.user)
    for key, value in data.items():
        setattr(place, key, value)
    place.save()
    return place


@router.delete("/{uuid:place_id}", response={204: None})
def delete_place(request, place_id: uuid.UUID):
    place = get_object_or_404(Place, id=place_id, group__owner=request.user)
    with transaction.atomic():
        place.delete()
        place_deleted.send(sender=Place, owner=request.user, ids=[place_id])
    return 204, None
