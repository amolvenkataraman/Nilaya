"""Ingest: files dropped in an album's Ingest folder (by sync apps, cameras' cards, other people's phones) become
photos in the library. A file counts as imported only when the library holds the same bytes under its name; another
file with that name (a second camera's IMG_1234.JPG) is imported under a numbered one, and Ingest only ever loses a
file proven identical to one in the library."""

import datetime
import hashlib
import itertools
import logging
import os
import re
import shutil
import stat

from django.conf import settings
from django.utils import timezone

from Comptech.utils import cache_lock
from photos import imaging
from photos.models import SCREENSHOTS, Album, Photo, refresh_photo_location_cache
from photos.photofile import (PHOTO_EXTENSIONS, RAW_EXTENSIONS, VIDEO_EXTENSIONS, _extension, _extract_date_taken,
                              make_naive)

logger = logging.getLogger(__name__)

# An ingest holds its album's lock this long past its last file (it extends it after each one): far longer than one
# file takes (a big video copied to the HDD, then its thumbnail), short enough that a crashed run's lock goes soon.
INGEST_LOCK_SECONDS = 30 * 60
# How long a comparison of two files is remembered (same_content), while neither changes.
SAME_CACHE_SECONDS = 90 * 24 * 3600
CHUNK = 1024 * 1024


# ---------------------------------------------------------------- files

def ingest_folder(location):
    """The Ingest folder of the album at `location` (which ends in /), where new files arrive."""
    return f"{location}Ingest"


def ingest_files(location):
    """(path, os.stat_result) of the regular files in the Ingest folder of the album at `location`, at any depth,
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


def delete_photos(photos):
    """Delete photos with their files (main, original, RAW) and thumbnails. Copies of those files still in the
    library's Ingest folder go too, or the next ingest would bring them back; but only copies with the same bytes,
    compared before the library file goes: another photo that happens to have the same name stays."""
    ingest = {}  # album location: its Ingest folder's files by size, walked once however many photos go
    for p in photos:
        location = p.album.location
        if location not in ingest:
            ingest[location] = ingest_by_size(location)
        files = [location + f for f in (p.filepath, p.orig_filepath, p.raw_filepath) if f]
        copies = [c for f in files if os.path.isfile(f) for c in copies_in(f, ingest[location])]

        try:
            os.remove(p.get_thumb_filepath())
        except FileNotFoundError: pass

        try:
            os.remove(p.get_filepath())
        except FileNotFoundError: pass

        try:
            if p.orig_filepath != None:
                if os.path.exists(p.album.location + p.orig_filepath):
                    os.remove(p.album.location + p.orig_filepath)
                Photo.all_kinds.filter(album=p.album, filepath=p.orig_filepath).delete()
            if p.raw_filepath != None:
                if os.path.exists(p.album.location + p.raw_filepath):
                    os.remove(p.album.location + p.raw_filepath)
                Photo.all_kinds.filter(album=p.album, filepath=p.raw_filepath).delete()
        except FileNotFoundError: pass

        for copy in copies:
            try:
                os.remove(copy)
            except OSError:
                pass

        p.delete()


def delete_photo(p):
    delete_photos([p])


def _open_regular(path):
    """A regular file opened for reading, never through a symlink (one could be swapped in after the walk), and
    without blocking on a FIFO."""
    f = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
        f.close()
        raise OSError(f"{path} is not a regular file")
    return f


def _signature(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def same_content(a, b):
    """Whether files a and b hold the same bytes: sizes, then the bytes themselves, never a hash (deleting from
    Ingest rests on this). Ingest keeps files for months and each ingest looks at all of them, so the answer is
    remembered in the cache along with both files' inode, size, and modification and change times: writing to either
    file changes its ctime, which can't be set back, and they are compared again. Raises OSError if one is missing."""
    from django.core.cache import cache
    sa, sb = os.lstat(a), os.lstat(b)
    if not (stat.S_ISREG(sa.st_mode) and stat.S_ISREG(sb.st_mode)) or sa.st_size != sb.st_size:
        return False
    if (sa.st_dev, sa.st_ino) == (sb.st_dev, sb.st_ino):
        return True  # one file under two names (a hard link: local testing)
    key = "photos:same:" + hashlib.sha256(f"{a}\0{b}".encode()).hexdigest()
    signature = (_signature(sa), _signature(sb))
    try:
        known = cache.get(key)
        if known and known[0] == signature:
            return known[1]
    except Exception:
        pass
    with _open_regular(a) as fa, _open_regular(b) as fb:
        while True:
            chunk = fa.read(CHUNK)
            if chunk != fb.read(CHUNK):
                same = False
                break
            if not chunk:
                same = True
                break
    try:
        cache.set(key, (signature, same), SAME_CACHE_SECONDS)
    except Exception:
        pass
    return same


