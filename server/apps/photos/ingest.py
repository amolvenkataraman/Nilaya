"""Ingest, one file at a time: everything that makes a file somewhere on this server a photo in a library. Every way in
uses it, so every way in has the same checks and the same dedupe:

- a library's Ingest folder (photos/indeximg.py walks it: the Ingest button, the Maintenance job, `manage.py ingest`);
- `manage.py ingest_file`, files named by path;
- uploads from the web app (photos/uploads.py), which land in the library's Ingest folder first.

A file counts as imported only when the library holds the same bytes under its name (compared byte for byte, never by
hash); another file with that name (a second camera's IMG_1234.JPG) is imported under a numbered one. A photo in Trash
still counts, so a copy of it left in Ingest doesn't bring it back; adding it again does (added_again). Photos and
videos go in the folder of their date; a RAW file goes next to the photo it belongs to. One that matches none becomes a
photo itself, shown by the preview inside it (photos/imaging.py), until its photo turns up and takes its place
(`_lone_raw_of`); one with no preview stays where it was. A Live Photo's clip goes next to its photo (photos/live.py). A
library that sends its screenshots elsewhere routes them (photos/screenshots/ingest.py). A file that can't be opened
stays where it was (photos/broken.py).

How the source is treated is the run's (`Run`, set for one run with `running()`):
- `move`: each file imported leaves its source once the library file is proven to hold the same bytes (on one disk the
  library file is a hard link to it: no copy, nothing rewritten). Otherwise the source is copied and stays.
- `held`, for a source the library already holds: "keep" deletes it once it has been in Ingest the library's
  keep_*_days (an Ingest folder, the default); "drop" deletes it at once (an upload: nobody else keeps it); "leave"
  never touches it (a file named by path: it isn't ours)."""

import contextlib
import contextvars
import dataclasses
import datetime
import functools
import hashlib
import itertools
import logging
import os
import re
import shutil
import stat
import time

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from nilaya.utils import cache_lock
from apps.photos import broken, captions, imaging
from apps.photos.models import SCREENSHOTS, Library, Photo
from apps.photos.photofile import (PHOTO_EXTENSIONS, RAW_EXTENSIONS, VIDEO_EXTENSIONS, _extension, _extract_date_taken,
                                   make_naive)

logger = logging.getLogger(__name__)

# An ingest holds its library's lock this long past its last file (it extends it after each one): far longer than one
# file takes (a big video copied to the HDD, then its thumbnail), short enough that a crashed run's lock goes soon.
INGEST_LOCK_SECONDS = 30 * 60
# How long a comparison of two files is remembered (same_content), while neither changes.
SAME_CACHE_SECONDS = 90 * 24 * 3600
CHUNK = 1024 * 1024
MEDIA_EXTENSIONS = PHOTO_EXTENSIONS | VIDEO_EXTENSIONS | RAW_EXTENSIONS


@dataclasses.dataclass
class Run:
    move: bool = False
    held: str = "keep"  # "keep" | "drop" | "leave": see the module's docstring
    # During a move: the (source, library file) pairs place() made for the file being imported, let go of (let_go)
    # once that file's import went through.
    placed: list = dataclasses.field(default_factory=list)
    # (path, why in plain words) of each file that can't be opened (photos/broken.py): left where it was.
    refused: list = dataclasses.field(default_factory=list)


_run = contextvars.ContextVar("photos_ingest_run", default=None)


def current():
    """This run's Run: an Ingest folder's, copying, when none is set."""
    return _run.get() or Run()


@contextlib.contextmanager
def running(run):
    token = _run.set(run)
    try:
        yield run
    finally:
        _run.reset(token)


def accepted(path):
    """Whether ingest takes this file at all: a photo, video or RAW, by its extension, with no line break in its name
    (one would pass options to exiftool: photofile.read_exiftool)."""
    if "\n" in path or "\r" in path:
        return False
    return _extension(path) in MEDIA_EXTENSIONS


