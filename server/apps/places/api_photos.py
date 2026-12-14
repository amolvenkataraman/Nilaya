"""/api/v3/places/: the photo-derived features of Places (photos near a place or a point, visits, suggested places),
read from the photos the user can see through Photos' service (services.get("photos").library, which also leaves
hidden photos out). An API key needs photos access for them as well as places access (apikeys.auth.require_also).

The places.photos integration (apps/places/app.toml) mounts this router next to places/api_v2.py's only while both
apps are on: an integration module, the one places module that may import Photos (its photo schema and broken-GPS
filter), so Places alone never does. Operation ids stay map_api_v2_* (nilaya/api.py SPLIT_FROM).
"""

import datetime
import math
import uuid
from collections import Counter, defaultdict
from typing import Optional

from django.core.cache import cache
from django.db.models import Avg, Count, F
from django.db.models.functions import Round, TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Query, Router, Schema

from apps.photos.api_common import PhotoOut
from apps.photos.models import BROKEN_GPS
from nilaya.apikeys.auth import require_also
from nilaya.sdk import services

from .api_v2 import CELL, _dist_m, _index, _near
from .models import Place
from .service import visible_groups

router = Router(tags=["places"])

PHOTO_RADIUS_M = 150       # "photos here" and visits
SUGGEST_EXCLUDE_M = 200    # a frequent photo spot this close to a place is already saved
SUGGEST_MIN_DAYS = 2
CELLS_TTL = 120            # seconds the per-user photo grid is cached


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


def _library(user):
    return services.get("photos").library(user)  # mounted only while Photos is on


def _photos_near(user, lat, lon, r=PHOTO_RADIUS_M):
    """(id, date_taken) of the user's photos within r metres: a bounding-box query, then exact distance."""
    dlat = r / 111_320
    dlon = r / (111_320 * max(math.cos(math.radians(lat)), 0.01))
    rows = _library(user).filter(latitude__range=(lat - dlat, lat + dlat),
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
        rows = (_library(user).filter(latitude__isnull=False, longitude__isnull=False)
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


@router.get("/suggestions", response=list[SuggestionOut],
            summary="Frequent photo spots (on 2+ days) that aren't near any place you can see")
def suggestions(request, min_photos: int = Query(5, ge=2, le=1000), limit: int = Query(20, ge=1, le=100)):
    require_also(request, "photos")  # where your photos were taken, and on which days
    clusters = [c for c in _clusters(_photo_cells(request.user))
                if c["photos"] >= min_photos and c["days"] >= SUGGEST_MIN_DAYS]
    places = _index((float(la), float(lo)) for la, lo in Place.objects.filter(
        group__in=visible_groups(request.user)).values_list("latitude", "longitude"))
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


@router.get("/photos-near", response=PlacePhotosOut, summary=f"Your photos within {PHOTO_RADIUS_M} m of a point")
def photos_near(request, latitude: float = Query(..., ge=-90, le=90), longitude: float = Query(..., ge=-180, le=180),
                limit: int = Query(24, ge=1, le=100)):
    require_also(request, "photos")  # returns photo links
    return _photos_payload(request.user, latitude, longitude, limit)


def _photos_payload(user, lat, lon, limit):
    near = _photos_near(user, lat, lon)
    days = sorted({timezone.localtime(when).date() for _, when in near if when})
    oldest = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    newest = sorted(near, key=lambda p: p[1] or oldest, reverse=True)[:limit]
    photos = _library(user).filter(id__in=[pid for pid, _ in newest]).select_related("library").order_by("-date_taken")
    return {"count": len(near), "visits": len(days), "first_visit": days[0] if days else None,
            "last_visit": days[-1] if days else None, "photos": list(photos)}


@router.get("/{uuid:place_id}/photos", response=PlacePhotosOut,
            summary=f"Your photos within {PHOTO_RADIUS_M} m of a place, newest first, and visits (distinct days)")
def place_photos(request, place_id: uuid.UUID, limit: int = Query(24, ge=1, le=100)):
    require_also(request, "photos")  # returns photo links
    place = get_object_or_404(Place, id=place_id, group__in=visible_groups(request.user))
    return _photos_payload(request.user, float(place.latitude), float(place.longitude), limit)


def most_visited(user, places, limit=5):
    """Places (a Place queryset) with the most distinct days of the user's photos within PHOTO_RADIUS_M."""
    cells = _photo_cells(user)
    visited = []
    if cells:
        for pid, name, category, la, lo in places.values_list("id", "name", "category", "latitude", "longitude"):
            days = _visits(cells, float(la), float(lo))
            if days:
                visited.append({"id": pid, "name": name, "category": category,
                                "visits": len(days), "last_visit": max(days)})
    visited.sort(key=lambda v: (v["visits"], v["last_visit"]), reverse=True)
    return visited[:limit]
