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
like the originals. Downloads still get the original file.

JPEG XL is the same story for screenshots too tall for WebP (photos/screenshots/compress.py): Pillow can't read it,
so `open_image` decodes it with imagecodecs (optional), and /photo_view/ gives browsers the file when they show
JPEG XL (Safari) and a PNG of it otherwise (lossless: a screenshot is text), streamed from the top down."""

import io
import os
import struct
import zlib

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.utils._os import safe_join
from django.views.decorators.http import require_safe
from PIL import ExifTags, Image, ImageOps

HEIF_EXTENSIONS = (".heic", ".heif", ".hif")
JXL_EXTENSIONS = (".jxl",)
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
    """Image.open, for the formats Nilaya keeps (FORMATS) only; JPEG XL through imagecodecs."""
    if is_jxl(str(path)):
        return _open_jxl(path)
    Image.init()  # loads Pillow's plugins once: `formats` may only name loaded ones (HEIF is missing without pi-heif)
    return Image.open(path, formats=[f for f in FORMATS if f in Image.OPEN])


def is_heif(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in HEIF_EXTENSIONS


def is_jxl(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in JXL_EXTENSIONS


def needs_view(path: str) -> bool:
    """Whether browsers are shown a copy made on request (/photo_view/) instead of the file itself."""
    return is_heif(path) or is_jxl(path)


def jxl_pixels(path) -> "numpy.ndarray":
    """A JPEG XL file's pixels (rows × columns [× channels]), decoded with imagecodecs (optional)."""
    try:
        import imagecodecs
    except ImportError:
        raise OSError("JPEG XL needs imagecodecs, which isn't installed") from None
    with open(path, "rb") as f:
        return imagecodecs.jpegxl_decode(f.read(), numthreads=1)


def _open_jxl(path) -> Image.Image:
    return Image.fromarray(jxl_pixels(path))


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


PNG_STRIP = 256  # rows per IDAT chunk: the browser draws the top of the capture while the rest is still coming


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def png_strips(pixels):
    """A lossless PNG of 8-bit pixels (rows × columns [× 1-4 channels]), yielded a strip of rows at a time, so
    the response starts at once and the viewer, which opens a tall capture at its top, has something to show
    while the rest is encoded. Every row uses PNG's Up filter (the difference from the row above): flat UI rows
    become zeros, which deflate at its fastest level shrinks well. Pillow can only write a whole file."""
    import numpy
    h, w = pixels.shape[:2]
    channels = 1 if pixels.ndim == 2 else pixels.shape[2]
    colour = {1: 0, 2: 4, 3: 2, 4: 6}[channels]  # grey, grey+alpha, RGB, RGBA
    rows = pixels.reshape(h, w * channels)
    yield b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, colour, 0, 0, 0))
    deflate = zlib.compressobj(1)
    above = numpy.zeros((1, rows.shape[1]), numpy.uint8)
    for top in range(0, h, PNG_STRIP):
        strip = rows[top:top + PNG_STRIP]
        up = strip - numpy.vstack([above, strip[:-1]])  # uint8: wraps mod 256, as the filter wants
        above = strip[-1:]
        filtered = numpy.hstack([numpy.full((len(strip), 1), 2, numpy.uint8), up])  # 2: Up
        yield _png_chunk(b"IDAT", deflate.compress(filtered.tobytes()) + deflate.flush(zlib.Z_SYNC_FLUSH))
    yield _png_chunk(b"IDAT", deflate.flush()) + _png_chunk(b"IEND", b"")


def _jxl_response(request, full):
    """A JPEG XL screenshot for this browser: the file itself when it says it shows JPEG XL (Safari), else a PNG
    streamed from the top (png_strips). Nothing is kept: browsers cache either for a year (Vary: Accept, so a
    shared cache keeps the two apart)."""
    if "image/jxl" in request.META.get("HTTP_ACCEPT", ""):
        response = FileResponse(open(full, "rb"), content_type="image/jxl")
    else:
        pixels = jxl_pixels(full)  # decoded before the response starts, so a bad file is still a 404
        if pixels.dtype != "uint8":  # not what compression writes; Pillow handles other depths
            with open_image(full) as im:
                out = io.BytesIO()
                im.save(out, "PNG", compress_level=1)
            response = HttpResponse(out.getvalue(), content_type="image/png")
        else:
            response = StreamingHttpResponse(png_strips(pixels), content_type="image/png")
    response["Vary"] = "Accept"
    return response


@require_safe
def heif_as_jpeg(request, signature, path):
    """/photo_view/: a HEIF photo as JPEG, or a JPEG XL screenshot as itself or a PNG (_jxl_response)."""
    from . import signed
    if not needs_view(path) or not signed.verify(signature, path, request.META.get("QUERY_STRING", "")):
        raise Http404("bad signature")
    try:
        full = safe_join(settings.PHOTOS_ROOT, path)
    except SuspiciousFileOperation:
        raise Http404("outside the library") from None
    if not os.path.isfile(full):
        raise Http404("no such photo")
    try:
        response = _jxl_response(request, full) if is_jxl(full) else \
            HttpResponse(display_jpeg(full), content_type="image/jpeg")
    except (OSError, ValueError, SyntaxError, RuntimeError):  # Pillow's (and imagecodecs') errors for a bad file
        raise Http404("can't decode this photo") from None
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response