def _place(src, dest):
    """Put an Ingest file in the library at dest, which must not exist yet. Copied from a descriptor opened without
    following links, with the file's times and mode, as copy2 did. Local testing hardlinks instead: instant, no extra
    disk, and nothing in the app writes library files in place."""
    if getattr(settings, 'PHOTOS_INGEST_HARDLINK', False):
        try:
            os.link(src, dest, follow_symlinks=False)  # a symlink would be linked itself, not its target: checked
        except OSError:
            pass  # different filesystem: copy
        else:
            if stat.S_ISREG(os.lstat(dest).st_mode):
                return
            os.remove(dest)
            raise OSError(f"{src} is not a regular file")
    with _open_regular(src) as fin:
        st = os.fstat(fin.fileno())
        try:
            with open(dest, "xb") as fout:
                shutil.copyfileobj(fin, fout, CHUNK)
            os.utime(dest, ns=(st.st_atime_ns, st.st_mtime_ns))
            os.chmod(dest, stat.S_IMODE(st.st_mode))
        except BaseException:
            if os.path.isfile(dest):
                os.remove(dest)  # a half copy would pass for a different photo of that name next time
            raise


def _numbered(filename, n, room):
    """filename, or for n > 1 its numbered variant: IMG_1234.JPG, IMG_1234_2.JPG... (RAW pairing reads past _2 to
    _9), shortened before the extension to fit in `room` characters (the filepath column)."""
    stem, ext = os.path.splitext(filename)
    suffix = f"_{n}" if n > 1 else ""
    return stem[:max(1, room - len(suffix) - len(ext))] + suffix + ext


def _library_slot(src, album, family, folder, filename):
    """Where the Ingest file `src` goes in `album`, in `folder` (relative to the album: "2024/5/" or ""):
    ("new", relative path) at the first free name (filename, filename_2, ...); ("in library", path) when the file
    at one of those names has the same bytes; ("unknown", path) when a photo of the album family has one of those
    names but its file can't be read to compare (disk offline, file gone): src is left alone then."""
    room = Photo._meta.get_field("filepath").max_length - len(folder)
    for n in itertools.count(1):
        relpath = folder + _numbered(filename, n, room)
        holders = {p.album.location + relpath
                   for p in Photo.all_kinds.filter(album__in=family, filepath=relpath).select_related("album")}
        if os.path.lexists(album.location + relpath):
            holders.add(album.location + relpath)
        if not holders:
            return "new", relpath
        unreadable = None
        for path in holders:
            try:
                if same_content(src, path):
                    return "in library", path
            except OSError:
                unreadable = path
        if unreadable:
            return "unknown", unreadable
        # Every file of that name holds something else: try the next name.


def _drop_if_old(path, st, days, why):
    """Delete an Ingest file already in the library (same bytes: _library_slot) once it has been in Ingest `days`
    days. Counted from when it arrived (the later of its modification and change times), not from when it was taken:
    a camera whose clock is years behind would have its files go at their first ingest. Deleting a proven copy loses
    nothing either way; the wait only keeps recent files in Ingest (a phone's sync folder) a while."""
    age = datetime.datetime.now() - datetime.datetime.fromtimestamp(max(st.st_mtime, st.st_ctime))
    if age.days >= days:
        print(f"  -> {why}, and has been in Ingest over {days} days. Deleting it from Ingest.")
        try:
            os.remove(path)
        except OSError:
            pass
    else:
        print(f"  -> {why}. Skipping (retaining in Ingest).")


