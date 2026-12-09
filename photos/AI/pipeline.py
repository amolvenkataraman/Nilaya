"""The AI steps that look at the picture (objects, faces): one decode per photo, shared by every step that wants it.

Each step module has start(force) -> a step or None (switched off, not installed, no model: it logged why). A step
has `name`, `decode` (the smallest size, both sides, it wants the picture decoded at), wants(photo) -> bool,
index(photo, image) (image: upright RGB PIL, None for a video) and finish() (after the batch). The steps run on
their own: one that fails to start, or fails on a photo, is logged and the others carry on.
"""

import logging
import time

from PIL import Image, ImageOps

from photos import imaging

logger = logging.getLogger(__name__)


def decode(path, box):
    """Upright (EXIF orientation applied), RGB, and for JPEGs decoded straight at a reduced scale: libjpeg's DCT
    scaling to the smallest size that still has both sides >= box. Other formats are scaled to fit 2 * box."""
    with imaging.open_image(path) as im:
        if im.format == "JPEG":
            im.draft("RGB", (box, box))
        im = ImageOps.exif_transpose(im).convert("RGB")
    if max(im.size) > 2 * box:
        im.thumbnail((2 * box, 2 * box), Image.BILINEAR)
    return im


def start(names, force=False):
    """The steps (by module name in photos.AI) that are on, each started once for the batch."""
    import importlib
    steps = []
    for name in names:
        try:
            step = importlib.import_module(f"photos.AI.{name}").start(force)
        except Exception:
            logger.exception("AI indexing: the %s step failed; the other steps still run", name)
            continue
        if step is not None:
            steps.append(step)
    return steps


def run(photos, names, force=False, delay=0):
    """Run the named picture steps over these photos: photo by photo, so each photo is decoded once."""
    steps = start(names, force)
    failed = set()
    for photo in photos:
        todo = [s for s in steps if s.wants(photo)]
        if not todo:
            continue
        image = None
        if not photo.video:
            try:
                image = decode(photo.get_filepath(), max(s.decode for s in todo))
            except Exception as e:
                print(f"Photo {photo.id} could not be decoded: {e}")
                continue
        for step in todo:
            try:
                step.index(photo, image)
            except Exception:
                logger.exception("AI indexing: the %s step failed on photo %s", step.name, photo.id)
                failed.add(step.name)
        if delay:
            time.sleep(delay)
    for step in steps:
        try:
            step.finish()
        except Exception:
            logger.exception("AI indexing: the %s step failed to finish", step.name)
            failed.add(step.name)
    return failed
