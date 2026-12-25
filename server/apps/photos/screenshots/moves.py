"""Moving an item between a photo library and a screenshot library (the review list's "Move to screenshots" and
the Screenshots page's "Move to photos"), and finding screenshots among photos.

The file moves with it (and a Live Photo's clip), to where ingest would have put it (`<year>/<month>/`), with a rename on the same disk,
else a copy that is compared byte for byte before the source goes. The row keeps its id, so its thumbnail and
everything pointing at it stay; its kind, library and path change, its signed URLs follow (regen_hashes) and its
thumbnail is made again for the other kind's box. A screenshot leaves every shared album first, stops being any
album's cover and loses its faces (photos.people.leave). Copies of the file still in the old library's Ingest go
too, as when a photo is deleted (indeximg.delete_photos): the next ingest would bring it back there."""

import contextlib
import datetime
import errno
import functools
import os

from django.db import transaction

from apps.photos import cache as photo_cache
from apps.photos import people
from apps.photos.indeximg import copies_in, ingest_by_size
from apps.photos.ingest import date_folder, ingest_lock, library_slot, place, same_content
from apps.photos.models import PHOTO, SCREENSHOTS, Album, AlbumPhoto, Photo
from apps.photos.photofile import make_naive

from . import detect
from .models import ScreenshotCandidate


class CantMove(Exception):
    pass


def _move_file(src, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        if os.path.lexists(dest):
            raise CantMove(f"{dest} exists")
        os.rename(src, dest)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        place(src, dest)  # another disk: copy, prove it, then remove the source
        if not same_content(src, dest):
            os.remove(dest)
            raise CantMove(f"The copy of {src} doesn't match it") from None
        os.remove(src)


def move(photo, target, ingest_copies=ingest_by_size):
    """Move one Photo row (any kind) into the library `target` of the other kind. Raises CantMove."""
    if photo.library.kind == target.kind:
        raise CantMove("It's in a library of that kind already")
    if photo.raw_filepath or photo.orig_filepath:
        raise CantMove("It has a RAW or original file next to it")  # RAW/original pairs stay photos
    dt = make_naive(photo.date_taken) or datetime.datetime.now()
    went, moves = {}, []
    for field in ("live_filepath", "filepath"):
        if not getattr(photo, field):
            continue
        src = photo.library.path + getattr(photo, field)
        if not os.path.isfile(src):
            raise CantMove("Its file is missing")
        state, where = library_slot(src, target, [target], date_folder(target, dt), os.path.basename(src))
        if state != "new":
            raise CantMove(f"The other library already has {where}")
        went[field] = where
        moves.append((src, target.path + where))
    copies = [c for src, _ in moves for c in copies_in(src, ingest_copies(photo.library.path))]
    for n, (src, dest) in enumerate(moves):
        try:
            _move_file(src, dest)
        except (CantMove, OSError):
            for back, there in moves[:n]:  # both files go, or neither
                _move_file(there, back)
            raise
    for copy in copies:
        with contextlib.suppress(OSError):
            os.remove(copy)
    with transaction.atomic():
        Photo.all_kinds.filter(pk=photo.pk).update(library=target, kind=target.photo_kind, **went)
        if target.kind == SCREENSHOTS:
            AlbumPhoto.objects.filter(photo_id=photo.pk).delete()
            Album.objects.filter(cover_photo_id=photo.pk).update(cover_photo=None)
            people.leave(photo)
        ScreenshotCandidate.objects.filter(photo_id=photo.pk).update(verdict=target.photo_kind)
    moved = Photo.all_kinds.select_related("library").get(pk=photo.pk)
    moved.gen_thumbnail()  # the other kind's box; also regenerates the signed hashes
    return moved


def move_many(photos, target):
    """Move these rows to `target`, holding both libraries' ingest locks so an ingest doesn't import or compare
    against a file mid-move. Returns (moved ids, {id: why not})."""
    moved, failed = [], {}
    with contextlib.ExitStack() as stack:
        held = [stack.enter_context(ingest_lock(library_id))
                for library_id in sorted({p.library_id for p in photos} | {target.id})]
        if not all(held):
            return [], {str(p.id): "An ingest of one of these libraries is running; try again when it's done"
                        for p in photos}
        # Each old library's Ingest is walked once, however many items leave it.
        ingest_copies = functools.cache(ingest_by_size)
        for p in photos:
            try:
                moved.append(move(p, target, ingest_copies).id)
            except (CantMove, OSError) as exc:
                failed[str(p.id)] = str(exc)
    if moved:
        transaction.on_commit(photo_cache.schedule_matview_refresh)  # per-day counts and the heat map
    return moved, failed


def keep_as_photos(photo_ids):
    """The review list's "Keep as a photo": remembered, so they aren't listed again."""
    return ScreenshotCandidate.objects.filter(photo_id__in=photo_ids, verdict=None).update(verdict=PHOTO)


def find_in_photo_libraries(list_them=False, progress=None):
    """Settings › Maintenance "Find screenshots in photo libraries": the photos that look like screenshots in the
    libraries that send screenshots somewhere (Library.screenshots_to), counted by reason. Nothing moves; with
    list_them, the ones not decided yet go on the review list (where the owner moves them to that library or keeps
    them as photos)."""
    rows = Photo.objects.filter(library__screenshots_to__isnull=False, screenshot_review__isnull=True).values_list(
        "id", "filepath", "mimetype", "camera_make", "camera_model", "width", "height", "exif__Software")
    total = rows.count()
    found, reasons, samples = [], {}, {}
    for n, (pid, path, mime, make, model, w, h, software) in enumerate(rows.iterator(chunk_size=2000), 1):
        # detect's rule on what the database holds (no file is read); mimetype is often unset, the name says PNG
        png = mime == "image/png" or path.lower().endswith(".png")
        signal = detect.by_path(path)
        if not signal.strength:
            signal = detect.by_facts(png, w, h, make or model, software)
        if signal.strength:
            why = f"{signal.strength}: {signal.reason}"
            found.append((pid, signal.reason))  # the review list shows the reason; the report counts by strength too
            reasons[why] = reasons.get(why, 0) + 1
            samples.setdefault(why, []).append(os.path.basename(path))
        if progress and n % 2000 == 0:
            progress(n, total)
    if list_them:
        ScreenshotCandidate.objects.bulk_create([ScreenshotCandidate(photo_id=pid, reason=r) for pid, r in found],
                                                ignore_conflicts=True)
    return {"checked": total, "found": len(found), "by_reason": reasons,
            "samples": {why: names[:8] for why, names in samples.items()}}
