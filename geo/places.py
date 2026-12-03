"""Place words in search, through placewise: shared by every app that searches things with a location (photos
today, location history next). `resolve(phrase)` turns words into a place term; `place_q(term, ...)` is the
filter for any table with latitude/longitude (and, if it has them, stored place names); a lake or sea first
needs `ids_on_or_near_water(rows, term)` to find the rows taken on or near it.

A phrase becomes a search term only when placewise is confident: a strong score, or a fair one where every
word of the phrase is in the place's name or codes, so "dog" never turns into Dongola. A three-letter
phrase that is an airport's IATA code is that airport ("yyz" is Pearson, not the city it serves).

When several places share a name (Union Square, Chinatown), the caller's `prefer` picks the one it has data at.

What a place matches: a country or state, the stored country or state; a big park, the stored place name
(geo.naming stores national parks); a lake, sea or river, the rows taken on it or within 200-500 m of it by
its size (ids_on_or_near_water; the town behind the shore doesn't count); anything else (a town or neighbourhood the vocabulary didn't know, an
airport, a landmark, a postcode, a small park) the photos within its box or a short way around its point."""

import hashlib
import math
import re

import numpy as np
from django.core.cache import cache

from . import service

STRONG, FAIR = 0.8, 0.6
PAD_KM = {"airport": 2.0}  # "near" a place: its own radius plus this (an airport's grounds are big)
PAD_KM_DEFAULT = 0.5  # landmarks, buildings, small parks: close by, not the whole district
AREA_MIN_KM = 3.0  # places at least this big (by radius) are searched by their box instead
TOWN_MIN_KM = 5.0  # localities smaller than this are neighbourhoods: searched within NEIGHBOURHOOD_KM of the centre
NEIGHBOURHOOD_KM = 1.0
# "Near" a lake or sea in search: from 200 m for a small lake up to 500 m for a big one (by its radius), so the shore
# counts but the town behind it doesn't (placewise's own "near" reaches 5 km for the Great Lakes: most of Toronto).
WATER_NEAR_MIN_KM, WATER_NEAR_MAX_KM = 0.2, 0.5
WATER_NEAR_SCALE_KM = 20.0  # a lake this big (radius) or bigger gets the full 500 m
WATER_SPOT_DECIMALS = 4  # rows are looked up once per ~10 m spot
WATER_SPOT_CACHE_S = 30 * 24 * 3600  # a spot's water: points don't move, so only new placewise data changes it
WATER_LOOKUP_CHUNK = 2000  # spots per placewise batch; each is cached as soon as it's back
# Slack when the outline decides which spots placewise needs to see: the edge is sampled every WATER_EDGE_STEP_KM
# and distances are flat-earth, while placewise measures its own way.
WATER_PAD_KM = 0.1
WATER_EDGE_STEP_KM = 0.05
CACHE_S = 24 * 3600


