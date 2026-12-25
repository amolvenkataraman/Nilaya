"""Photos' maintenance jobs (Settings › Maintenance), registered with ctx.jobs(JOBS) in apps/photos/app.py; the
platform runs them (nilaya/maintenance)."""

from nilaya.maintenance.jobs import Job, Option, command

from .models import BROKEN_GPS, Photo, refresh_photo_matviews


def _geotagged():
    return Photo.objects.filter(latitude__isnull=False, longitude__isnull=False).exclude(BROKEN_GPS)


def photo_places(run, options):
    from .place_names import name_photos

    photos = _geotagged()
    if options.get("missing_only"):
        photos = photos.filter(location_city__isnull=True)
    found = name_photos(photos, dry_run=bool(options.get("preview")), progress=run.progress)
    if not options.get("preview") and found["changed"]:
        refresh_photo_matviews()  # browse lists and stats are cached
    verb = "would change" if options.get("preview") else "changed"
    return f"{found['total']:,} photos checked, {found['changed']:,} {verb}", found


def photo_captions(run, options):
    from .captions import read_missing

    found = read_missing(progress=run.progress)
    missing = f", {found['missing']:,} files not found (run again when they're back)" if found["missing"] else ""
    return f"{found['total']:,} photos read, {found['found']:,} captions found{missing}", found


def photo_caches(run, options):
    refresh_photo_matviews()
    return "Photo map and day caches refreshed", {}


def ingest(run, options):
    from .tasks import ingest_all_photos

    ingest_all_photos(None)
    return "Ingest finished for every library (owners are notified of new photos)", {}


def find_screenshots(run, options):
    from .screenshots.moves import find_in_photo_libraries

    found = find_in_photo_libraries(list_them=bool(options.get("list")), progress=run.progress)
    listed = " and listed for review" if options.get("list") else ""
    return f"{found['checked']:,} photos checked, {found['found']:,} look like screenshots{listed}", found


JOBS = (
    Job("photo-places", "Name photo places",
        "Name every geotagged photo's city, state and country with placewise. Preview first to see what changes.",
        "Photos", photo_places,
        (Option("preview", "Preview only (change nothing)", True), Option("missing_only", "Only photos without a place"))),
    Job("photo-captions", "Read captions from files",
        "Fill in captions from the photos' files and .xmp sidecars, for photos imported before captions were read. Each "
        "photo is read once: captions you wrote or cleared stay, and a run that stops goes on where it was.",
        "Photos", photo_captions),
    Job("photo-caches", "Refresh photo caches",
        "Rebuild the photo map and per-day caches and clear cached stats, for when they look out of date.",
        "Photos", photo_caches),
    Job("photo-ingest", "Ingest new files",
        "Look for new files in every library's folders and add them, as each owner's Ingest button does.",
        "Photos", ingest),
    Job("photo-live", "Join Live Photos with their clips",
        "Find iPhones' Live Photos that are in a library as a photo and a separate short video, and make each pair one "
        "photo that plays; motion photos (Google, Samsung) are marked too. Reads every photo, so it takes a while on a "
        "big library. Files are never changed or deleted.",
        "Photos", command("join_live_photos", dry_run=True), (Option("dry_run", "Report only (change nothing)", True),)),
    Job("photo-orientation", "Fix photo orientation",
        "Correct the stored size of rotated photos and remake video thumbnails. Files are never changed.",
        "Photos", command("fix_orientation", dry_run=True), (Option("dry_run", "Report only (change nothing)", True),)),
    Job("photo-duplicates", "Find duplicate files",
        "Hash photos that have no file hash yet, so Duplicates can find exact copies.",
        "Photos", command("index_photos", feature="duplicates", sleep=0)),
    Job("photo-screenshots", "Find screenshots in photo libraries",
        "In photo libraries that send their screenshots to a screenshot library, count the photos that look like "
        "screenshots (by name, Android EXIF without a camera, or a screen-sized PNG). Nothing is moved; listing them "
        "puts them on the Screenshots review list.",
        "Photos", find_screenshots, (Option("list", "List them for review"),)),
    Job("photo-quality", "Score blur",
        "Score sharpness for photos that have no score yet (Superlatives and the blur filter use it).",
        "Photos", command("index_photos", feature="quality", sleep=0)),
)