# ---------------------------------------------------------------- ingest

def ingest_lock(album_id):
    """The lock an ingest holds on its library. Whatever else places, replaces or moves files in a library takes it
    too (screenshots routed to it, compression, moves between kinds), so an ingest never compares against or
    imports next to a file mid-change. Not waited for: `with ingest_lock(id) as held:`, held false when it's taken."""
    return cache_lock(f"photos:ingest:{album_id}", INGEST_LOCK_SECONDS)


def photo_ingest_for_album(album, user, refresh_matviews=True):
    """Import the new files of the album's Ingest folder (at any depth): photos and videos as new photos, RAW files
    next to the photo they go with. Returns the new photos, or None when another ingest of this album is running
    (the owner and an editor both pressing Ingest, or the Maintenance job): it is left to that one, as two at once
    would both import the same files."""
    with ingest_lock(album.pk) as lock:
        if not lock:
            print(f"Album ID {album.id} ({album.name}) is being ingested already; skipped.")
            return None
        new_photos = _ingest(album, user, lock)
    if refresh_matviews:
        refresh_photo_location_cache()
    return new_photos


def _ingest(album, user, lock):
    normal_files, raw_files = [], []
    for path, st in ingest_files(album.location):
        if "\n" in path or "\r" in path:  # would pass options to exiftool (photofile.read_exiftool)
            logger.warning("Skipped %r: line break in its name", path)
            continue
        ext = _extension(path)
        if ext in PHOTO_EXTENSIONS or ext in VIDEO_EXTENSIONS:
            normal_files.append((path, st))
        elif ext in RAW_EXTENSIONS:
            raw_files.append((path, st))

    family = [album] + list(Album.objects.filter(parent_album=album))
    print(f"Starting ingestion for Album ID {album.id} ({album.name})")
    print(f"Found {len(normal_files)} normal files and {len(raw_files)} RAW files.")

    from photos.screenshots import ingest as screenshots
    if album.kind == SCREENSHOTS:  # one folder per device, dated by name first; screenshots have no RAWs
        steps = ((screenshots.ingest_file, normal_files),)
    else:  # photos (dated by EXIF first), with screenshots that arrive among them routed away (photos.screenshots.ingest)
        route = screenshots.Router(album)
        steps = ((route.photo_or_screenshot, normal_files), (_ingest_raw, raw_files))
    new_photos = []
    for ingest_one, files in steps:
        for path, st in files:
            if not lock.extend():
                logger.error("Album %s: the ingest lock expired and was taken by another run; stopping", album.id)
                return new_photos
            try:
                photo = ingest_one(album, user, family, path, st)
            except Exception:  # one bad file mustn't stop the others
                logger.exception("Couldn't ingest %s; carrying on", path)
                continue
            if photo:
                new_photos.append(photo)
    return new_photos


def date_folder(album, dt):
    """Where in a library a file taken at dt goes: its year and month folder, or the top when it isn't split."""
    return f"{dt.year}/{dt.month}/" if album.split else ""