def _words(text):
    """Lowercase words, plural -s dropped ("Toronto Islands" has "island")."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in re.findall(r"[\w]+", text.casefold())}


# One of these alone is a kind of place, not a place ("lake" is not Lake Mead); they still count inside a
# longer phrase ("lake ontario", "bay area").
GENERIC = frozenset("""lake lakes park parks beach beaches river rivers bay bays sea seas ocean oceans gulf coast shore
water waterfront island islands airport station city town village national forest valley canyon hill hills creek
harbour harbor pier bridge tower museum university downtown centre center area region state province country
north south east west""".split())
COMPASS = frozenset({"north", "south", "east", "west"})
CODE_MIN_SCORE = 0.8  # a three-letter word is an airport's code only when placewise is sure ("yyz", not "bay")


def _confident(entity, phrase):
    words = _words(phrase)
    if len(words) == 1 and words <= GENERIC:
        return False
    if _words(entity.place.name) == words:  # exactly its name: a postcode ("M5V"), a short name
        return True
    if entity.place.kind.value == "water" and len(words) > 1 and words <= _words(entity.place.name):
        return True  # "pacific ocean" in "North Pacific Ocean": water names score low but read plainly
    if entity.score >= STRONG:
        return True
    if entity.score < FAIR:
        return False
    known = _words(entity.place.name) | {str(v).casefold() for v in entity.place.codes.values()}
    return words <= known


def _box(entity):
    """[south, west, north, east] to search: a town's or area's own box; a neighbourhood's centre; around a
    point place (airport, landmark) by its size plus a pad."""
    r, kind = entity.radius_km or 0, entity.place.kind.value
    if kind == "locality" and r < TOWN_MIN_KM:
        km = NEIGHBOURHOOD_KM
    elif entity.bbox is not None and r >= AREA_MIN_KM:
        b = entity.bbox
        return [b.south, b.west, b.north, b.east]
    else:
        km = r + PAD_KM.get(kind, PAD_KM_DEFAULT)
    lat, lon = entity.point.lat, entity.point.lon
    dlat = km / 111.32
    dlon = km / (111.32 * max(math.cos(math.radians(lat)), 0.01))
    return [lat - dlat, lon - dlon, lat + dlat, lon + dlon]


def _pick(hits, phrase, prefer=None):
    if len(phrase) == 3 and phrase.isalpha() and phrase.casefold() not in GENERIC:
        code = phrase.upper()
        airport = next((e for e in hits if e.place.codes.get("iata") == code and e.score >= CODE_MIN_SCORE), None)
        if airport is not None:
            return airport
    best = hits[0] if hits else None
    if best is None or not _confident(best, phrase):
        return None
    if prefer is not None:
        # Same name, several places (Union Square in New York and San Francisco): the one the caller has data at.
        same = [e for e in hits if _words(e.place.name) == _words(best.place.name) and _confident(e, phrase)]
        if len(same) > 1:
            return next((e for e in same if prefer(_box(e))), best)
    return best


def _find(phrase):
    """placewise's hits for a phrase, cached a day (the choice among them depends on the caller's data)."""
    from placewise.model.places import Entity

    key = "geo:find:" + hashlib.sha1(re.sub(r"\s+", " ", phrase.casefold()).encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return [Entity.from_dict(d) for d in cached]
    hits = service.find(phrase, limit=5)
    cache.set(key, [e.to_dict() for e in hits], CACHE_S)
    return hits


def resolve(phrase, prefer=None):
    """(term, label) for a search, or None (also when placewise isn't running). prefer(box) -> bool: whether the
    caller has anything in [south, west, north, east], to choose among same-named places."""
    try:
        hits = _find(phrase)
    except service.Unavailable:
        return None
    entity = _pick(hits, phrase, prefer)
    return (_payload(entity, hits) if entity is not None else None) or None


def _payload(entity, hits=()):
    kind, name = entity.place.kind.value, entity.place.name
    if kind == "country":
        return {"countries": {name}}, name
    if kind == "admin1":
        return {"id": entity.place.id, "admin1": name}, name
    if kind == "water":
        # Every water hit with the same words in its name counts: both outlines of Lake Tahoe, both halves of the
        # Pacific ("pacific ocean").
        core = _words(name) - COMPASS
        waters = [e for e in [entity, *hits] if e.place.kind.value == "water" and e.bbox is not None
                  and core <= _words(e.place.name)]
        if not waters:
            return ()
        south, north = min(e.bbox.south for e in waters), max(e.bbox.north for e in waters)
        west, east = min(e.bbox.west for e in waters), max(e.bbox.east for e in waters)
        size = max((e.radius_km or 0) for e in waters)
        near_km = min(WATER_NEAR_MAX_KM, WATER_NEAR_MIN_KM + (WATER_NEAR_MAX_KM - WATER_NEAR_MIN_KM) * size / WATER_NEAR_SCALE_KM)
        dlat = near_km / 111.32
        dlon = near_km / (111.32 * max(math.cos(math.radians((south + north) / 2)), 0.01))
        box = [south - dlat, west - dlon, north + dlat, east + dlon]
        ids = sorted({e.place.id for e in waters})
        names = sorted({e.place.name for e in waters if e.place.name})
        return {"id": entity.place.id, "water": {"box": box, "ids": ids, "names": names,
                                                 "near_km": round(near_km, 3)}}, name
    if kind == "park" and (entity.radius_km or 0) >= AREA_MIN_KM:
        return {"id": entity.place.id, "named": name}, name  # big parks are stored as the photos' place
    near = {"kind": kind.replace("_", " "), "box": _box(entity)}
    label = name if (entity.radius_km or 0) >= AREA_MIN_KM else f"Near {name}"
    return {"id": entity.place.id, "near": near}, label


def ids_on_or_near_water(rows, data, *, lat="latitude", lon="longitude", place="location_city"):
    """Ids of the rows (any queryset with latitude/longitude fields) taken on or near the water body in `data`
    (a water term): placewise puts their ~10 m spot on that water or within the term's near_km of it (200-500 m
    by its size). Only the spots its outline says could be (_could_be_near), and the rows already named after it
    (`place`, None if the table has no names: geo.naming names a photo on the water after it), go to placewise,
    and each spot's answer is cached for every later search (water_near). [] when placewise isn't running."""
    from django.db.models import Q

    water = data["water"]
    south, west, north, east = water["box"]
    in_box = Q(**{f"{lat}__range": (south, north)}) & (
        Q(**{f"{lon}__range": (west, east)}) if west <= east  # a box over the antimeridian (the Pacific) wraps
        else Q(**{f"{lon}__gte": west}) | Q(**{f"{lon}__lte": east}))
    names = set(water.get("names") or ())
    spots, named = {}, set()
    for pid, la, lo, *where in rows.filter(in_box).values_list("id", lat, lon, *([place] if place else [])).iterator():
        if la is None or lo is None:
            continue
        spot = (round(la, WATER_SPOT_DECIMALS), round(lo, WATER_SPOT_DECIMALS))
        spots.setdefault(spot, []).append(pid)
        if where and where[0] in names:
            named.add(spot)
    if not spots:
        return []
    wanted, near_km = set(water.get("ids") or [data["id"]]), water.get("near_km", WATER_NEAR_MAX_KM)
    try:
        maybe = _could_be_near(list(spots), sorted(wanted), near_km) | named
        found = water_near(maybe)
    except service.Unavailable:
        return []
    return [pid for spot in maybe if any(found[spot].get(w, math.inf) <= near_km for w in wanted)
            for pid in spots[spot]]


def _water_facts(result):
    """{water id: km} from a placewise Result: the water it's on or over (0), and each lake, sea or river it's near,
    out to WATER_NEAR_MAX_KM (the farthest any search reaches)."""
    facts = {}
    w = result.water
    if w is not None:
        km = 0.0 if w.relation.value in ("on", "over") else (w.distance_km or 0.0)
        if km <= WATER_NEAR_MAX_KM:
            facts[w.place.id] = km
    for n in result.near:
        if n.place.kind.value == "water" and n.distance_km is not None and n.distance_km <= WATER_NEAR_MAX_KM:
            facts[n.place.id] = min(facts.get(n.place.id, math.inf), n.distance_km)
    return facts


def water_near(spots):
    """{spot: {water id: km}} for (lat, lon) spots (rounded to WATER_SPOT_DECIMALS): what placewise puts each on or
    near (_water_facts). Cached per spot whatever was searched, so a spot is looked up once; the rest go to
    placewise in chunks, each cached as it comes back. Raises service.Unavailable."""
    spots = list(spots)
    keys = {spot: "geo:water:%.*f,%.*f" % (WATER_SPOT_DECIMALS, spot[0], WATER_SPOT_DECIMALS, spot[1]) for spot in spots}
    out = {}
    for start in range(0, len(spots), WATER_LOOKUP_CHUNK * 5):
        part = spots[start:start + WATER_LOOKUP_CHUNK * 5]
        try:
            got = cache.get_many([keys[spot] for spot in part])
        except Exception:  # the cache is down: look everything up
            got = {}
        out.update((spot, got[keys[spot]]) for spot in part if keys[spot] in got)
    missing = [spot for spot in spots if spot not in out]
    for start in range(0, len(missing), WATER_LOOKUP_CHUNK):
        part = missing[start:start + WATER_LOOKUP_CHUNK]
        results = service.lookup_many([a for a, _ in part], [b for _, b in part])
        fresh = {spot: _water_facts(r) for spot, r in zip(part, results, strict=True)}
        out.update(fresh)
        try:
            cache.set_many({keys[spot]: facts for spot, facts in fresh.items()}, WATER_SPOT_CACHE_S)
        except Exception:
            pass
    return out


# ---------------------------------------------------------------- which spots could be on or near a water body
# Most of a library inside a lake's or sea's box is nowhere near it (Lake Ontario's box holds all of Toronto), and
# placewise looks up a few hundred points a second. The outline answers "nowhere near" for those in numpy.

_KM_PER_DEG = 111.195  # mean Earth radius


def _xy(lat, lon, lat0):
    """Flat km around latitude lat0 (equirectangular: right for distances near lat0, so callers keep to a band)."""
    lat, lon = np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64)
    return lon * _KM_PER_DEG * math.cos(math.radians(lat0)), lat * _KM_PER_DEG


def _could_be_near(spots, ids, near_km):
    """The spots that may be on or within near_km of any of these water bodies by their outlines: within that
    (plus WATER_PAD_KM) of an edge, or inside. placewise's answer for these decides; the others can't match.
    Every spot when an outline isn't known."""
    rings = []
    for place_id in ids:
        found = service.rings(place_id)
        if not found:
            return set(spots)
        rings += [np.asarray(r, dtype=np.float64) for r in found if len(r) >= 3]
    if not rings:
        return set(spots)
    lat, lon = np.array([p[0] for p in spots]), np.array([p[1] for p in spots])
    reach = near_km + WATER_PAD_KM
    segs = np.concatenate([np.column_stack([r, np.roll(r, -1, axis=0)]) for r in rings])  # [lat1, lon1, lat2, lon2]
    low, high = np.minimum(segs[:, 0], segs[:, 2]), np.maximum(segs[:, 0], segs[:, 2])
    keep = np.zeros(len(spots), dtype=bool)
    margin = 2 * reach / _KM_PER_DEG
    band = np.floor(lat)
    for b in np.unique(band).tolist():  # one flat map per degree of latitude: distances stay within a few %
        pts = np.flatnonzero(band == b)
        mine = segs[(high >= b - margin) & (low <= b + 1 + margin)]
        if len(mine):
            keep[pts] = _near_edge(mine, lat[pts], lon[pts], reach, b + 0.5)
    far = np.flatnonzero(~keep)
    if len(far):  # far from every edge: inside or out, which a much simpler outline answers just as well
        la, lo = lat[far], lon[far]
        keep[far] = _inside(_simplify(_crossable(rings, la, lo), reach / 2), la, lo)
    return {spot for spot, k in zip(spots, keep.tolist(), strict=True) if k}


