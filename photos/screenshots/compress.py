"""Lossless compression of PNG screenshots: the same pixels in fewer bytes.

A PNG becomes a lossless WebP (Pillow), typically a third smaller or better for UI captures. WebP can't hold an
image over 16383 px on a side, which tall scrolling captures can be: those become lossless JPEG XL when an encoder
is installed (imagecodecs; optional, not in requirements.txt), else stay PNG. Browsers other than Safari can't
show JPEG XL, so the viewer gets a PNG of it made when asked for (photos/imaging.py, like HEIF's JPEG); downloads
still get the file.

Nothing is replaced on trust: the new file is written next to the PNG, decoded again and compared pixel for pixel
(mode, size and every byte of the pixel data) with the PNG, and the PNG is only removed once the database points
at the new file. A file that isn't smaller, or doesn't decode identically, is left as it was. The swap itself
holds the library's ingest lock and checks the PNG is unchanged since it was read.

The arrival name, size and MD5 stay in ScreenshotInfo, so a device syncing the same PNG again is still
recognised (photos.screenshots.ingest.known). Old signed links to the PNG stop working (the path changed); the
viewer's and the grid's are made fresh with each page."""

import io
import logging
import os

from django.db import transaction
from PIL import Image

from photos import cache as photo_cache
from photos.indeximg import ingest_lock

from .models import Screenshot

logger = logging.getLogger(__name__)

WEBP_MAX = 16383
# Encoder effort: WebP method 4 and JPEG XL effort 7 are their defaults, a fair trade of CPU for bytes; the job runs
# niced in the background, once per screenshot.
WEBP_METHOD = 4
JXL_EFFORT = 7


def jxl_available():
    try:
        import imagecodecs
        return bool(imagecodecs.JPEGXL.available)
    except ImportError:
        return False


def _mode(im):
    """The mode a PNG's pixels are compared in: RGBA when it can be transparent, else RGB (palette and greyscale
    PNGs come back from WebP and JPEG XL as RGB)."""
    return "RGBA" if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info) else "RGB"


def same_pixels(png, back):
    """Whether `back` (the decoded new file) has exactly the PNG's pixels. Compared in the PNG's mode, so an
    encoder that drops an all-opaque alpha channel (WebP does) still compares equal, and one that changes any
    pixel's colour or alpha doesn't."""
    mode = _mode(png)
    return png.size == back.size and png.convert(mode).tobytes() == back.convert(mode).tobytes()


def _webp(im):
    out = io.BytesIO()
    exif = im.getexif()
    im.save(out, "WEBP", lossless=True, quality=100, method=WEBP_METHOD, exact=True,
            icc_profile=im.info.get("icc_profile"), exif=exif.tobytes() if exif else b"")
    return out.getvalue()


def _unwebp(data):
    with Image.open(io.BytesIO(data), formats=["WEBP"]) as back:
        back.load()
        return back.copy()


def _jxl(im):
    import imagecodecs
    import numpy
    return bytes(imagecodecs.jpegxl_encode(numpy.asarray(im.convert(_mode(im))), lossless=True, effort=JXL_EFFORT,
                                           numthreads=1))


def _unjxl(data):
    import imagecodecs
    return Image.fromarray(imagecodecs.jpegxl_decode(data, numthreads=1))


def encode(path, jxl=None):
    """(bytes, extension, mimetype) of a lossless copy of the PNG at `path`, verified to decode to the same pixels,
    or (None, reason, None)."""
    jxl = jxl_available() if jxl is None else jxl
    with Image.open(path, formats=["PNG"]) as im:
        im.load()
        if max(im.size) <= WEBP_MAX:
            write, read, ext, mime = _webp, _unwebp, ".webp", "image/webp"
        elif jxl:
            write, read, ext, mime = _jxl, _unjxl, ".jxl", "image/jxl"
        else:
            return None, "too tall for WebP (no JPEG XL encoder)", None
        data = write(im)
        if not same_pixels(im, read(data)):
            return None, "didn't decode to the same pixels", None
    if len(data) >= os.path.getsize(path):
        return None, "not smaller", None
    return data, ext, mime


def compress(shot, jxl=None):
    """Replace one PNG screenshot's file with a verified lossless WebP/JPEG XL. Returns (old bytes, new bytes) or
    raises ValueError with why not."""
    path = shot.get_filepath()
    st = os.stat(path)
    data, ext, mime = encode(path, jxl)
    if data is None:
        raise ValueError(ext)
    new_rel = os.path.splitext(shot.filepath)[0] + ext
    new_path = shot.album.location + new_rel
    if os.path.exists(new_path):
        raise ValueError(f"{os.path.basename(new_path)} already exists")
    with ingest_lock(shot.album_id) as held:
        if not held:
            raise ValueError("an ingest of this library is running")
        now = os.stat(path)
        if (now.st_size, now.st_mtime_ns) != (st.st_size, st.st_mtime_ns):
            raise ValueError("the file changed while it was being compressed")
        tmp = new_path + ".part"
        with open(tmp, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))  # keep the date a plain file listing shows
        os.rename(tmp, new_path)
        try:
            with transaction.atomic():
                shot.filepath = new_rel
                shot.mimetype = mime
                shot.update_file_sizes()
                shot.save_fields(["filepath", "mimetype", "size", "size_total"])
                shot.regen_hashes()  # the signed hash covers the path
        except Exception:
            os.remove(new_path)
            raise
        os.remove(path)
    return st.st_size, len(data)


def compress_library(album=None, dry_run=False, limit=None, progress=None):
    """Compress the PNG screenshots (of one library, or all). Returns a report: how many were compressed, skipped
    (by reason) and failed, and the bytes before and after."""
    qs = Screenshot.objects.filter(video=False, filepath__iendswith=".png", orig_filepath=None).select_related("album")
    if album is not None:
        qs = qs.filter(album=album)
    items = list(qs.order_by("id")[:limit] if limit else qs.order_by("id"))
    jxl = jxl_available()
    report = {"checked": 0, "compressed": 0, "skipped": {}, "before": 0, "after": 0, "jxl": jxl, "dry_run": dry_run}
    for i, shot in enumerate(items):
        if progress:
            progress(i, len(items))
        report["checked"] += 1
        try:
            if dry_run:
                data, why, _ = encode(shot.get_filepath(), jxl)
                if data is None:
                    raise ValueError(why)
                before, after = os.path.getsize(shot.get_filepath()), len(data)
            else:
                before, after = compress(shot, jxl)
        except (ValueError, OSError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else f"can't read: {exc.__class__.__name__}"
            report["skipped"][reason] = report["skipped"].get(reason, 0) + 1
            continue
        report["compressed"] += 1
        report["before"] += before
        report["after"] += after
    if report["compressed"] and not dry_run:
        transaction.on_commit(photo_cache.bump)
    return report


def describe(report):
    saved = report["before"] - report["after"]
    pct = f" ({saved / report['before']:.0%})" if report["before"] else ""
    verb = "would save" if report["dry_run"] else "saved"
    skipped = "; ".join(f"{n} {why}" for why, n in sorted(report["skipped"].items(), key=lambda kv: -kv[1]))
    return (f"{report['compressed']:,} of {report['checked']:,} PNG screenshots compressed losslessly, {verb} "
            f"{saved / 1e6:,.1f} MB{pct}" + (f"; skipped: {skipped}" if skipped else ""))
