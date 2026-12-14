"""/api/v3/places/ place search and place facts from placewise (geo.service): search by name, a point's places,
a place's outline, the data sources. Mounted while any app that uses placewise is on ([shared.placewise] in
nilaya/platform.toml: Places or Photos), so place search works with either alone. Operation ids stay
map_api_v2_* (nilaya/api_v2.py SPLIT_FROM).
"""

from typing import Optional

from django.http import JsonResponse
from ninja import Query, Router
from ninja.errors import HttpError

from . import naming, service

router = Router(tags=["places"])


def _geo_unavailable():
    return HttpError(503, "Place search isn't available: the placewise service isn't running")


@router.get("/geocode", summary="Search places by name, code or postcode (placewise, offline)")
def geocode(request, q: str, near_lat: Optional[float] = Query(None, ge=-90, le=90),
            near_lon: Optional[float] = Query(None, ge=-180, le=180)):
    """Up to 6 places: towns, states, parks, lakes, airports (IATA codes), landmarks, postcodes; typos and
    old names work. near_lat/near_lon (the map's centre) rank nearby places first."""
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
    try:
        found = service.attribution()
    except service.Unavailable as exc:
        raise _geo_unavailable() from exc
    return found
