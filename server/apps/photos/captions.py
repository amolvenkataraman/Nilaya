"""A photo's caption, as its file carries it: from an .xmp sidecar next to it, else its own XMP, IPTC or EXIF
description. Files are only read, never written.

Read once per photo: on import (ingest.import_file), or by Settings › Maintenance for the photos imported before
(`read_missing`). Photo.caption is null until then and text or "" after, so a caption someone wrote, or cleared, is
never replaced by the file's.

Star ratings in files aren't read: they're one person's, and favourites (favourites.py) are each person's own."""

import logging
import os
import re
from xml.etree import ElementTree

from PIL import IptcImagePlugin

from nilaya.sdk.text import plain

from . import imaging
from .models import Photo
from .photofile import VIDEO_EXTENSIONS, _extension

logger = logging.getLogger(__name__)

MAX = 2000  # characters kept
SIDECAR_BYTES = 4 * 1024 * 1024
DC = "{http://purl.org/dc/elements/1.1/}"
RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"

# What cameras and apps write there on their own, in lower case.
JUNK = {
    "olympus digital camera", "olympus camera", "sony dsc", "minolta digital camera", "konica minolta digital camera",
    "samsung camera pictures", "samsung digital camera", "kodak digital still camera", "jpeg digital camera",
    "digital still camera", "digital camera", "exif_jpeg_picture", "applemark", "default", "untitled", "camera",
    "edf", "cof", "hdr", "rhdr", "ptr", "sdr", "dav", "mde",  # Huawei's shooting modes
}
# "DCIM\100MEDIA\DJI_0001.JPG" (drones, action cameras), "filter: 0; jpegRotation: 0; ..." (some Android phones), JSON.
JUNK_START = re.compile(r"dcim[\\/]|filter: ?\d|\{", re.IGNORECASE)


def _is_junk(text, path):
    words = " ".join(text.split()).lower()
    name = os.path.basename(path).lower()
    return words in JUNK or words in (name, os.path.splitext(name)[0]) or bool(JUNK_START.match(words))


def _decoded(raw):
    """Text stored without saying how: UTF-8 when it reads as that, else Latin-1. Pillow gives EXIF text as Latin-1."""
    raw = raw.encode("latin-1", "replace") if isinstance(raw, str) else raw
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _from_xmp(xmp):
    """dc:description of an XMP packet or sidecar: its default language, else its first."""
    if not xmp or b"<!DOCTYPE" in xmp:  # XMP has none: entities in one could expand without end
        return ""
    try:
        lines = ElementTree.fromstring(xmp.strip(b"\0 \r\n\t")).findall(f".//{DC}description/{RDF}Alt/{RDF}li")
    except (ElementTree.ParseError, LookupError, ValueError):  # not XML, or in an encoding Python doesn't have
        return ""
    lines.sort(key=lambda li: li.get("{http://www.w3.org/XML/1998/namespace}lang") != "x-default")
    return next((li.text for li in lines if li.text), "")


def _from_sidecar(path):
    """The sidecar's: IMG_1.JPG.xmp (darktable, digiKam) or IMG_1.xmp (Adobe)."""
    from .ingest import open_regular
    for sidecar in (f"{path}.xmp", f"{os.path.splitext(path)[0]}.xmp"):
        try:
            with open_regular(sidecar) as f:
                return _from_xmp(f.read(SIDECAR_BYTES))
        except OSError:
            continue
    return ""


def _found(path):
    """The descriptions a file has, best first."""
    yield _from_sidecar(path)
    if _extension(path) in VIDEO_EXTENSIONS:
        return
    try:
        with imaging.open_image(path) as img:  # reads the headers only
            yield _from_xmp(img.info.get("xmp"))
            iptc = (IptcImagePlugin.getiptcinfo(img) or {}).get((2, 120)) or b""
            yield _decoded(iptc[0] if isinstance(iptc, list) else iptc)
            description = img.getexif().get(0x010E)
            yield _decoded(description) if isinstance(description, (str, bytes)) else ""
    except Exception as exc:  # a damaged file: no caption
        logger.info("No caption read from %s: %s", path, exc)


def read(path):
    """The caption a file carries, "" for none, or None when the file isn't there (a disk that's offline)."""
    if not os.path.isfile(path):
        return None
    for text in _found(path):
        text = plain(text, MAX)
        if text and not _is_junk(text, path):
            return text
    return ""


def read_missing(progress=None, chunk=500):
    """Read the caption of every photo whose file wasn't looked at yet, a chunk at a time, so a run that stops goes on
    where it was. progress(done, total) is called after each chunk. Returns {total, found, missing}: missing files stay
    unread, for the next run."""
    unread = Photo.objects.filter(caption__isnull=True)
    ids = list(unread.order_by("library_id", "filepath").values_list("id", flat=True))  # as they lie on the disk
    found = missing = 0
    for start in range(0, len(ids), chunk):
        photos = Photo.objects.filter(id__in=ids[start:start + chunk]).select_related("library") \
            .only("id", "filepath", "library__path").order_by("filepath")
        done = []
        for p in photos:
            p.caption = read(p.get_filepath())
            if p.caption is not None:
                done.append(p)
                found += bool(p.caption)
            else:
                missing += 1
        unread.bulk_update(done, ["caption"])  # `unread`: not the ones someone captioned meanwhile
        if progress:
            progress(min(start + chunk, len(ids)), len(ids))
    return {"total": len(ids), "found": found, "missing": missing}
