"""Photos that move: an iPhone's Live Photo and its clip as one item, and Google's and Samsung's motion photos.

A Live Photo is two files, a still (IMG_7001.HEIC) and a clip of about three seconds (IMG_7001.MOV), and iPhones write
the same identifier in both: Apple's MakerNotes tag 0x0011 in the still, the QuickTime key content.identifier in the
clip. The clip is kept next to its photo as a RAW is (Photo.live_filepath) and never is an item of its own, whichever of
the two arrives first, in one ingest or months apart (ingest.import_file, `settle`). An edited photo exported next to
its original (IMG_E7001.JPG) can carry the same identifier, so an edited still only takes the edited clip.

A motion photo is one file with an MP4 at its end. Where it starts is worked out once, at import (`motion`), and the
clip is read out of the photo each time it is played (`clip`, at /photo_clip/<signature>/<path>?start=&size=): nothing
is cut out to disk.

Libraries from before this are put right by `join_library` (`manage.py join_live_photos`, Settings › Maintenance).
Nothing here deletes, moves or changes a file."""

import contextlib
import os
import re
import struct

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.db import transaction
from django.http import Http404, HttpResponse
from django.utils._os import safe_join
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_safe

from apps.photos import imaging, signed
from apps.photos.ingest import ingest_lock, open_regular
from apps.photos.models import Album, AlbumPhoto, Favourite, Photo

MAKER_NOTE = 0x927C
APPLE_CONTENT_ID = 0x0011
QUICKTIME_CONTENT_ID = b"com.apple.quicktime.content.identifier"
SAMSUNG_VIDEO = 0x0A30  # the block of a Samsung trailer that holds the clip, named MotionPhoto_Data


# ---------------------------------------------------------------- what the files say

def _boxes(f, start, end):
    """(type, start, end) of the contents of each MP4/MOV/HEIF box between start and end."""
    while start + 8 <= end:
        f.seek(start)
        size, kind = struct.unpack(">I4s", f.read(8))
        inside = start + 8
        if size == 1:
            size, inside = struct.unpack(">Q", f.read(8))[0], start + 16
        elif size == 0:  # to the end
            size = end - start
        if size < inside - start or start + size > end:
            return
        yield kind, inside, start + size
        start += size


def _box(f, kind, start, end):
    return next(((a, b) for k, a, b in _boxes(f, start, end) if k == kind), None)


def clip_id(path):
    """The Live Photo identifier in a .MOV (moov/meta: a list of key names, and values by their number), or None."""
    with open_regular(path) as f, contextlib.suppress(struct.error):
        moov = _box(f, b"moov", 0, os.fstat(f.fileno()).st_size)
        meta = moov and _box(f, b"meta", *moov)
        if moov and not meta:  # copied by ffmpeg: one level down, and as MP4 writes it, after a version
            user = _box(f, b"udta", *moov)
            meta = user and _box(f, b"meta", *user)
            meta = meta and (meta[0] + 4, meta[1])
        keys, values = (meta and _box(f, kind, *meta) for kind in (b"keys", b"ilst"))
        if not (keys and values):
            return None
        f.seek(keys[0])
        names = f.read(keys[1] - keys[0])
        at = 8  # after its version and count
        for n in range(1, struct.unpack(">I", names[4:8])[0] + 1):
            size = struct.unpack(">I", names[at:at + 4])[0]
            if names[at + 8:at + size] == QUICKTIME_CONTENT_ID:
                value = _box(f, struct.pack(">I", n), *values)
                data = value and _box(f, b"data", *value)
                if not data:
                    return None
                f.seek(data[0] + 8)  # after its type and language
                return _text(f.read(min(data[1] - data[0] - 8, 200)))
            at += max(size, 8)
    return None


def _text(raw):
    """An identifier as text, or None when it isn't one that fits the column."""
    text = raw.split(b"\0")[0].decode("ascii", "replace").strip()
    return text if text.isprintable() and 0 < len(text) <= Photo._meta.get_field("content_id").max_length else None


def _maker_id(note):
    """The identifier in Apple's MakerNotes ("Apple iOS", then a list of tags whose offsets count from the notes'
    start), or None."""
    if not isinstance(note, bytes) or not note.startswith(b"Apple iOS\0"):
        return None
    order = "<" if note[12:14] == b"II" else ">"
    with contextlib.suppress(struct.error):
        for n in range(struct.unpack_from(order + "H", note, 14)[0]):
            tag, _, size, offset = struct.unpack_from(order + "HHII", note, 16 + 12 * n)
            if tag == APPLE_CONTENT_ID:
                return _text(note[offset:offset + size])
    return None


