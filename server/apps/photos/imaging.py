"""Reading photos of every format Nilaya ingests, HEIF included (iPhones' .heic, Sony and Canon's .hif).

pi-heif teaches Pillow to open HEIF (`register`, run once at start-up: PhotosConfig.ready). It's pillow-heif's
decode-only build: pillow-heif's wheels bundle the x265 encoder, which is GPL. It applies the file's own rotation
as it decodes and resets the EXIF orientation to 1, so `ImageOps.exif_transpose` and the stored width/height
don't turn the picture a second time.

HEIF files have no JPEG-style `_getexif()`, so `exif()` builds the same flat {tag id: value} from Pillow's
standard calls, and `gps()` reads the GPS block the same way, for every format.

A RAW file with no photo of its own (a camera set to RAW only) is shown by the JPEG the camera put inside it, which
nearly every camera does: `raw_preview` has exiftool take it out, and `open_image` opens it upright, so the thumbnail,
blur score, objects and faces need to know nothing about RAW. Nothing here develops a RAW file.

Browsers other than Safari can't show HEIF, and none shows TIFF everywhere or RAW, so the viewer, photo tools and
shared albums are given a JPEG made when asked for: `as_jpeg`, at /photo_view/<signature>/<path>, signed like
/photo_cdn/ (photos/signed.py `view_url`). Nothing is written to disk; the URL changes with the file's path, so
browsers cache it for a year, like the originals. Downloads still get the original file."""

import io
import os

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import Http404, HttpResponse
from django.utils._os import safe_join
from django.views.decorators.http import require_safe
from PIL import ExifTags, Image, ImageFile, ImageOps, UnidentifiedImageError

HEIF_EXTENSIONS = (".heic", ".heif", ".hif")
TIFF_EXTENSIONS = (".tif", ".tiff")
RAW_EXTENSIONS = frozenset({"dng", "cr2", "cr3", "nef", "arw", "srw", "orf", "rw2", "raf", "pef", "3fr", "erf", "mef",
                            "mos", "crw", "kdc", "sr2", "x3f", "mrw"})
# What Pillow may decode for a library file. Image.open goes by the file's content, not its name, so without this
# list a PostScript file renamed .jpg would be handed to Ghostscript (EPS), or to any other decoder Pillow has.
# JPEG covers MPO (JPEGs carrying a second picture: 3D and some phone cameras); WEBP: the thumbnails.
FORMATS = ("JPEG", "PNG", "GIF", "WEBP", "HEIF", "AVIF", "TIFF")
# Pillow refuses pictures over twice its default (about 179 MP) as decompression bombs, which 200 MP phone shots
# and stitched panoramas are. Allow those; still refuse a header claiming billions of pixels (memory).
MAX_PIXELS = 300_000_000


def register():
    from PIL import EpsImagePlugin
    EpsImagePlugin.gs_binary = False  # never run Ghostscript, whichever code opens an image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS // 2  # Pillow warns above this and refuses above twice it
    try:
        from pi_heif import register_heif_opener
    except ImportError:  # code updated before `pip install -r requirements.txt`: run without HEIF, don't fail
        import logging
        logging.getLogger(__name__).warning("pi-heif isn't installed: HEIF photos (.heic, .hif) can't be read")
        return
    register_heif_opener()


def open_image(path) -> Image.Image:
    """Image.open, for the formats Nilaya keeps (FORMATS) only; a RAW file's own preview, upright, for a RAW."""
    if is_raw(path):
        return _open_raw(path)
    Image.init()  # loads Pillow's plugins once: `formats` may only name loaded ones (HEIF is missing without pi-heif)
    return Image.open(path, formats=[f for f in FORMATS if f in Image.OPEN])


def load(img: Image.Image) -> bool:
    """Decode a photo, or as much as there is of a cut-off one (the rest is grey or black). Whether all of it was
    there."""
    try:
        img.load()
        return True
    except OSError as exc:
        if exc.errno:  # the disk's error, not the photo's
            raise
    ImageFile.LOAD_TRUNCATED_IMAGES = True
    try:
        img.load()
    finally:
        ImageFile.LOAD_TRUNCATED_IMAGES = False
    return False


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def is_raw(path) -> bool:
    return _ext(str(path))[1:] in RAW_EXTENSIONS


