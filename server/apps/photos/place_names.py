"""A photo's place, named by placewise and stored on the photo for browsing, stats and search: location_city (what
the place is called: nilaya/geo/naming.py), location_admin1 (the state or province, so search understands
"Ontario") and location_country (for stats). Filled on ingest and location edits (models.Photo.refresh_city_data);
Settings › Maintenance renames them all (apps/photos/maintenance.py)."""

from collections import Counter

from nilaya.geo import naming, service

from .models import Photo

CITY_MAX, ADMIN1_MAX, COUNTRY_MAX = 128, 128, 32  # the photo columns' lengths
FIELDS = ("location_city", "location_admin1", "location_country")
CHANGES_KEPT = 25  # kinds of change a rename run keeps for the Maintenance page


def _name(field, limit):
    return field.name[:limit] if field is not None and field.name else None


def from_result(result):
    """{location_city, location_admin1, location_country} from a placewise Result."""
    name = naming.place_name(result)
    return {
        "location_city": name[:CITY_MAX] if name else None,
        "location_admin1": _name(result.admin1, ADMIN1_MAX),
        "location_country": _name(result.country, COUNTRY_MAX),
    }


def name_point(lat, lon):
    """The place fields for one point; service.Unavailable when placewise isn't running."""
    return from_result(service.lookup(lat, lon))


def name_photos(photos, *, dry_run=False, progress=None, chunk=2000):
    """Name every photo in `photos` (a queryset of geotagged photos) from placewise, in chunks.

    Points are looked up once per ~1 m (5 decimals), so bursts at one spot cost one lookup. Only photos
    whose names change are written. dry_run: count and sample the changes without writing.
    progress(done, total) is called after each chunk. Returns {total, changed, unchanged, changes, more_kinds}:
    changes is [(old "city, country", new "city, state, country", photos)], the CHANGES_KEPT most common, and
    more_kinds how many other kinds of change there were (kept off the run record: it stays small however big
    the library is).
    Raises service.Unavailable if placewise stops answering."""
    ids = list(photos.order_by("id").values_list("id", flat=True))
    total, changed, done = len(ids), 0, 0
    changes = Counter()
    for start in range(0, total, chunk):
        batch = list(Photo.objects.filter(id__in=ids[start:start + chunk])
                     .only("id", "latitude", "longitude", *FIELDS))
        points = sorted({(round(p.latitude, 5), round(p.longitude, 5)) for p in batch})
        results = service.lookup_many([a for a, _ in points], [b for _, b in points])
        named = {pt: from_result(r) for pt, r in zip(points, results, strict=True)}
        dirty = []
        for p in batch:
            new = named[(round(p.latitude, 5), round(p.longitude, 5))]
            if any(getattr(p, f) != new[f] for f in FIELDS):
                old_text = ", ".join(x for x in (p.location_city, p.location_country) if x) or "(none)"
                new_text = ", ".join(x for x in new.values() if x) or "(none)"
                changes[(old_text, new_text)] += 1
                for f, v in new.items():
                    setattr(p, f, v)
                dirty.append(p)
        if dirty and not dry_run:
            Photo.objects.bulk_update(dirty, FIELDS, batch_size=500)
        changed += len(dirty)
        done += len(batch)
        if progress:
            progress(done, total)
    return {"total": total, "changed": changed, "unchanged": total - changed,
            "changes": [(old, new, n) for (old, new), n in changes.most_common(CHANGES_KEPT)],
            "more_kinds": max(0, len(changes) - CHANGES_KEPT)}