def _xmp_clip(xmp, size):
    """(start, length) of the clip by Google's XMP: the newer list of the file's parts, in order, each with its length
    (the clip's is MotionPhoto), or the older distance from the end of the file."""
    def value(name, text):
        found = re.search(name + rb"""(?:\s*=\s*["']|>)\s*(\w+)""", text)
        return found and found[1]

    after = length = 0
    for part in re.split(rb"<rdf:li\b", xmp)[1:]:
        part_length = int(value(rb"Item:Length", part) or 0)
        if value(rb"Item:Semantic", part) == b"MotionPhoto":
            after, length = 0, part_length
        after += part_length
    if not length:
        offset = value(rb"Camera:MicroVideoOffset", xmp)
        after = length = int(offset) if offset and offset.isdigit() else 0
    return (size - after, length) if length else None


def _samsung_clip(f, size):
    """(start, length) of the clip by Samsung's trailer: blocks of data, then a list (SEFH ... SEFT) saying how far
    before it each starts."""
    f.seek(max(0, size - 8))
    length, mark = struct.unpack("<I4s", f.read(8))
    at = size - 8 - length
    if mark != b"SEFT" or not 12 <= length < 0x10000 or at < 0:
        return None
    f.seek(at)
    listed = f.read(length)
    if listed[:4] != b"SEFH":
        return None
    for n in range(min(struct.unpack_from("<I", listed, 8)[0], (length - 12) // 12)):
        kind, back, block = struct.unpack_from("<HII", listed, 14 + 12 * n)
        if kind == SAMSUNG_VIDEO and 8 <= block <= back <= at:
            f.seek(at - back + 4)
            head = 8 + struct.unpack("<I", f.read(4))[0]  # then its name, then the clip
            return at - back + head, block - head
    return None


def motion(f, xmp):
    """(start, length) of the MP4 inside a photo's file, or None. Whatever said so, an MP4 has to be there: editors
    drop the clip and keep the XMP."""
    size = f.seek(0, os.SEEK_END)
    if size < 16:
        return None
    heif = _box(f, b"mpvd", 0, size)  # HEIF keeps it in a box of its own
    for found in (heif and (heif[0], heif[1] - heif[0]), _samsung_clip(f, size), _xmp_clip(xmp, size)):
        if found and found[0] > 0 and found[1] > 8 and sum(found) <= size:
            f.seek(found[0] + 4)
            if f.read(4) == b"ftyp":
                return found
    return None


def read(path, video):
    """{field: value} of what a photo's or clip's file says about the other half, or the clip inside it."""
    if video:
        return {"content_id": clip_id(path) if is_mov(path) else None}
    with imaging.open_image(path) as img:
        note = img.getexif().get_ifd(imaging.ExifTags.IFD.Exif).get(MAKER_NOTE)
        xmp = img.info.get("xmp") or b""
    with open_regular(path) as f:
        start, size = motion(f, xmp if isinstance(xmp, bytes) else xmp.encode()) or (None, None)
    return {"content_id": _maker_id(note), "motion_start": start, "motion_size": size}


def is_mov(path):
    return path.lower().endswith(".mov")


# ---------------------------------------------------------------- pairing

def edited(path):
    """Whether this is an iPhone's edited version (IMG_E7001.JPG, exported next to IMG_7001.HEIC)."""
    return bool(re.match(r"IMG_E\d", os.path.basename(path)))


def _others(library, content_id, path, video, photos=Photo.objects):
    """The library's items (stills, or with `video` clips on their own) that are the other half of `path`."""
    if not content_id:
        return []
    rows = photos.filter(library=library, content_id=content_id, video=video).select_related("library")
    return [p for p in rows.order_by("date_taken", "id") if edited(p.filepath) == edited(path)]


def stills_of(library, path):
    """The photos in the library, or in its Trash, that the .MOV `path` is the clip of (more than one when a photo was
    exported twice)."""
    return _others(library, clip_id(path), path, video=False, photos=Photo.all_kinds) if is_mov(path) else []


def settle(photo):
    """After a photo or video is imported: note what its file says, and when a photo's clip came first, make it the
    photo's."""
    fields = read(photo.get_filepath(), photo.video)
    for name, value in fields.items():
        setattr(photo, name, value)
    photo.save_fields(list(fields))
    if not photo.video:
        for clip_row in _others(photo.library, photo.content_id, photo.filepath, video=True)[:1]:
            join(photo, clip_row)


def join(photo, clip_row):
    """The video `clip_row` becomes `photo`'s clip: its file stays where it is and its row goes, with the photo taking
    its place in albums and favourites, and its caption unless it has one. Hidden if either was."""
    from apps.photos import people
    with transaction.atomic():
        photo.live_filepath, photo.live_md5 = clip_row.filepath, clip_row.md5_hash
        photo.hidden = photo.hidden or clip_row.hidden
        photo.caption = photo.caption or clip_row.caption or photo.caption  # '' and None differ
        photo.update_file_sizes()
        photo.save_fields(["live_filepath", "live_md5", "hidden", "caption", "size_kb", "size_total_kb"])
        there = list(AlbumPhoto.objects.filter(photo=photo).values_list("album_id", flat=True))
        AlbumPhoto.objects.filter(photo=clip_row).exclude(album__in=there).update(photo=photo)
        hearts = Favourite.objects.filter(photo=photo).values_list("user_id", flat=True)
        Favourite.objects.filter(photo=clip_row).exclude(user__in=list(hearts)).update(photo=photo)
        Album.objects.filter(cover_photo=clip_row).update(cover_photo=photo)
        people.leave(clip_row)
        thumbnail = clip_row.get_thumb_filepath()
        clip_row.delete()
    with contextlib.suppress(OSError):
        os.remove(thumbnail)


def join_library(library, dry_run, say):
    """Read every photo and clip of a library imported before this and join the pairs. {what: how many}. A pair whose
    clip alone is hidden is left as it is: joining would hide the photo too."""
    found = dict.fromkeys(("joined", "motion", "hidden", "unreadable", "busy"), 0)
    stills, clips, changed = {}, [], []
    fields = ["content_id", "motion_start", "motion_size"]
    rows = Photo.objects.filter(library=library).select_related("library").order_by("date_taken", "id") \
        .only("filepath", "video", "live_filepath", *fields, "library__path")

    def save():
        if not dry_run:
            Photo.objects.bulk_update(changed, fields)
        changed.clear()

    for p in rows.iterator(chunk_size=500):
        if p.live_filepath or (p.video and not is_mov(p.filepath)):
            continue
        try:
            says = read(p.get_filepath(), p.video)
        except Exception:  # offline, gone, or no picture: left as it is
            found["unreadable"] += 1
            continue
        found["motion"] += bool(says.get("motion_size"))
        if any(getattr(p, name) != value for name, value in says.items()):
            for name, value in says.items():
                setattr(p, name, value)
            changed.append(p)
            if len(changed) == 500:
                save()
        if p.content_id:
            key = p.content_id, edited(p.filepath)
            if p.video:
                clips.append((key, p.pk))
            else:
                stills.setdefault(key, p.pk)
    save()

    with ingest_lock(library.pk) as lock:  # so no ingest is pairing the same files
        if not lock:
            found["busy"] = 1
            return found
        for key, clip_pk in clips:
            pair = Photo.objects.select_related("library").in_bulk([stills.get(key), clip_pk])
            still, clip_row = pair.get(stills.get(key)), pair.get(clip_pk)
            if not (still and clip_row) or still.live_filepath:
                continue
            if clip_row.hidden and not still.hidden:
                found["hidden"] += 1
                continue
            say(f"{still.filepath} + {clip_row.filepath}")
            found["joined"] += 1
            del stills[key]  # one clip a photo
            if not dry_run:
                join(still, clip_row)
                lock.extend()
    return found


# ---------------------------------------------------------------- playing a motion photo's clip

@require_safe
def clip(request, signature, path):
    """The MP4 inside a motion photo, at the start and size its signed URL gives (signed.live_url), whole or the part
    asked for: Safari plays only what it can ask for in parts, and nginx can't serve a file from its middle."""
    if not signed.verify(signature, path, request.META.get("QUERY_STRING", "")):
        raise Http404("bad signature")
    try:
        start, size = int(request.GET["start"]), int(request.GET["size"])
        first, last = 0, size - 1
        asked = re.fullmatch(r"bytes=(\d+)-(\d*)", request.headers.get("Range", ""))
        if asked and int(asked[1]) < size:
            first, last = int(asked[1]), min(int(asked[2] or last), last)
        with open(safe_join(settings.PHOTOS_ROOT, path), "rb") as f:
            f.seek(start + first)
            response = HttpResponse(f.read(max(0, last - first + 1)), content_type="video/mp4")
    except (KeyError, ValueError, OSError, SuspiciousFileOperation):
        raise Http404("no clip there") from None
    if asked:
        response.status_code = 206
        response["Content-Range"] = f"bytes {first}-{last}/{size}"
    response["Accept-Ranges"] = "bytes"
    response["Content-Encoding"] = "identity"  # never gzipped on the way out: a part must stay the part it says
    response["Content-Disposition"] = content_disposition_header(False, os.path.splitext(os.path.basename(path))[0] + ".mp4")
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response