# ---------------------------------------------------------------- reading and comparing

def open_regular(path):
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
        return True  # one file under two names (a hard link: a move ingest, local testing)
    key = "photos:same:" + hashlib.sha256(f"{a}\0{b}".encode()).hexdigest()
    signature = (_signature(sa), _signature(sb))
    try:
        known = cache.get(key)
        if known and known[0] == signature:
            return known[1]
    except Exception:
        pass
    with open_regular(a) as fa, open_regular(b) as fb:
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


# ---------------------------------------------------------------- placing

def place(src, dest):
    """Put a file in the library at dest, which must not exist yet. Copied from a descriptor opened without following
    links, with the file's times and mode, as copy2 did. A move, and local testing, hardlink instead when both are on
    one disk: instant, no extra disk, and nothing in the app writes library files in place."""
    run = current()
    _place(src, dest, link=run.move or getattr(settings, 'PHOTOS_INGEST_HARDLINK', False))
    if run.move:
        run.placed.append((src, dest))


def _place(src, dest, link):
    if link:
        try:
            os.link(src, dest, follow_symlinks=False)  # a symlink would be linked itself, not its target: checked
        except OSError:
            pass  # different filesystem: copy
        else:
            if stat.S_ISREG(os.lstat(dest).st_mode):
                return
            os.remove(dest)
            raise OSError(f"{src} is not a regular file")
    with open_regular(src) as fin:
        st = os.fstat(fin.fileno())
        # Outside the try: when dest exists by now (another run's photo: the lock lets every run through while the
        # cache is down) this raises, and that file isn't ours to remove.
        fout = open(dest, "xb")
        try:
            with fout:
                shutil.copyfileobj(fin, fout, CHUNK)
            os.utime(dest, ns=(st.st_atime_ns, st.st_mtime_ns))
            os.chmod(dest, stat.S_IMODE(st.st_mode))
        except BaseException:
            if os.path.isfile(dest):
                os.remove(dest)  # a half copy would pass for a different photo of that name next time
            raise


def let_go(placed):
    """A move, after one file's import went through: delete each source whose library file (a hard link to it, or a
    copy) is there and holds the same bytes. Anything else, or an error, leaves the source where it is."""
    for src, dest in placed:
        try:
            if os.path.lexists(src) and same_content(src, dest):
                os.remove(src)
                print(f"  -> Moved: {os.path.basename(src)} is no longer where it came from.")
        except OSError:
            logger.warning("Kept %s: its library copy couldn't be checked", src)
    placed.clear()


def numbered(filename, n, room):
    """filename, or for n > 1 its numbered variant: IMG_1234.JPG, IMG_1234_2.JPG... (RAW pairing reads past _2 to
    _9), shortened before the extension to fit in `room` characters (the filepath column)."""
    stem, ext = os.path.splitext(filename)
    suffix = f"_{n}" if n > 1 else ""
    return stem[:max(1, room - len(suffix) - len(ext))] + suffix + ext


def library_slot(src, library, family, folder, filename):
    """Where the file `src` goes in `library`, in `folder` (relative to the library: "2024/5/" or ""):
    ("new", relative path) at the first free name (filename, filename_2, ...); ("in library", path) when the file
    at one of those names has the same bytes; ("unknown", path) when a photo of the library family has one of those
    names but its file can't be read to compare (disk offline, file gone): src is left alone then."""
    room = Photo._meta.get_field("filepath").max_length - len(folder)
    for n in itertools.count(1):
        relpath = folder + numbered(filename, n, room)
        holders = {p.library.path + relpath
                   for p in Photo.all_kinds.filter(library__in=family, filepath=relpath).select_related("library")}
        if os.path.lexists(library.path + relpath):
            holders.add(library.path + relpath)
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


def date_folder(library, dt):
    """Where in a library a file taken at dt goes: its year and month folder, or the top when it isn't split."""
    return f"{dt.year}/{dt.month}/" if library.split else ""


