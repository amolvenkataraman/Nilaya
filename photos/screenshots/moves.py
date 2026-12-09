"""Moving an item between a photo library and a screenshot library (the review list's "Move to screenshots" and
the Screenshots page's "Move to photos").

The file moves with it, to where ingest would have put it (`<device>/<year>/<month>/` in a screenshot library,
`<year>/<month>/` in a photo library), with a rename on the same disk, else a copy that is compared byte for byte
before the source goes. The row keeps its id, so its thumbnail and everything pointing at it stay; its kind,
library and path change, its signed URLs follow (regen_hashes) and its thumbnail is made again for the other
kind's box. A screenshot leaves every shared album first, and stops being any album's cover.

The arrival details (ScreenshotInfo) are kept both ways: they are how ingest knows the copy still in the old
library's Ingest is this item, rather than a new one."""

import contextlib
import datetime
import errno
import os

from django.db import transaction

from photos import cache as photo_cache
from photos.AI.duplicates import md5_hash
from photos.indeximg import _library_slot, _place, date_folder, ingest_lock, same_content
from photos.models import PHOTO, SCREENSHOTS, Photo, ShareAlbum, ShareAlbum_Photo
from photos.photofile import make_naive

from . import detect
from .ingest import device_from, library_folder, phone_of
from .models import ScreenshotCandidate, ScreenshotInfo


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
        _place(src, dest)  # another disk: copy, prove it, then remove the source
        if not same_content(src, dest):
            os.remove(dest)
            raise CantMove(f"The copy of {src} doesn't match it") from None
        os.remove(src)


def move(photo, target):
    """Move one Photo row (any kind) into the library `target` of the other kind. Raises CantMove."""
    if photo.album.kind == target.kind:
        raise CantMove("It's in a library of that kind already")
    if photo.raw_filepath or photo.orig_filepath:
        raise CantMove("It has a RAW or original file next to it")  # prototype: those stay photos
    src = photo.get_filepath()
    if not os.path.isfile(src):
        raise CantMove("Its file is missing")
    name = os.path.basename(photo.filepath)
    dt = make_naive(photo.date_taken) or datetime.datetime.now()
    info = ScreenshotInfo.objects.filter(photo=photo).first()
    if target.kind == SCREENSHOTS:
        device = info.device if info else device_from(name, phone_of(photo.album, target))
        folder = library_folder(target, device, dt)
    else:
        folder = date_folder(target, dt)
    state, where = _library_slot(src, target, [target], folder, name)
    if state != "new":
        raise CantMove(f"The other library already has {where}")
    digest = photo.md5_hash or md5_hash(src)
    size = os.path.getsize(src)
    _move_file(src, target.location + where)
    with transaction.atomic():
        Photo.all_kinds.filter(pk=photo.pk).update(album=target, kind=target.photo_kind, filepath=where)
        if target.kind == SCREENSHOTS:
            ShareAlbum_Photo.objects.filter(photo_id=photo.pk).delete()
            ShareAlbum.objects.filter(cover_photo_id=photo.pk).update(cover_photo=None)
            if info is None:
                ScreenshotInfo.objects.create(photo_id=photo.pk, device=device, app=detect.app_from_name(name)[:64],
                                              source_name=name[:128], orig_size=size, orig_md5=digest)
        ScreenshotCandidate.objects.filter(photo_id=photo.pk).update(verdict=target.photo_kind)
    moved = Photo.all_kinds.select_related("album").get(pk=photo.pk)
    moved.gen_thumbnail()  # the other kind's box; also regenerates the signed hashes
    return moved


def move_many(photos, target):
    """Move these rows to `target`, holding both libraries' ingest locks so an ingest doesn't import or compare
    against a file mid-move. Returns (moved ids, {id: why not})."""
    moved, failed = [], {}
    with contextlib.ExitStack() as stack:
        held = [stack.enter_context(ingest_lock(album_id))
                for album_id in sorted({p.album_id for p in photos} | {target.id})]
        if not all(held):
            return [], {str(p.id): "An ingest of one of these libraries is running; try again when it's done"
                        for p in photos}
        for p in photos:
            try:
                moved.append(move(p, target).id)
            except (CantMove, OSError) as exc:
                failed[str(p.id)] = str(exc)
    if moved:
        transaction.on_commit(photo_cache.schedule_matview_refresh)  # per-day counts and the heat map
    return moved, failed


def keep_as_photos(photo_ids):
    """The review list's "Keep as a photo": remembered, so they aren't listed again."""
    return ScreenshotCandidate.objects.filter(photo_id__in=photo_ids, verdict=None).update(verdict=PHOTO)


def _db_signal(path, mime, make, model, w, h, tags):
    """detect's signals from what the database already holds about a photo (no file is read)."""
    signal = detect.by_path(path)
    if signal.strength or make or model:
        return signal
    if str((tags or {}).get("Software", "")).startswith("Android"):
        return detect.Signal(detect.STRONG, "android exif")
    if (mime == "image/png" or path.lower().endswith(".png")) and w and h:  # mimetype is often unset
        if (w, h) in detect.SCREEN_SIZES or (h, w) in detect.SCREEN_SIZES:
            return detect.Signal(detect.MEDIUM, "screen-sized png")
        if h / w > detect.TALL:
            return detect.Signal(detect.MEDIUM, "tall png")
    return detect.NONE


def find_in_photo_libraries(list_them=False, progress=None):
    """Settings › Maintenance "Find screenshots in photo libraries": the photos that look like screenshots,
    counted by reason. Nothing moves; with list_them, the ones not decided yet go on the review list (where the
    owner moves them or keeps them as photos)."""
    rows = Photo.objects.filter(screenshot_review__isnull=True).values_list(
        "id", "filepath", "mimetype", "camera_make", "camera_model", "width", "height", "photo_exif_tags")
    total = rows.count()
    found, reasons, samples = [], {}, {}
    for n, (pid, path, *details) in enumerate(rows.iterator(chunk_size=2000), 1):
        signal = _db_signal(path, *details)
        if signal.strength:
            why = f"{signal.strength}: {signal.reason}"
            found.append((pid, why))
            reasons[why] = reasons.get(why, 0) + 1
            samples.setdefault(why, []).append(os.path.basename(path))
        if progress and n % 2000 == 0:
            progress(n, total)
    if list_them:
        ScreenshotCandidate.objects.bulk_create([ScreenshotCandidate(photo_id=pid, reason=why) for pid, why in found],
                                                ignore_conflicts=True)
    return {"checked": total, "found": len(found), "by_reason": reasons,
            "samples": {why: names[:8] for why, names in samples.items()}}
