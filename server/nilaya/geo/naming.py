"""What a place is called, from a placewise Result: the water a point is on, else the national park (with the city
it's inside, if any), else the city. The place search API shows it (geo/api.py `here`); Photos stores it as a photo's
city (apps/photos/place_names.py), which explains the choices:
- In towns and cities, the city ("Las Vegas" on the Strip, not the census place Paradise; the nearest town out on a
  lake). In a national park or recreation area, the park ("Yosemite National Park"), with the city when the park is
  inside one ("Golden Gate National Recreation Area, San Francisco"). Census-designated places inside parks (Yosemite
  Valley) don't count as cities. Outside every town, the park the point is in ("Sierra National Forest") or the
  nearest town.
- On the water (a boat, a ferry, a pier at a lake's edge), the lake, bay or sea ("Lake Ontario"). A point on the
  shore keeps its town; searching the lake still finds it (geo.places.ids_on_or_near_water)."""

NATIONAL = 1  # placewise park tier: national parks, preserves, seashores, NRAs, national urban parks
AT_EDGE_KM = 0.01  # this close (10 m) to a water body's edge (a pier, a boat at the dock) counts as on it


def water_name(result):
    """The water the point is on (placewise `on`/`over`), or a lake, bay or sea at whose very edge it is (rivers
    are centre lines, too rough to say)."""
    w = result.water
    if w is not None and w.place.name and w.relation.value in ("on", "over"):
        return w.place.name
    return next((n.place.name for n in result.near
                 if n.place.kind.value == "water" and n.place.codes.get("type") not in ("river", "canal")
                 and getattr(n, "distance_km", None) is not None and n.distance_km <= AT_EDGE_KM and n.place.name), None)


def place_name(result):
    """The place's name: the water it's on, else the national park (with the city it's inside, if any), else
    the city. Outside every town (deep in a national forest) the park the point is in, else the nearest town."""
    water = water_name(result)
    if water:
        return water
    park = next((p.name for p in result.within if p.tier == NATIONAL and p.name), None)
    city = result.city.name if result.city is not None else None
    if park is None:
        if city:
            return city
        return next((p.name for p in result.within if p.name), None) or next(
            (n.place.name for n in result.near if n.place.kind.value == "locality" and n.place.name), None)
    real_city = city and result.city_within and result.city.codes.get("class") != "cdp"
    return f"{park}, {city}" if real_city else park