def _near_edge(segs, lat, lon, reach_km, lat0):
    """Which points may be within reach_km of the edges (never misses one; may keep a few up to ~2x as far), in
    flat km around lat0. The edges are sampled every WATER_EDGE_STEP_KM into a grid of reach_km/4 cells, and every
    cell close enough to a sampled one is marked; first, a coarse pass keeps only the edges that come near any
    point at all (the Pacific's coast is long)."""
    px, py = _xy(lat, lon, lat0)
    coarse = max(reach_km, 1.0)
    near_points = _dilate(_cells(px, py, coarse), 2)  # a sample every coarse/2 is at most ~1.25 coarse from a point
    x, y, edge = _sample(segs, coarse / 2, lat0)
    segs = segs[np.unique(edge[np.isin(_cells(x, y, coarse), near_points)])]
    if not len(segs):
        return np.zeros(len(lat), dtype=bool)
    fine = reach_km / 4
    x, y, _ = _sample(segs, WATER_EDGE_STEP_KM, lat0)
    k = int(math.ceil(reach_km / fine)) + 1
    gaps = [(i, j) for i in range(-k, k + 1) for j in range(-k, k + 1)  # cells whose nearest corners are in reach
            if math.hypot(max(abs(i) - 1, 0), max(abs(j) - 1, 0)) * fine <= reach_km]
    return np.isin(_cells(px, py, fine), _dilate(_cells(x, y, fine), gaps=gaps))


