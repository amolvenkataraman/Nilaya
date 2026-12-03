"""/api/v2/places/: saved places in groups (your own groups plus public ones, read-only).

Photo-derived features (photos here, visits, suggestions, most visited) read only the photos
the user can see through `photos.api_v2.library` (which also leaves hidden photos out), and an API key
needs photos access for them as well as places access (apikeys.auth.require_also).
"""

import datetime
import json
import math
import uuid
from collections import Counter, defaultdict
from decimal import Decimal
from typing import Literal, Optional

from django.core.cache import cache
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.db.models.functions import Round, TruncDate
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from ninja import Field, File, Form, Query, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile
from placewise.geo import distance as _distance

from apikeys.auth import require_also
from photos.api_v2 import PhotoOut, library
from photos.models import BROKEN_GPS

from .importers import ALTITUDE_LIMIT, CATEGORIES, STATUSES, _parse_geojson, _parse_kml
from .models import Location, LocationGroup

router = Router(tags=["places"])
Status = Literal["saved", "want_to_go", "visited"]

PHOTO_RADIUS_M = 150       # "photos here" and visits
SUGGEST_EXCLUDE_M = 200    # a frequent photo spot this close to a place is already saved
SUGGEST_MIN_DAYS = 2
DUPLICATE_M = 50           # import: same name this close = duplicate
CELL = 1000                # photo grid cells per degree (0.001 deg = ~111 m of latitude)
CELL_M = 111_320 / CELL
CELLS_TTL = 120            # seconds the per-user photo grid is cached
MAX_IMPORT_BYTES = 5 * 1024 * 1024


class GroupOut(Schema):
    id: int
    name: str
    description: str
    is_public: bool
    mine: bool
    count: int
    visible: bool = False   # shown on my map (per person; hidden by default)
    archived: bool = False  # set by the owner


class GroupIn(Schema):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    is_public: bool = False


class GroupPatch(Schema):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    is_public: Optional[bool] = None
    archived: Optional[bool] = None


class VisibilityIn(Schema):
    visible: bool


class PlaceOut(Schema):
    id: uuid.UUID
    group_id: int
    name: str
    description: str
    latitude: float
    longitude: float
    altitude: Optional[float]
    category: str
    address: Optional[str]
    rating: Optional[int]
    notes: str
    status: Status
    visited_on: Optional[datetime.date]
    updated_on: datetime.datetime


class PlaceIn(Schema):
    group_id: int
    name: str = Field(..., min_length=1, max_length=200)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    altitude: Optional[float] = Field(None, ge=-ALTITUDE_LIMIT, le=ALTITUDE_LIMIT)
    category: str = "other"
    description: str = ""
    address: Optional[str] = None
    rating: Optional[int] = Field(None, ge=1, le=5)
    notes: str = ""
    status: Status = "saved"
    visited_on: Optional[datetime.date] = None


class PlacePatch(Schema):
    group_id: Optional[int] = None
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


class PlacePhotosOut(Schema):
    count: int
    visits: int
    first_visit: Optional[datetime.date]
    last_visit: Optional[datetime.date]
    photos: list[PhotoOut]


class SuggestionOut(Schema):
    latitude: float
    longitude: float
    photos: int
    days: int
    first_day: Optional[datetime.date]
    last_day: Optional[datetime.date]
    city: Optional[str]
    country: Optional[str]
    name: str
    address: str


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
    return LocationGroup.objects.filter(Q(owner=user) | Q(is_public=True))


def _own_group(user, group_id):
    return get_object_or_404(LocationGroup, id=group_id, owner=user)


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


def _photos_near(user, lat, lon, r=PHOTO_RADIUS_M):
    """(id, date_taken) of the user's photos within r metres: a bounding-box query, then exact distance."""
    dlat = r / 111_320
    dlon = r / (111_320 * max(math.cos(math.radians(lat)), 0.01))
    rows = library(user).filter(latitude__range=(lat - dlat, lat + dlat),
                                longitude__range=(lon - dlon, lon + dlon)).exclude(BROKEN_GPS) \
        .values_list("id", "latitude", "longitude", "date_taken")
    return [(pid, when) for pid, la, lo, when in rows if _dist_m(lat, lon, la, lo) <= r]


