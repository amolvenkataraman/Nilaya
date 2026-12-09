"""Reading photos of every format Nilaya ingests, HEIF included (iPhones' .heic, Sony and Canon's .hif).

pi-heif teaches Pillow to open HEIF (`register`, run once at start-up: PhotosConfig.ready). It's pillow-heif's
decode-only build: pillow-heif's wheels bundle the x265 encoder, which is GPL. It applies the file's own rotation
as it decodes and resets the EXIF orientation to 1, so `ImageOps.exif_transpose` and the stored width/height
don't turn the picture a second time.

HEIF files have no JPEG-style `_getexif()`, so `exif()` builds the same flat {tag id: value} from Pillow's
standard calls, and `gps()` reads the GPS block the same way (GPSPhoto, used for JPEGs, can't parse HEIF).

Browsers other than Safari can't show HEIF, so the viewer, photo tools and shared albums are given a JPEG made
when asked for: `heif_as_jpeg`, at /photo_view/<signature>/<path>, signed like /photo_cdn/ (photos/signed.py
`view_url`). Nothing is written to disk; the URL changes with the file's path, so browsers cache it for a year,
like the originals. Downloads still get the original file."""

import io
import os

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import Http404, HttpResponse
from django.utils._os import safe_join
from django.views.decorators.http import require_safe
from PIL import ExifTags, Image, ImageOps

HEIF_EXTENSIONS = (".heic", ".heif", ".hif")
# What Pillow may decode for a library file. Image.open goes by the file's content, not its name, so without this
# list a PostScript file renamed .jpg would be handed to Ghostscript (EPS), or to any other decoder Pillow has.
# JPEG covers MPO (JPEGs carrying a second picture: 3D and some phone cameras); WEBP: the thumbnails.
FORMATS = ("JPEG", "PNG", "GIF", "WEBP", "HEIF")
# Pillow refuses pictures over twice its default (about 179 MP) as decompression bombs, which 200 MP phone shots
# and stitched panoramas are. Allow those; still refuse a header claiming billions of pixels (memory).
MAX_PIXELS = 300_000_000


def register():
    from PIL import EpsImagePlugin
    EpsImagePlugin.gs_binary = False  # never run Ghostscript, whichever code opens an image (GPSPhoto, ...)
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS // 2  # Pillow warns above this and refuses above twice it
    try:
        from pi_heif import register_heif_opener
    except ImportError:  # code updated before `pip install -r requirements.txt`: run without HEIF, don't fail
        import logging
        logging.getLogger(__name__).warning("pi-heif isn't installed: HEIF photos (.heic, .hif) can't be read")
        return
    register_heif_opener()


def open_image(path) -> Image.Image:
    """Image.open, for the formats Nilaya keeps (FORMATS) only."""
    Image.init()  # loads Pillow's plugins once: `formats` may only name loaded ones (HEIF is missing without pi-heif)
    return Image.open(path, formats=[f for f in FORMATS if f in Image.OPEN])


def is_heif(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in HEIF_EXTENSIONS


def exif(img: Image.Image) -> dict:
    """{tag id: value} of the main and camera (Exif) blocks, with GPSInfo as its own {tag id: value}: what
    JPEG's `_getexif()` gives, for any format. Empty when the photo carries none."""
    getexif = getattr(img, "_getexif", None)
    if getexif:
        return getexif() or {}
    raw = img.getexif()
    if not raw:
        return {}
    tags = dict(raw)
    tags.update(raw.get_ifd(ExifTags.IFD.Exif))
    gps_ifd = raw.get_ifd(ExifTags.IFD.GPSInfo)
    if gps_ifd:
        tags[ExifTags.Base.GPSInfo] = dict(gps_ifd)
    else:
        tags.pop(ExifTags.Base.GPSInfo, None)  # the bare offset to the block, not the block
    tags.pop(ExifTags.Base.ExifOffset, None)
    return tags


def _degrees(dms, ref):
    d, m, s = (float(x) for x in dms)
    value = d + m / 60 + s / 3600
    return -value if ref in ("S", "W") else value


def gps(img: Image.Image):
    """(latitude, longitude, altitude or None) from the EXIF GPS block, or None when there is none."""
    block = exif(img).get(ExifTags.Base.GPSInfo)
    if not isinstance(block, dict):
        return None
    G = ExifTags.GPS
    try:
        lat = _degrees(block[G.GPSLatitude], block.get(G.GPSLatitudeRef, "N"))
        lon = _degrees(block[G.GPSLongitude], block.get(G.GPSLongitudeRef, "E"))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    alt = block.get(G.GPSAltitude)
    try:
        alt = float(alt) * (-1 if block.get(G.GPSAltitudeRef) in (1, b"\x01") else 1) if alt is not None else None
    except (TypeError, ValueError, ZeroDivisionError):
        alt = None
    return lat, lon, alt


def display_jpeg(path: str, quality: int = 90) -> bytes:
    """A HEIF photo as a full-size JPEG for browsers that can't decode its format: upright, in its own colour
    profile (iPhones shoot in Display P3), without the EXIF (no location or camera details)."""
    with Image.open(path, formats=["HEIF"]) as im:  # only HEIF: a renamed EPS must not reach Ghostscript
        icc = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if im.mode != "RGB":
            im = im.convert("RGB")
        out = io.BytesIO()
        im.save(out, "JPEG", quality=quality, optimize=True, progressive=True, icc_profile=icc)
        return out.getvalue()


@require_safe
def heif_as_jpeg(request, signature, path):
    from . import signed
    if not is_heif(path) or not signed.verify(signature, path, request.META.get("QUERY_STRING", "")):
        raise Http404("bad signature")
    try:
        full = safe_join(settings.PHOTOS_ROOT, path)
    except SuspiciousFileOperation:
        raise Http404("outside the library") from None
    if not os.path.isfile(full):
        raise Http404("no such photo")
    try:
        data = display_jpeg(full)
    except (OSError, ValueError, SyntaxError):  # what Pillow raises for a damaged or truncated file
        raise Http404("can't decode this photo") from None
    response = HttpResponse(data, content_type="image/jpeg")
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response