def import_file(album, user, family, path, st, folder, dt, kept=None):
    """Put the Ingest file `path` in `album` under `folder` (relative to the album, "" or ending in /), taken at
    `dt` (naive local wall time): a new Photo with its details and thumbnail, or None when the library holds it
    already (then the Ingest copy goes once it is old: _drop_if_old) or can't be compared. `kept(photo)`, when
    given, runs right after the row is saved, before the details and thumbnail (what the caller must record)."""
    name = os.path.basename(path)
    state, where = _library_slot(path, album, family, folder, name)
    if state == "in library":
        _drop_if_old(path, st, getattr(settings, 'PHOTOS_INGEST_RETENTION_DAYS', 365),
                     f"File {name} is already ingested (as {where})")
        return None
    if state == "unknown":
        print(f"  -> File {name}: {where} has its name but can't be read to compare. Retaining in Ingest.")
        return None

    dest = album.location + where
    print(f"  -> Ingesting new file: {name} -> {dest}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    _place(path, dest)
    # EXIF/filename dates are local wall time: store them as such, explicitly.
    p = Photo(owner=user, album=album, filepath=where, video=_extension(name) in VIDEO_EXTENSIONS,
              date_taken=timezone.make_aware(dt))
    try:
        p.save()
        if kept:
            kept(p)
    except Exception:
        if p.pk and not p._state.adding:
            p.delete()
        os.remove(dest)  # a library file without its photo would pass for imported at the next ingest
        raise
    # Each step on its own: a photo whose details or thumbnail can't be read is still kept and shown.
    for step in (p.update_all_metadata, p.gen_thumbnail, p.regen_hashes):
        try:
            step()
        except Exception:
            logger.exception("%s failed for %s; the photo is kept without it", step.__name__, dest)
    return p


def _ingest_raw(album, user, family, raw_filepath, st):
    """A RAW file: put next to the photo it goes with (same name, or same YYYYMMDD_HHMMSS, nearest in time). One
    that matches no photo stays in Ingest: it may be the only copy of that picture."""
    raw_dt = _extract_date_taken(raw_filepath)
    raw_base_name, _ = os.path.splitext(os.path.basename(raw_filepath))
    raw_base_name = re.sub(r'[\s\-\_]*\(\d+\)$', '', raw_base_name)
    raw_base_name = re.sub(r'[\s\-\_]+[1-9]$', '', raw_base_name)

    raw_match = re.search(r'\d{8}_\d{6,}', raw_base_name)

    search_term = raw_match.group() if raw_match else raw_base_name
    potential_photos = list(Photo.all_kinds.filter(album__in=family, filepath__icontains=search_term).select_related("album"))

    matched_photos = []
    for p in potential_photos:
        p_base_name = os.path.splitext(os.path.basename(p.filepath))[0]
        p_base_name = re.sub(r'[\s\-\_]*\(\d+\)$', '', p_base_name)
        p_base_name = re.sub(r'[\s\-\_]+[1-9]$', '', p_base_name)

        p_match = re.search(r'\d{8}_\d{6,}', p_base_name)
        if p_base_name.lower() == raw_base_name.lower() or (raw_match and p_match and raw_match.group() == p_match.group()):
            matched_photos.append(p)

    if not matched_photos:
        print(f"  -> RAW file {raw_base_name} matched no photos. Skipping (retaining in Ingest).")
        return None

    naive_raw_date = make_naive(raw_dt)
    chosen_photo = min(matched_photos, key=lambda p: abs(make_naive(p.date_taken) - naive_raw_date) if make_naive(p.date_taken) and naive_raw_date else datetime.timedelta.max)

    folder = os.path.dirname(chosen_photo.filepath)
    state, where = _library_slot(raw_filepath, chosen_photo.album, family, f"{folder}/" if folder else "",
                                 os.path.basename(raw_filepath))
    if state == "in library":
        _drop_if_old(raw_filepath, st, getattr(settings, 'PHOTOS_INGEST_RAW_RETENTION_DAYS', 365),
                     f"RAW file {raw_base_name} is already associated (as {where})")
        return None
    if state == "unknown":
        print(f"  -> RAW file {raw_base_name}: {where} has its name but can't be read to compare. Retaining in Ingest.")
        return None

    print(f"  -> Associating RAW file {raw_base_name} with Photo ID {chosen_photo.id}")
    dest = chosen_photo.album.location + where
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    _place(raw_filepath, dest)

    chosen_photo.raw_filepath = where
    chosen_photo.update_file_sizes()
    chosen_photo.save_fields(["raw_filepath", "size", "size_total"])
    return None
