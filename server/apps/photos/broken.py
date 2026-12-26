"""Files that arrive in Ingest but can't be shown: empty, not a photo at all, or cut off (a copy that never finished).

`refuse` is asked about each new file just before it is placed in a library (ingest.import_file). One that can't be
opened, or shows less than MIN_SHOWN of its picture, stays where it is and is listed with the reason, in plain words,
for the library's owners and editors (Library.refused, Photos › Libraries); each ingest looks at it again, so one that
finishes copying comes in. A photo that is cut off but shows more than that comes in like any other, with a thumbnail
of what is there (imaging.load). Nothing here deletes or changes a file."""

import os

from PIL import Image, ImageChops

from apps.photos import imaging
from apps.photos.photofile import PHOTO_EXTENSIONS, VIDEO_EXTENSIONS, _extension, read_exiftool

MIN_SHOWN = 0.25  # of a cut-off photo's height
LISTED = 500  # a library's list is no longer than this (a whole card of broken files is one problem, not 5,000)
# How a complete file ends (a motion photo has its clip after this: looked for in full only when it isn't there).
ENDS = {"JPEG": b"\xff\xd9", "MPO": b"\xff\xd9", "PNG": b"IEND"}
STARTS = (b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"RIFF", b"II*\0", b"MM\0*")


class Broken(Exception):
    """This file can't come in; its text says why."""


def refuse(path):
    """Raise Broken for a file that can't be shown. An error of the disk itself is raised as it is: that says nothing
    about the file."""
    if not os.path.getsize(path):
        raise Broken("The file is empty")
    ext = _extension(path)
    if ext in PHOTO_EXTENSIONS:
        _refuse_photo(path)
    elif ext in VIDEO_EXTENSIONS:
        _refuse_video(path)


def _refuse_photo(path):
    with open(path, "rb") as f:
        head = f.read(12)
        f.seek(max(0, os.path.getsize(path) - 4096))
        tail = f.read()
    heif = head[4:8] == b"ftyp"
    if heif and "HEIF" not in Image.OPEN:  # pi-heif isn't installed: the photo may be fine
        return
    try:
        with imaging.open_image(path) as img:
            if img.format != "TIFF" and ENDS.get(img.format, b"") in tail:  # a TIFF can start with its list, then be cut
                return
            img.draft(None, (500, 500))
            if imaging.load(img):
                return
            shown = _shown(img.convert("RGB"))
    except Image.DecompressionBombError:  # too big to decode here, not broken
        return
    except (OSError, SyntaxError, ValueError, EOFError) as exc:  # what Pillow raises for a file it can't read
        if getattr(exc, "errno", None):
            raise
        raise Broken("It is damaged or cut off, and none of it can be shown" if heif or head.startswith(STARTS)
                     else "It isn't a photo, whatever its name says") from None
    if shown < MIN_SHOWN:
        raise Broken(f"It is cut off: only the top {max(1, round(shown * 100))}% of the picture is there")


def _shown(img):
    """How much of a cut-off picture's height is there: the rest is all one colour, down to its last corner."""
    rest = Image.new("RGB", img.size, img.getpixel((img.width - 1, img.height - 1)))
    box = ImageChops.difference(img, rest).getbbox()
    return box[3] / img.height if box else 0


def _refuse_video(path):
    """A video neither OpenCV nor exiftool finds a picture in: one only the first can't open may be an odd format."""
    import cv2
    video = cv2.VideoCapture(path)
    opened = video.isOpened()
    video.release()
    if opened:
        return
    says = read_exiftool(path)
    if says is not None and "Composite:ImageSize" not in says:
        raise Broken("It isn't a video that can be played: it is damaged, cut off or something else")


def waiting(library, folder):
    """The files of `library.refused` still in its Ingest `folder`."""
    return [f for f in library.refused if os.path.lexists(os.path.join(folder, f["name"]))]


def record(library, folder, refused, replace):
    """Note the files an ingest refused ((path, why) pairs) as `library`'s: instead of the list before, after a run
    over its whole Ingest `folder` (`replace`), else added to it."""
    new = [{"name": os.path.relpath(path, folder), "why": why} for path, why in refused]
    names = {f["name"] for f in new}
    if not replace:
        library.refresh_from_db(fields=["refused"])
        new = [f for f in waiting(library, folder) if f["name"] not in names] + new
    if library.refused != new[:LISTED]:
        library.refused = new[:LISTED]
        library.save(update_fields=["refused"])