# ---------------------------------------------------------------- what stays in Ingest

KEEP_KINDS = ("photo", "video", "raw")


def kind_of(path):
    """"raw", "video" or "photo": which of a library's keep_*_days applies to this file."""
    ext = _extension(path)
    return "raw" if ext in RAW_EXTENSIONS else "video" if ext in VIDEO_EXTENSIONS else "photo"


def keep_days(library, kind):
    """Days a `kind` file stays in `library`'s Ingest once the library holds it: the library's own, else the server's."""
    own = getattr(library, f"keep_{kind}s_days" if kind != "raw" else "keep_raw_days")
    return own if own is not None else settings.PHOTOS_INGEST_KEEP_DAYS[kind]


def drop_if_old(path, st, why, days):
    """A source the library holds already (same bytes: library_slot), as this run treats one (Run.held). In an Ingest
    folder it goes once it has been there `days` days (keep_days), counted from when it arrived (the later of its
    modification and change times), not from when it was taken: a camera whose clock is years behind would have its
    files go at their first ingest. Deleting a proven copy loses nothing either way; the wait only keeps recent files
    in Ingest (a phone's sync folder) a while."""
    held = current().held
    if held == "leave":
        print(f"  -> {why}. Leaving it where it is.")
        return
    age = datetime.datetime.now() - datetime.datetime.fromtimestamp(max(st.st_mtime, st.st_ctime))
    if held == "drop" or age.days >= days:
        print(f"  -> {why}{'' if held == 'drop' else f', and has been in Ingest over {days} days'}. Deleting it.")
        with contextlib.suppress(OSError):
            os.remove(path)
    else:
        print(f"  -> {why}. Skipping (retaining in Ingest).")


def arrived_after(st, when):
    """Whether a file (its os.stat_result) was put where it is after `when`: its change time, which a copy or a sync
    app keeping the original's dates doesn't set back."""
    return st.st_ctime > when.timestamp()


# ---------------------------------------------------------------- importing one file

def added_again(photo, st):
    """A file whose photo the library holds: when that's in Trash and someone added the file again since (uploaded or
    named it, or it arrived in Ingest after the photo was deleted), the photo is restored and returned, as if new.
    None otherwise: a copy that was in Ingest all along doesn't undo a deletion."""
    if photo is None or photo.trashed_at is None:
        return None
    if current().held == "keep" and not arrived_after(st, photo.trashed_at):
        return None
    from apps.photos import trash
    trash.restore([photo])
    print(f"  -> {photo.filepath} was in Trash, and was added again. Restored it.")
    return photo


def _holder(library, path):
    """The photo whose file is the library's `path`, or the one in Trash that has it next to it (RAW, clip)."""
    rel, photos = path.removeprefix(library.path), Photo.all_kinds.filter(library=library)
    return (photos.filter(filepath=rel).first()
            or photos.filter(Q(raw_filepath=rel) | Q(live_filepath=rel), trashed_at__isnull=False).first())


