"""Uploading from the web app: drag photos onto Photos and they go into a library you own or edit, through the same
ingest as everything else (photos/ingest.py).

Each request carries one file as its raw body (not a form), at most MAX_BYTES: anything bigger belongs on the
server's disk (rsync, Syncthing, a card reader) and its Ingest folder. Only photos, videos and RAW files are taken,
by their name, and a file that starts like an archive or a program is refused whatever it's called: nothing here is
ever unpacked. Pillow's own limit (photos/imaging.py) stops an image that would decode to too many pixels.

The bytes are written straight into the library's Ingest folder, `Ingest/Uploads/`, under a hidden name (no ingest
looks at hidden files) and on the library's own disk, then renamed and ingested as a move: imported, the library file
is that same file (a hard link), and the Ingest copy goes. One the library holds already goes at once. One that can't
be imported yet (a RAW with no photo and no preview inside, a library being ingested right now) stays in Ingest/Uploads,
where the next ingest picks it up; so does one that can't be opened (photos/broken.py), which the answer says."""

import datetime
import os
import uuid

from . import broken
from .indeximg import ingest_folder
from .ingest import CHUNK, Run, accepted, ingest_paths, numbered

MAX_BYTES = 1024 ** 3
UPLOADS = "Uploads"  # inside the library's Ingest folder
FLOOR_BYTES = 1024 ** 3  # an upload never leaves the library's disk with less free space than this
WAIT_SECONDS = 20  # how long an upload waits for a running ingest of its library
# First bytes of archives and programs: refused, whatever the file is called.
REFUSED_STARTS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08", b"\x1f\x8b", b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07",
                  b"BZh", b"\xfd7zXZ\x00", b"\x28\xb5\x2f\xfd", b"MZ", b"\x7fELF", b"#!", b"\xca\xfe\xba\xbe",
                  b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"%PDF", b"<")


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def clean_name(name):
    """The file name an upload is stored under, from the name the browser sent: its last part, which must be a photo,
    video or RAW file's name and not hidden. Raises Refused."""
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or name.startswith(".") or "\0" in name or len(name.encode()) > 200:
        raise Refused(400, "That file name can't be used")
    if not accepted(name):
        raise Refused(415, f"{name} isn't a photo, video or RAW file Photos takes")
    return name


def _receive(stream, part, length):
    """Write the request body to `part`, at most MAX_BYTES; check its first bytes. Raises Refused."""
    written, head = 0, b""
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "wb") as out:
        while True:
            chunk = stream.read(CHUNK)
            if not chunk:
                break
            if not written:
                head = chunk[:16]
                if head.startswith(REFUSED_STARTS):
                    raise Refused(415, "That file is an archive or a program, not a photo")
            written += len(chunk)
            if written > MAX_BYTES:
                raise Refused(413, "Files over 1 GB go on the server's disk: copy them into the library's Ingest folder")
            out.write(chunk)
    if not written:
        raise Refused(400, "The file is empty")
    if length is not None and written != length:
        raise Refused(400, "The upload was cut short")


def _settle(part, folder, name):
    """Give the received file its name in Ingest/Uploads (numbered if that name is taken there), atomically."""
    for n in range(1, 1000):
        final = os.path.join(folder, numbered(name, n, 200))
        try:
            os.link(part, final)
        except FileExistsError:
            continue
        os.remove(part)
        return final
    raise Refused(409, "Too many files of that name are waiting in Ingest/Uploads")


def target(user, library_id):
    """The library (either kind) `user` may upload into: one they own or edit. Raises Refused."""
    from .models import LibraryMember
    sub = LibraryMember.all_kinds.filter(user=user, library_id=library_id).select_related("library").first()
    if sub is None:
        raise Refused(404, "No such library")
    if not sub.can_edit:
        raise Refused(403, "Only the library's owners and editors can add to it")
    return sub.library


def upload(library, user, stream, name, length=None, modified=None):
    """Store one uploaded file in `library` (which `user` owns or edits) and ingest it. `modified`: the file's own
    modification time (the browser knows it), so a photo with no date inside is dated as on the device rather than by
    the upload. Returns (status, photo or None, message); raises Refused."""
    name = clean_name(name)
    if length is not None and length > MAX_BYTES:
        raise Refused(413, "Files over 1 GB go on the server's disk: copy them into the library's Ingest folder")
    folder = os.path.join(ingest_folder(library.path), UPLOADS)
    os.makedirs(folder, exist_ok=True)
    try:
        free = os.statvfs(folder)
        if free.f_bavail * free.f_frsize < (length or MAX_BYTES) + FLOOR_BYTES:
            raise Refused(507, "The library's disk is nearly full")
    except OSError:
        raise Refused(503, "The library's folder can't be reached") from None

    part = os.path.join(folder, f".part-{uuid.uuid4().hex}")
    try:
        _receive(stream, part, length)
        if modified is not None:
            os.utime(part, (modified.timestamp(), modified.timestamp()))
        final = _settle(part, folder, name)
    finally:
        if os.path.lexists(part):
            os.remove(part)

    run = Run(move=True, held="drop")
    new = ingest_paths(library, user, [final], run, wait=WAIT_SECONDS)
    if new is None:
        return "waiting", None, f"{library.name} is being ingested; {name} waits in its Ingest folder for the next one"
    if run.refused:
        broken.record(library, ingest_folder(library.path), run.refused, replace=False)
        why = run.refused[0][1]
        return "broken", None, f"{name} can't be opened, and stays in {library.name}'s Ingest folder. {why}."
    if new:
        return "new", new[0], f"{name} is in {library.name}"
    if not os.path.lexists(final):
        return "in", None, f"{name} is in {library.name} (it was there already, is a Live Photo's clip, or went to its screenshots)"
    return "waiting", None, f"{name} waits in {library.name}'s Ingest folder (a RAW with no preview inside waits for its photo)"


def modified_from(ms):
    """A browser's lastModified (milliseconds since 1970) as a datetime, or None when missing or implausible."""
    try:
        when = datetime.datetime.fromtimestamp(int(ms) / 1000)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return when if datetime.datetime(1970, 1, 2) < when < datetime.datetime.now() + datetime.timedelta(days=2) else None
