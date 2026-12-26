"""Trash: a deleted photo (or screenshot) stays restorable for [photos] keep_trash_days, then a daily job deletes it
for good (tasks.empty_old_trash).

Being in Trash is one column, Photo.trashed_at. The default managers leave such rows out (models.PhotosOnly,
screenshots.models.ScreenshotManager), so every page, count, map, album, search, shared link and AI job does too; what
reaches photos through another table tests photo__trashed_at itself (albums, faces). Files stay where they are and
rows keep everything that points at them, so restoring is one UPDATE and brings back the albums, place, faces, RAW and
hidden state. Only delete_photos (photos/indeximg.py), at the end, touches files.

Who: the owners and editors of the photo's library, as for deleting. A hidden photo is hidden in Trash too
(photos/hidden.py). Adding a photo again that is in Trash restores it (ingest.added_again)."""

import datetime
import functools
import logging
import os

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import cache as photo_cache
from . import hidden as hidden_mode
from .models import LibraryMember, Photo

logger = logging.getLogger(__name__)


def visible(request):
    """What's in Trash, photos and screenshots, that this request may see, and so restore or delete for good."""
    mine = LibraryMember.all_kinds.filter(user=request.user).editing().values("library_id")
    return hidden_mode.visible(Photo.all_kinds.filter(trashed_at__isnull=False, library_id__in=mine), request)


def _with_originals(photos):
    """The photos' ids, with those of an original, RAW or clip next to one that has a row of its own (old imports):
    delete_photos takes them along, so they go to Trash, and come back, together."""
    ids, kept = {p.id for p in photos}, {}
    for p in photos:
        kept.setdefault(p.library_id, []).extend(f for f in (p.orig_filepath, p.raw_filepath, p.live_filepath) if f)
    for library_id, files in kept.items():
        if files:
            ids.update(Photo.all_kinds.filter(library_id=library_id, filepath__in=files).values_list("id", flat=True))
    return ids


def put(photos):
    """Put these photos in Trash."""
    Photo.all_kinds.filter(id__in=_with_originals(photos), trashed_at=None).update(trashed_at=timezone.now())
    transaction.on_commit(photo_cache.schedule_matview_refresh)  # per-day counts and the heat map


def restore(photos):
    """Take these photos out of Trash."""
    Photo.all_kinds.filter(id__in=_with_originals(photos)).update(trashed_at=None)
    transaction.on_commit(photo_cache.schedule_matview_refresh)


def _online(path):
    """Whether a library's folder is there with something in it. A disk that isn't mounted has neither, and deleting
    then would drop the photo's row and leave its file behind."""
    try:
        with os.scandir(path) as it:
            return next(it, None) is not None
    except OSError:
        return False


def purge(trashed, most=None):
    """Delete photos in Trash for good, the longest there first, `most` of them at a time. One that can't be deleted
    (its library's disk is offline, a file that isn't ours to remove) stays for next time. -> how many went."""
    from .indeximg import delete_photos, ingest_by_size
    online, ingest = functools.cache(_online), functools.cache(ingest_by_size)
    gone = 0
    for pk in list(trashed.order_by("trashed_at").values_list("id", flat=True)):
        if gone == most:
            break
        # Looked up again right before: one restored since this began stays.
        photo = Photo.all_kinds.filter(pk=pk, trashed_at__isnull=False).select_related("library").first()
        if photo is None:
            continue
        if not online(photo.library.path):
            logger.warning("Kept %s in Trash: %s can't be reached", pk, photo.library.path)
            continue
        try:
            delete_photos([photo], ingest)
            gone += 1
        except OSError:
            logger.exception("Couldn't delete %s from Trash; it stays there", pk)
    return gone


def expired():
    """The photos whose days in Trash are over."""
    before = timezone.now() - datetime.timedelta(days=settings.PHOTOS_KEEP_TRASH_DAYS)
    return Photo.all_kinds.filter(trashed_at__lte=before)
