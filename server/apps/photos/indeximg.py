"""A library's Ingest folder: files dropped there (by sync apps, cameras' cards, other people's phones, uploads from
the web app) become photos in the library. This module walks the folder and runs an ingest of it; the work on each
file (comparing, placing, importing, RAW pairing, what stays in Ingest) is photos/ingest.py's, shared with every other
way in. Ingest only ever loses a file proven identical to one in the library. A one-off "move" ingest
(`manage.py ingest --move`, to bring in a folder of existing photos without a second copy of them) also lets go of
each Ingest file once it is imported; a file already in the library stays, as in any ingest. Deleting a photo for
good (delete_photos, from Trash: photos/trash.py) takes its copies still in Ingest with it."""

import contextlib
import functools
import logging
import os
import stat

from apps.photos import broken
from apps.photos.ingest import Run, arrived_after, ingest_batch, ingest_lock, running, same_content
from apps.photos.models import Photo, refresh_photo_matviews

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------- files

def ingest_folder(location):
    """The Ingest folder of the library at `location` (which ends in /), where new files arrive."""
    return f"{location}Ingest"


def ingest_files(location):
    """(path, os.stat_result) of the regular files in the Ingest folder of the library at `location`, at any depth,
    hidden ones (.name, and in hidden folders) left out. Symlinks, to files or folders, are skipped and never
    followed: Ingest is filled by sync apps and other people's devices, and a link put there must not have ingest
    read, copy or delete what is outside it. (Ingest itself may be a link: the server's owner set it up.)"""
    for root, dirs, files in os.walk(ingest_folder(location)):  # followlinks=False: linked folders aren't entered
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.startswith("."):
                continue
            path = os.path.join(root, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                yield path, st


def ingest_by_size(location):
    """The Ingest folder's files by size, to look for copies of library files (copies_in) with a single walk."""
    by_size = {}
    for path, st in ingest_files(location):
        by_size.setdefault(st.st_size, []).append(path)
    return by_size


def copies_in(path, by_size):
    """The files of an ingest_by_size index with the same bytes as `path`."""
    found = []
    for candidate in by_size.get(os.path.getsize(path), ()):
        try:
            if same_content(path, candidate):
                found.append(candidate)
        except OSError:
            pass
    return found


def delete_photos(photos, ingest=None):
    """Delete photos with their files (main, original, RAW, Live Photo clip) and thumbnails. Copies of those files
    still in the library's Ingest folder go too, or the next ingest would bring them back; but only copies with the
    same bytes, compared before the library file goes: another photo that happens to have the same name stays. So does
    a copy put there since the photo went to Trash: someone added it again. `ingest`: a cached ingest_by_size, to
    share."""
    ingest = ingest or functools.cache(ingest_by_size)  # each library's Ingest walked once, however many photos go
    for p in photos:
        location = p.library.path
        files = [location + f for f in (p.filepath, p.orig_filepath, p.raw_filepath, p.live_filepath) if f]
        copies = [c for f in files if os.path.isfile(f) for c in copies_in(f, ingest(location))
                  if not (p.trashed_at and arrived_after(os.lstat(c), p.trashed_at))]

        for path in (p.get_filepath(), p.get_thumb_filepath()):
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)
        for rel in (p.orig_filepath, p.raw_filepath, p.live_filepath):
            if rel is not None:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(location + rel)
                Photo.all_kinds.filter(library=p.library, filepath=rel).delete()
        for copy in copies:
            with contextlib.suppress(OSError):
                os.remove(copy)

        p.delete()


# ---------------------------------------------------------------- ingest

def photo_ingest_for_library(library, user, refresh_matviews=True, move=False):
    """Import the new files of the library's Ingest folder (at any depth): photos and videos as new photos, RAW files
    next to the photo they go with. Returns the new photos, or None when another ingest of this library is running
    (the owner and an editor both pressing Ingest, or the Maintenance job): it is left to that one, as two at once
    would both import the same files. `move`: each file imported leaves Ingest (ingest.let_go) rather than being
    copied. Files that can't be opened stay, listed in `library.refused`."""
    with ingest_lock(library.pk) as lock:
        if not lock:
            print(f"Library ID {library.id} ({library.name}) is being ingested already; skipped.")
            return None
        with running(Run(move=move)) as run:
            new_photos = ingest_batch(library, user, ingest_files(library.path), lock)
        broken.record(library, ingest_folder(library.path), run.refused, replace=True)
    if refresh_matviews:
        refresh_photo_matviews()
    return new_photos