def _photo_cells(user):
    """The user's geotagged photos aggregated in SQL to (grid cell, local day) rows, as a grid index of
    (lat, lon, day, photos, city, country). Cached briefly: suggestions and stats both read it."""
    key = f"map:photo-cells:{user.pk}"
    try:
        cells = cache.get(key)
    except Exception:  # the cache is never required: if it's down, compute as before
        cells = None
    if cells is None:
        rows = (library(user).filter(latitude__isnull=False, longitude__isnull=False)
                .exclude(BROKEN_GPS)  # a 0 coordinate is broken GPS, not a visit to the equator/meridian
                .annotate(cy=Round(F("latitude") * CELL), cx=Round(F("longitude") * CELL),
                          day=TruncDate("date_taken"))
                .values("cy", "cx", "day", "location_city", "location_country")
                .annotate(n=Count("id"), lat=Avg("latitude"), lon=Avg("longitude"))
                .order_by())
        cells = defaultdict(list)
        for r in rows:
            cells[(int(r["cy"]), int(r["cx"]))].append(
                (r["lat"], r["lon"], r["day"], r["n"], r["location_city"], r["location_country"]))
        cells = dict(cells)
        try:
            cache.set(key, cells, CELLS_TTL)
        except Exception:
            pass
    return cells


def _clusters(cells):
    """Greedy clustering: the busiest unclaimed cell absorbs its unclaimed 3x3 neighbours."""
    totals = {c: sum(r[3] for r in rows) for c, rows in cells.items()}
    taken, out = set(), []
    for seed in sorted(totals, key=totals.get, reverse=True):
        if seed in taken:
            continue
        members = [(seed[0] + dy, seed[1] + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
        members = [c for c in members if c in cells and c not in taken]
        taken.update(members)
        rows = [r for c in members for r in cells[c]]
        n = sum(r[3] for r in rows)
        days = sorted({r[2] for r in rows if r[2]})
        places = Counter()
        for r in rows:
            if r[4]:
                places[(r[4], r[5] or "")] += r[3]
        city, country = places.most_common(1)[0][0] if places else (None, None)
        out.append({"latitude": sum(r[0] * r[3] for r in rows) / n, "longitude": sum(r[1] * r[3] for r in rows) / n,
                    "photos": n, "days": len(days), "first_day": days[0] if days else None,
                    "last_day": days[-1] if days else None, "city": city, "country": country or None})
    return out


def _visits(cells, lat, lon):
    """Distinct days with photos within PHOTO_RADIUS_M (from the cell aggregates)."""
    return {r[2] for r in _near(cells, lat, lon, PHOTO_RADIUS_M) if r[2]}


# ---------- groups ----------

@router.get("/categories", summary="Place categories")
def categories(request):
    return [{"key": k, "label": v} for k, v in Location.CATEGORY_CHOICES]


@router.get("/groups", response=list[GroupOut])
def list_groups(request, include_archived: bool = False):
    from .models import GroupPreference
    groups = _visible_groups(request.user).annotate(count=Count("locations")).order_by("name")
    if not include_archived:
        groups = groups.filter(archived=False)
    shown = set(GroupPreference.objects.filter(user=request.user, visible=True).values_list("group_id", flat=True))
    return [{**{f: getattr(g, f) for f in ("id", "name", "description", "is_public", "count", "archived")},
             "mine": g.owner_id == request.user.id, "visible": g.id in shown} for g in groups]


def _set_visible(user, group_id, visible):
    from .models import GroupPreference
    get_object_or_404(_visible_groups(user), id=group_id)
    GroupPreference.objects.update_or_create(user=user, group_id=group_id, defaults={"visible": visible})


@router.put("/groups/{int:group_id}/visibility", summary="Show or hide a group's places on your map")
def set_group_visibility(request, group_id: int, payload: VisibilityIn):
    _set_visible(request.user, group_id, payload.visible)
    return {"id": group_id, "visible": payload.visible}


@router.post("/groups/{int:group_id}/only", summary="Show only this group on your map")
def only_group(request, group_id: int):
    from .models import GroupPreference
    _set_visible(request.user, group_id, True)
    GroupPreference.objects.filter(user=request.user).exclude(group_id=group_id).update(visible=False)
    return {"id": group_id, "visible": True}


@router.post("/groups", response={201: GroupOut})
def create_group(request, payload: GroupIn):
    from .models import GroupPreference
    g = LocationGroup.objects.create(owner=request.user, **payload.dict())
    GroupPreference.objects.create(user=request.user, group=g, visible=True)  # a new group shows on its creator's map
    return 201, {**payload.dict(), "id": g.id, "mine": True, "count": 0, "visible": True}


@router.patch("/groups/{int:group_id}", response=GroupOut)
def update_group(request, group_id: int, payload: GroupPatch):
    g = _own_group(request.user, group_id)
    for key, value in payload.dict(exclude_unset=True).items():
        if value is not None:  # every field is required: null leaves it as it is
            setattr(g, key, value)
    g.save()
    from .models import GroupPreference
    shown = GroupPreference.objects.filter(user=request.user, group=g, visible=True).exists()
    return {**{f: getattr(g, f) for f in ("id", "name", "description", "is_public", "archived")},
            "mine": True, "count": g.locations.count(), "visible": shown}


@router.delete("/groups/{int:group_id}", response={204: None})
def delete_group(request, group_id: int):
    _own_group(request.user, group_id).delete()
    return 204, None


@router.get("/groups/{int:group_id}/export", summary="Download a group as GeoJSON")
def export_group(request, group_id: int):
    group = get_object_or_404(_visible_groups(request.user), id=group_id)
    features = []
    for p in group.locations.all():
        coords = [float(p.longitude), float(p.latitude)] + ([float(p.altitude)] if p.altitude is not None else [])
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": coords}, "properties": {
            "name": p.name, "category": p.category, "status": p.status,
            "visited_on": p.visited_on.isoformat() if p.visited_on else None, "rating": p.rating,
            "address": p.address, "description": p.description, "notes": p.notes}})
    body = json.dumps({"type": "FeatureCollection", "name": group.name, "features": features},
                      ensure_ascii=False, indent=1)
    response = HttpResponse(body, content_type="application/geo+json")
    response["Content-Disposition"] = f'attachment; filename="{slugify(group.name) or "places"}.geojson"'
    return response