def import_file(library, user, family, path, st, dt=None):
    """Put the file `path` in `library`, in the folder of its date (date_folder): `dt` (naive local wall time), else
    what the file says. A new Photo with its details and thumbnail, or None when the library holds it already (then
    the source is treated as the run says: drop_if_old) or can't be compared. One restored from Trash is as good as
    new (added_again). Raises broken.Broken for a file that can't be opened."""
    dt = dt or _extract_date_taken(path)
    name = os.path.basename(path)
    state, where = library_slot(path, library, family, date_folder(library, dt), name)
    if state == "in library":
        restored = added_again(_holder(library, where), st)
        drop_if_old(path, st, f"File {name} is already ingested (as {where})", keep_days(library, kind_of(path)))
        return restored
    if state == "unknown":
        print(f"  -> File {name}: {where} has its name but can't be read to compare. Retaining it.")
        return None

    from apps.photos import live
    stills = live.stills_of(library, path)
    if stills:
        done, restored = import_clip(library, family, path, st, stills)
        if done:
            return restored
    broken.refuse(path)

    dest = library.path + where
    print(f"  -> Ingesting new file: {name} -> {dest}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    place(path, dest)
    # EXIF/filename dates are local wall time: store them as such, explicitly.
    video = _extension(name) in VIDEO_EXTENSIONS
    p = None if video else _lone_raw_of(path, library, dt)
    if p:  # its RAW came first: the same photo from now on, in its albums and with its place, shown by this file
        p.raw_filepath, p.filepath, p.date_taken = p.filepath, where, timezone.make_aware(dt)
    else:
        p = Photo(owner=user, library=library, filepath=where, video=video, date_taken=timezone.make_aware(dt))
    p.caption = p.caption or captions.read(path)  # from Ingest, where its sidecar is
    try:
        p.save()
    except Exception:
        os.remove(dest)  # a library file without its photo would pass for imported at the next ingest
        raise
    # Each step on its own: a photo whose details or thumbnail can't be read is still kept and shown.
    for step in (p.update_all_metadata, p.gen_thumbnail, p.regen_hashes, functools.partial(live.settle, p)):
        try:
            step()
        except Exception:
            logger.exception("%s failed for %s; the photo is kept without it",
                             getattr(step, "__name__", "Pairing with its clip"), dest)
    return p


def import_clip(library, family, path, st, stills):
    """A Live Photo's clip whose photo is in the library (`stills`): put next to it. (True, None) when that's done, or
    was before; (True, the photo) when it was in Trash with this clip and is restored (added_again); (False, None) when
    every one of them has another clip already or is in Trash without one, and this is a video like any other."""
    from apps.photos.AI.duplicates import md5_hash
    name, free = os.path.basename(path), None
    for still in stills:
        if still.live_filepath:
            where = library.path + still.live_filepath
            try:
                state = "in library" if same_content(path, where) else "another"
            except OSError:
                state = "unknown"
        elif still.trashed_at:  # the clip would be deleted with it
            continue
        else:
            folder = os.path.dirname(still.filepath)
            state, where = library_slot(path, library, family, f"{folder}/" if folder else "", name)
        if state == "in library":
            restored = added_again(still, st)
            drop_if_old(path, st, f"Clip {name} is already in the library (as {where})", keep_days(library, "video"))
            return True, restored
        if state == "unknown":
            print(f"  -> Clip {name}: {where} has its name but can't be read to compare. Retaining it.")
            return True, None
        if state == "new" and free is None:
            free = still, where
    if free is None:
        return False, None

    still, where = free
    print(f"  -> Clip {name} goes with Photo ID {still.id} ({still.filepath})")
    dest = library.path + where
    place(path, dest)
    try:
        still.live_filepath, still.live_md5 = where, md5_hash(dest)
        still.update_file_sizes()
        still.save_fields(["live_filepath", "live_md5", "size_kb", "size_total_kb"])
    except Exception:
        os.remove(dest)  # as for a photo that can't be saved
        raise
    return True, None


def _base_name(path):
    base = os.path.splitext(os.path.basename(path))[0]
    base = re.sub(r'[\s\-\_]*\(\d+\)$', '', base)
    return re.sub(r'[\s\-\_]+[1-9]$', '', base)


def _lone_raw_of(path, library, dt):
    """The RAW imported as a photo of its own that the photo `path` (taken at `dt`) belongs to, or None: the same name
    but for the extension, and taken within a couple of seconds, as cameras reuse names. Not one in Trash: the photo
    that arrived would be deleted with it."""
    stem = _base_name(path)
    for p in Photo.objects.filter(library=library, raw_filepath=None, filepath__icontains=stem,
                                  date_taken__range=[timezone.make_aware(dt + datetime.timedelta(seconds=s)) for s in (-2, 2)]) \
            .select_related("library"):
        if _extension(p.filepath) in RAW_EXTENSIONS and _base_name(p.filepath).lower() == stem.lower():
            return p
    return None


def import_raw(library, user, family, raw_filepath, st):
    """A RAW file: put next to the photo it goes with (same name, or same YYYYMMDD_HHMMSS, nearest in time). One
    that matches no photo becomes a photo itself, by the preview inside it. With no preview to show it stays where it
    is: it may be the only copy of that picture."""
    raw_dt = _extract_date_taken(raw_filepath)
    raw_base_name = _base_name(raw_filepath)
    raw_match = re.search(r'\d{8}_\d{6,}', raw_base_name)
    search_term = raw_match.group() if raw_match else raw_base_name
    potential = Photo.all_kinds.filter(library__in=family, filepath__icontains=search_term).select_related("library")

    matched_photos = []
    for p in potential:
        if _extension(p.filepath) in RAW_EXTENSIONS:
            continue  # a RAW that is a photo itself: this one isn't its RAW, but the same file again or another picture
        p_base_name = _base_name(p.filepath)
        p_match = re.search(r'\d{8}_\d{6,}', p_base_name)
        if p_base_name.lower() == raw_base_name.lower() or (raw_match and p_match and raw_match.group() == p_match.group()):
            matched_photos.append(p)

    if not matched_photos:
        state, _ = library_slot(raw_filepath, library, family, date_folder(library, raw_dt), os.path.basename(raw_filepath))
        if state == "new" and imaging.raw_preview(raw_filepath) is None:
            print(f"  -> RAW file {raw_base_name} matched no photos and has no preview. Skipping (retaining it).")
            return None
        return import_file(library, user, family, raw_filepath, st, raw_dt)

    naive_raw_date = make_naive(raw_dt)
    chosen_photo = min(matched_photos, key=lambda p: abs(make_naive(p.date_taken) - naive_raw_date) if make_naive(p.date_taken) and naive_raw_date else datetime.timedelta.max)

    folder = os.path.dirname(chosen_photo.filepath)
    state, where = library_slot(raw_filepath, chosen_photo.library, family, f"{folder}/" if folder else "",
                                os.path.basename(raw_filepath))
    if state == "in library":
        restored = added_again(_holder(chosen_photo.library, where), st)
        drop_if_old(raw_filepath, st, f"RAW file {raw_base_name} is already associated (as {where})",
                    keep_days(library, "raw"))
        return restored
    if state == "unknown":
        print(f"  -> RAW file {raw_base_name}: {where} has its name but can't be read to compare. Retaining it.")
        return None
    if chosen_photo.trashed_at:  # it would be deleted with that photo
        print(f"  -> RAW file {raw_base_name} goes with a photo in Trash. Retaining it.")
        return None

    print(f"  -> Associating RAW file {raw_base_name} with Photo ID {chosen_photo.id}")
    dest = chosen_photo.library.path + where
    broken.refuse(raw_filepath)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    place(raw_filepath, dest)

    chosen_photo.raw_filepath = where
    chosen_photo.update_file_sizes()
    chosen_photo.save_fields(["raw_filepath", "size_kb", "size_total_kb"])
    return None


# ---------------------------------------------------------------- a run

def ingest_lock(library_id):
    """The lock an ingest holds on its library. Whatever else places, replaces or moves files in a library takes it
    too (screenshots routed to it, moves between kinds), so an ingest never compares against or
    imports next to a file mid-change. Not waited for: `with ingest_lock(id) as held:`, held false when it's taken."""
    return cache_lock(f"photos:ingest:{library_id}", INGEST_LOCK_SECONDS)


def ingest_batch(library, user, files, lock):
    """Ingest `files` ((path, os.stat_result) pairs) into `library` as `user`, under the library's lock (held by the
    caller, extended after each file): photos and videos first, then RAW files, so a photo and its RAW given together
    pair up. Files ingest doesn't take (accepted) are skipped. Each file on its own: one that fails is logged and
    kept, the others go on. The new photos (screenshots too, in a screenshot library)."""
    normal_files, raw_files = [], []
    for path, st in files:
        if not accepted(path):
            if "\n" in path or "\r" in path:
                logger.warning("Skipped %r: line break in its name", path)
            continue
        (raw_files if _extension(path) in RAW_EXTENSIONS else normal_files).append((path, st))

    family = [library]  # the libraries whose photos' names count as taken (the screenshot router adds its target)
    print(f"Starting ingestion for Library ID {library.id} ({library.name})")
    print(f"Found {len(normal_files)} normal files and {len(raw_files)} RAW files.")

    from apps.photos.screenshots import ingest as screenshots
    if library.kind == SCREENSHOTS:  # dated by name first; screenshots have no RAWs
        steps = ((screenshots.ingest_file, normal_files),)
    else:  # photos; a library that names a screenshot library sends the screenshots among them there
        one = screenshots.Router(library).photo_or_screenshot if library.screenshots_to_id else import_file
        steps = ((one, normal_files), (import_raw, raw_files))
    run = current()
    new_photos = []
    for step, batch in steps:
        for path, st in batch:
            if not lock.extend():
                logger.error("Library %s: the ingest lock expired and was taken by another run; stopping", library.id)
                return new_photos
            run.placed.clear()
            try:
                photo = step(library, user, family, path, st)
            except broken.Broken as why:
                print(f"  -> {os.path.basename(path)} can't come in, and stays where it is. {why}.")
                run.refused.append((path, str(why)))
                continue
            except Exception:  # one bad file mustn't stop the others
                logger.exception("Couldn't ingest %s; carrying on", path)
                continue  # a move keeps the source
            if run.placed:
                let_go(run.placed)
            if photo:
                new_photos.append(photo)
    return new_photos


def _folders():
    """{(device, inode): whether what's in it is a library's own} of every library's folder (True) and its Ingest
    folder (False). By inode, so a link or a second mount of a library is still that library."""
    from apps.photos.indeximg import ingest_folder
    folders = {}
    for location in Library.objects.values_list("path", flat=True):
        for folder, own in ((location, True), (ingest_folder(location), False)):
            with contextlib.suppress(OSError):  # not there (disk offline, no Ingest yet)
                st = os.stat(folder)
                folders[st.st_dev, st.st_ino] = own
    return folders


def _is_own(path, folders):
    """Whether `path` is one of a library's own files, not one waiting in an Ingest folder: the nearest of `folders`
    (_folders) above it decides."""
    folder = os.path.dirname(os.path.realpath(path))
    while True:
        st = os.stat(folder)
        own = folders.get((st.st_dev, st.st_ino))
        if own is not None:
            return own
        if folder == os.path.dirname(folder):
            return False
        folder = os.path.dirname(folder)


def ingest_paths(library, user, paths, run=None, wait=0):
    """Ingest these files (paths on this server) into `library` as `user`, as `run` says (default: copy, as from an
    Ingest folder), taking the library's lock and waiting up to `wait` seconds for a running ingest of it. The new
    photos, or None when the library stayed busy. Paths that aren't regular files (a symlink, a folder) are skipped.
    So is a library's own file, unless the run only reads its sources: it would be found "in the library" as itself
    and deleted, or taken out from under its photo."""
    run = run or Run()
    folders = _folders() if run.move or run.held != "leave" else {}
    files = []
    for path in paths:
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        if folders and _is_own(path, folders):
            print(f"  -> {path} is a library's own file. Leaving it where it is.")
            continue
        files.append((path, st))
    deadline = time.monotonic() + wait
    while True:
        with ingest_lock(library.pk) as lock:
            if lock:
                with running(run):
                    return ingest_batch(library, user, files, lock)
        if time.monotonic() >= deadline:
            return None
        time.sleep(1)