def needs_jpeg(path: str) -> bool:
    """Whether browsers need a JPEG made of this file to show it (as_jpeg)."""
    return _ext(path) in HEIF_EXTENSIONS + TIFF_EXTENSIONS or is_raw(path)


# Where cameras keep the JPEG inside a RAW file, by exiftool's names.
RAW_PREVIEWS = ("JpgFromRaw", "PreviewImage", "OtherImage", "JpgFromRaw2")
# A preview smaller than this on its long side is a thumbnail for the camera's own screen: not worth showing.
MIN_PREVIEW = 600


def raw_preview(path) -> tuple[bytes, int] | None:
    """(the biggest JPEG inside a RAW file, the RAW's EXIF orientation), or None when it has none worth showing."""
    import base64

    from .photofile import read_exiftool
    found = read_exiftool(str(path), "-b", "-Orientation", *(f"-{tag}" for tag in RAW_PREVIEWS)) or {}
    best = None
    for name, value in found.items():
        if name.rsplit(":", 1)[-1] not in RAW_PREVIEWS or not isinstance(value, str) or not value.startswith("base64:"):
            continue
        data = base64.b64decode(value[7:])
        try:
            with Image.open(io.BytesIO(data), formats=["JPEG"]) as im:
                side = max(im.size)
        except (OSError, ValueError, SyntaxError):
            continue  # not a JPEG (some DNGs keep other data under these tags)
        if side >= MIN_PREVIEW and (best is None or side > best[0]):
            best = (side, data)
    if best is None:
        return None
    turned = next((v for k, v in found.items() if k.endswith(":Orientation")), 1)
    return best[1], turned if turned in range(1, 9) else 1


_TURNS = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180, 4: Image.Transpose.FLIP_TOP_BOTTOM,
          5: Image.Transpose.TRANSPOSE, 6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
          8: Image.Transpose.ROTATE_90}


def _open_raw(path) -> Image.Image:
    found = raw_preview(path)
    if found is None:
        raise UnidentifiedImageError(f"no preview inside {path}")
    data, turned = found
    im = Image.open(io.BytesIO(data), formats=["JPEG"])
    if im.getexif().get(0x0112, 1) in _TURNS:  # the preview says itself which way up it goes
        return ImageOps.exif_transpose(im)
    return im.transpose(_TURNS[turned]) if turned in _TURNS else im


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


def flat(im: Image.Image) -> Image.Image:
    """The picture in plain RGB, on white where it's see-through. A 16-bit grey scan is scaled down to 8 bits first:
    Pillow would cut it off at 255 instead, all white."""
    if im.mode.startswith("I;16"):
        im = im.point(lambda v: v / 256).convert("L")
    if im.has_transparency_data:
        im = im.convert("RGBA")
        white = Image.new("RGB", im.size, "white")
        white.paste(im, mask=im.getchannel("A"))
        return white
    return im if im.mode == "RGB" else im.convert("RGB")


def display_jpeg(path: str, quality: int = 90) -> bytes:
    """A HEIF or TIFF photo, or the picture inside a RAW, as a full-size JPEG for browsers that can't decode its
    format: upright, in its own colour profile (iPhones shoot in Display P3), without the EXIF (no location or camera
    details)."""
    # Only this format: a renamed EPS must not reach Ghostscript.
    with (_open_raw(path) if is_raw(path) else
          Image.open(path, formats=["TIFF"] if _ext(path) in TIFF_EXTENSIONS else ["HEIF"])) as im:
        icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None  # a CMYK profile doesn't fit RGB
        load(im)  # what there is of a cut-off photo
        im = flat(ImageOps.exif_transpose(im))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=quality, optimize=True, progressive=True, icc_profile=icc)
        return out.getvalue()


@require_safe
def as_jpeg(request, signature, path):
    from . import signed
    if not needs_jpeg(path) or not signed.verify(signature, path, request.META.get("QUERY_STRING", "")):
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