# ---------- import ----------

@router.post("/import", response=ImportOut,
             summary="Import GeoJSON, Google Takeout 'Saved Places.json' or KML into one of your groups")
def import_places(request, file: File[UploadedFile], group_id: Form[int], dry_run: Form[bool] = False):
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
                  group.locations.values_list("name", "latitude", "longitude"))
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
            created = len(Location.objects.bulk_create([Location(group=group, **it) for it in new]))
    return {"format": fmt, "found": len(items), "new": len(new), "duplicates": duplicates,
            "invalid": sum(1 for it in items if it is None), "created": created,
            "sample": [it["name"] for it in new[:8]]}


# ---------- photo-derived ----------

@router.get("/suggestions", response=list[SuggestionOut],
            summary="Frequent photo spots (on 2+ days) that aren't near any place you can see")
def suggestions(request, min_photos: int = Query(5, ge=2, le=1000), limit: int = Query(20, ge=1, le=100)):
    require_also(request, "photos")  # where your photos were taken, and on which days
    clusters = [c for c in _clusters(_photo_cells(request.user))
                if c["photos"] >= min_photos and c["days"] >= SUGGEST_MIN_DAYS]
    places = _index((float(la), float(lo)) for la, lo in Location.objects.filter(
        group__in=_visible_groups(request.user)).values_list("latitude", "longitude"))
    out = []
    for c in sorted(clusters, key=lambda c: (c["days"], c["photos"]), reverse=True):
        if next(_near(places, c["latitude"], c["longitude"], SUGGEST_EXCLUDE_M), None):
            continue
        c["name"] = c["city"] or "Photo spot"
        c["address"] = ", ".join(filter(None, (c["city"], c["country"])))
        out.append(c)
        if len(out) >= limit:
            break
    return out