_SPAN = 1 << 32  # grid cell keys: column * _SPAN + row


def _cells(x, y, size):
    return np.floor(x / size).astype(np.int64) * _SPAN + np.floor(y / size).astype(np.int64)


def _dilate(cells, k=0, gaps=None):
    """The distinct cells, and those within k cells of them (or at the given (column, row) gaps)."""
    cells = np.unique(cells)
    gaps = gaps or [(i, j) for i in range(-k, k + 1) for j in range(-k, k + 1)]
    return np.unique(np.concatenate([cells + i * _SPAN + j for i, j in gaps]))


def _sample(segs, step_km, lat0):
    """Points along each [lat1, lon1, lat2, lon2] edge at most step_km apart, as flat km around lat0 (x, y), with
    the index of the edge each comes from."""
    (ax, ay), (bx, by) = _xy(segs[:, 0], segs[:, 1], lat0), _xy(segs[:, 2], segs[:, 3], lat0)
    steps = np.maximum(1, np.ceil(np.hypot(bx - ax, by - ay) / step_km)).astype(np.int64)
    edge = np.repeat(np.arange(len(segs)), steps)
    t = (np.arange(len(edge)) - np.repeat(np.cumsum(steps) - steps, steps)) / steps[edge]
    return ax[edge] + (bx - ax)[edge] * t, ay[edge] + (by - ay)[edge] * t, edge