@router.get("/stats", response=StatsOut, summary="Your places by category and status, and the most visited")
def stats(request):
    require_also(request, "photos")  # most visited: the days you took photos at each place
    own = Location.objects.filter(group__owner=request.user)
    by_status = dict.fromkeys(STATUSES, 0)
    by_status.update({r["status"]: r["n"] for r in own.values("status").annotate(n=Count("id")).order_by()})
    by_category = [{"key": r["category"], "label": CATEGORIES.get(r["category"], r["category"]), "count": r["n"]}
                   for r in own.values("category").annotate(n=Count("id")).order_by("-n", "category")]
    cells = _photo_cells(request.user)
    visited = []
    if cells:
        for pid, name, category, la, lo in own.values_list("id", "name", "category", "latitude", "longitude"):
            days = _visits(cells, float(la), float(lo))
            if days:
                visited.append({"id": pid, "name": name, "category": category,
                                "visits": len(days), "last_visit": max(days)})
    visited.sort(key=lambda v: (v["visits"], v["last_visit"]), reverse=True)
    return {"total": sum(by_status.values()), "by_status": by_status, "by_category": by_category,
            "most_visited": visited[:5]}


@router.get("/photos-near", response=PlacePhotosOut, summary=f"Your photos within {PHOTO_RADIUS_M} m of a point")
def photos_near(request, latitude: float = Query(..., ge=-90, le=90), longitude: float = Query(..., ge=-180, le=180),
                limit: int = Query(24, ge=1, le=100)):
    require_also(request, "photos")  # returns photo links
    return _photos_payload(request.user, latitude, longitude, limit)


# ---------- places ----------

def _geo_unavailable():
    return HttpError(503, "Place search isn't available: the placewise service isn't running")


@router.get("/geocode", summary="Search places by name, code or postcode (placewise, offline)")
def geocode(request, q: str, near_lat: Optional[float] = Query(None, ge=-90, le=90),
            near_lon: Optional[float] = Query(None, ge=-180, le=180)):
    """Up to 6 places: towns, states, parks, lakes, airports (IATA codes), landmarks, postcodes; typos and
    old names work. near_lat/near_lon (the map's centre) rank nearby places first."""
    from geo import service

    query = q.strip()[:200]
    if not query:
        raise HttpError(400, "Type something to search for")
    near = (near_lat, near_lon) if near_lat is not None and near_lon is not None else None
    try:
        hits = service.find(query, limit=6, near=near)
    except service.Unavailable as exc:
        raise _geo_unavailable() from exc
    out = []
    for e in hits:
        context = ", ".join(x for x in (e.region, e.country) if x)
        bbox = [e.bbox.south, e.bbox.north, e.bbox.west, e.bbox.east] if e.bbox else None
        out.append({"id": e.place.id, "name": e.place.name, "kind": e.place.kind.value.replace("_", " "),
                    "lat": e.point.lat, "lng": e.point.lon, "address": context, "bbox": bbox})
    return out


def _place(p, relation=None, km=None):
    return {"id": p.id, "name": p.name, "kind": p.kind.value.replace("_", " "),
            "relation": relation, "km": round(km, 1) if km is not None else None}


@router.get("/here", summary="Everything placewise knows about a point: its names, areas, parks, water, airport, nearby")
def here(request, latitude: float = Query(..., ge=-90, le=90), longitude: float = Query(..., ge=-180, le=180)):
    from geo import naming, service

    try:
        r = service.lookup(latitude, longitude)
    except service.Unavailable as exc:
        raise _geo_unavailable() from exc
    levels = [("Neighbourhood", r.sublocality), ("City", r.city), ("County", r.admin2), ("State", r.admin1),
              ("Country", r.country), ("Postcode", r.postal)]
    return {
        "label": r.label,
        "place": naming.place_name(r),
        "where": [{"level": k, **_place(p, "within" if r.matches.get(f) is None or r.matches[f].relation.value == "within"
                                           else r.matches[f].relation.value,
                                        r.matches[f].distance_km if r.matches.get(f) else None)}
                  for (k, p), f in zip(levels, ("sublocality", "city", "admin2", "admin1", "country", "postal"))
                  if p is not None],
        "regions": [_place(p) for p in r.regions],
        "tz": r.tz,
        "parks": [{**_place(p), "tier": p.tier} for p in r.within],
        "water": _place(r.water.place, r.water.relation.value, r.water.distance_km) if r.water else None,
        "airport": _place(r.airport.place, r.airport.relation.value, r.airport.distance_km) if r.airport else None,
        "nearby": [_place(n.place, n.relation.value, n.distance_km) for n in r.near][:8],
    }