def _crossable(rings, lat, lon):
    """The rings an eastward ray from any of these points can cross (most of a big lake's islands aren't)."""
    return [r for r in rings if r[:, 0].max() >= lat.min() and r[:, 0].min() <= lat.max() and r[:, 1].max() >= lon.min()]


def _simplify(rings, tolerance_km, min_points=64):
    """The rings with points dropped while they stay within tolerance_km (small ones as they are); a ring too thin
    to keep goes."""
    from placewise.geo.lines import simplify

    out = [ring[simplify(ring, tolerance_km * 1000)] if len(ring) > min_points else ring for ring in rings]
    return [ring for ring in out if len(ring) >= 3]


def _inside(rings, lat, lon):
    """Which points are inside the rings (even-odd over every ring, so islands are holes and several outlines
    add up), in chunks of points against the edges their latitudes can cross."""
    out = np.zeros(len(lat), dtype=bool)
    if not rings or not len(lat):
        return out
    e = np.concatenate([np.column_stack([r, np.roll(r, -1, axis=0)]) for r in rings])
    y1, x1, y2, x2 = e.T
    e = e[(y1 != y2) & (np.maximum(y1, y2) >= lat.min()) & (np.minimum(y1, y2) <= lat.max())
          & (np.maximum(x1, x2) >= lon.min())]
    if not len(e):
        return out
    y1, x1, y2, x2 = (c[None, :] for c in e.T)
    chunk = max(1, 2_000_000 // len(e))
    for start in range(0, len(lat), chunk):
        la, lo = lat[start:start + chunk, None], lon[start:start + chunk, None]
        crosses = (y1 > la) != (y2 > la)
        with np.errstate(invalid="ignore", divide="ignore"):
            x = x1 + (la - y1) * (x2 - x1) / (y2 - y1)
        out[start:start + chunk] = np.count_nonzero(crosses & (lo < x), axis=1) % 2 == 1
    return out


def place_q(data, *, lat="latitude", lon="longitude", place="location_city", admin1="location_admin1",
            country="location_country"):
    """The filter for one placewise term (resolve()'s payload) on a table with these fields: a state matches the
    stored state, a town or big park the stored place name (alone or as "Park, City"), an airport or landmark
    its box, a lake or sea the ids found by ids_on_or_near_water (in data["ids"]). Pass None for a field the
    table doesn't have; its kind of term then matches nothing."""
    from django.db.models import Q

    none = Q(pk__in=[])
    if "admin1" in data:
        return Q(**{admin1: data["admin1"]}) if admin1 else none
    if "named" in data:
        if not place:
            return none
        n = data["named"]
        return Q(**{place: n}) | Q(**{f"{place}__startswith": n + ", "}) | Q(**{f"{place}__endswith": ", " + n})
    if "water" in data:
        return Q(pk__in=data.get("ids", ()))
    if "near" in data:
        b = data["near"]["box"]
        return Q(**{f"{lat}__range": (b[0], b[2]), f"{lon}__range": (b[1], b[3])})
    if "countries" in data:
        return Q(**{f"{country}__in": sorted(data["countries"])}) if country else none
    return none


def term_box(data):
    """The box a term searches ([south, west, north, east]), or None for terms matched by stored names."""
    if "near" in data:
        return data["near"]["box"]
    if "water" in data:
        return data["water"]["box"]
    return None