@router.get("/outline", summary="A place's outline as GeoJSON (placewise), for drawing it on the map")
def outline(request, id: str = Query(..., max_length=200)):
    from django.http import JsonResponse

    from geo import service

    try:
        found = service.outline(id)
    except service.Unavailable as exc:
        raise _geo_unavailable() from exc
    if found is None:
        raise HttpError(404, "No such place")
    response = JsonResponse(found)
    response["Cache-Control"] = "private, max-age=86400"
    return response


@router.get("/sources", summary="Where place names, outlines and search data come from, with their licences")
def sources(request):
    from geo import service

    try:
        found = service.attribution()
    except service.Unavailable as exc:
        raise _geo_unavailable() from exc
    return found


class PinOut(Schema):
    """Just what the map draws; the rest comes from GET /places/{id} when a place is opened."""
    id: uuid.UUID
    group_id: int
    name: str
    latitude: float
    longitude: float
    category: str
    status: Status
    rating: Optional[int]
    address: Optional[str]  # list rows show it
    visited_on: Optional[datetime.date]


@router.get("/pins", response=list[PinOut], summary="Map pins: like the list (same filters) with only the fields a map needs")
def list_pins(request, group: Optional[int] = None, category: Optional[str] = None, q: str = "",
              status: Optional[Status] = None, min_rating: Optional[int] = Query(None, ge=1, le=5),
              south: Optional[float] = None, west: Optional[float] = None,
              north: Optional[float] = None, east: Optional[float] = None, visible: bool = False):
    # About a tenth of the full list's size with thousands of places, and no model objects built.
    qs = _places(request, group, category, q, status, min_rating, south, west, north, east, visible)
    return list(qs.order_by("name").values(*PinOut.model_fields))


@router.get("", response=list[PlaceOut], summary="Places (optionally one group, a category, a search or a map box)")
def list_places(request, group: Optional[int] = None, category: Optional[str] = None, q: str = "",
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
    qs = Location.objects.filter(group__in=groups)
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
        data["visited_on"] = timezone.localdate()
    return 201, Location.objects.create(**data)


@router.get("/{uuid:place_id}", response=PlaceOut)
def get_place(request, place_id: uuid.UUID):
    return get_object_or_404(Location, id=place_id, group__in=_visible_groups(request.user))


def _photos_payload(user, lat, lon, limit):
    near = _photos_near(user, lat, lon)
    days = sorted({timezone.localtime(when).date() for _, when in near if when})
    oldest = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    newest = sorted(near, key=lambda p: p[1] or oldest, reverse=True)[:limit]
    photos = library(user).filter(id__in=[pid for pid, _ in newest]).select_related("album").order_by("-date_taken")
    return {"count": len(near), "visits": len(days), "first_visit": days[0] if days else None,
            "last_visit": days[-1] if days else None, "photos": list(photos)}


@router.get("/{uuid:place_id}/photos", response=PlacePhotosOut,
            summary=f"Your photos within {PHOTO_RADIUS_M} m of a place, newest first, and visits (distinct days)")
def place_photos(request, place_id: uuid.UUID, limit: int = Query(24, ge=1, le=100)):
    require_also(request, "photos")  # returns photo links
    place = get_object_or_404(Location, id=place_id, group__in=_visible_groups(request.user))
    return _photos_payload(request.user, float(place.latitude), float(place.longitude), limit)


@router.patch("/{uuid:place_id}", response=PlaceOut)
def update_place(request, place_id: uuid.UUID, payload: PlacePatch):
    place = get_object_or_404(Location, id=place_id, group__owner=request.user)
    nullable = {"altitude", "address", "rating", "visited_on", "status"}  # status: dropped below
    data = _clean({k: v for k, v in payload.dict(exclude_unset=True).items() if v is not None or k in nullable})
    if "group_id" in data:
        data["group"] = _own_group(request.user, data.pop("group_id"))
    if data.get("status") is None:
        data.pop("status", None)  # status can't be cleared, only changed
    elif data["status"] == "visited" and "visited_on" not in data and not place.visited_on:
        data["visited_on"] = timezone.localdate()
    for key, value in data.items():
        setattr(place, key, value)
    place.save()
    return place


@router.delete("/{uuid:place_id}", response={204: None})
def delete_place(request, place_id: uuid.UUID):
    get_object_or_404(Location, id=place_id, group__owner=request.user).delete()
    return 204, None
