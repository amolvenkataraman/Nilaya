"""The AI steps that look at the picture (objects, faces): one decode per photo, and for a video one read of each
sampled frame, shared by every step that wants it.

Each step module has start(force) -> a step or None (switched off, not installed, no model: it logged why). A step
has `name`, `decode` (the smallest size, both sides, it wants the picture decoded at), wants(photo) -> bool,
look(image) -> what it found in one upright RGB PIL picture, save(photo, found) with found = [(frame, what
look() returned)] (frame: the video frame's number, None for a photo) and finish() (after the batch). The steps
run on their own: one that fails to start, or fails on a photo, is logged and the others carry on.

Videos: frames sampled across the video, spaced by its length (pipeline.json "video": "every" is [shorter than
this many seconds, a frame every this many seconds] in order, null for any length; at most "max_frames"), read one
at a time.
"""

import importlib
import json
import logging
import time
from pathlib import Path

from PIL import Image, ImageOps

from apps.photos import imaging

logger = logging.getLogger(__name__)

VIDEO = json.loads(Path(__file__).with_name("pipeline.json").read_text())["video"]


def _fit(im, box):
    """No side over 2 * box (both sides stay >= box for any picture up to 2:1)."""
    if max(im.size) > 2 * box:
        im.thumbnail((2 * box, 2 * box), Image.BILINEAR)
    return im


def decode(path, box):
    """Upright (EXIF orientation applied), RGB, and for JPEGs decoded straight at a reduced scale: libjpeg's DCT
    scaling to the smallest size that still has both sides >= box. Other formats are scaled to fit 2 * box."""
    with imaging.open_image(path) as im:
        if im.format == "JPEG":
            im.draft("RGB", (box, box))
        im = ImageOps.exif_transpose(im).convert("RGB")
    return _fit(im, box)


def _every(seconds):
    return next(every for under, every in VIDEO["every"] if under is None or seconds < under)


def _read(cap, number, box):
    import cv2
    cap.set(cv2.CAP_PROP_POS_FRAMES, number)
    ok, frame = cap.read()  # upright: OpenCV applies the video's rotation
    return _fit(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), box) if ok else None


def video_frames(path, length, box):
    """(frame number, upright RGB PIL picture) for the frames sampled across a video (VIDEO), first one half a
    step in (a first frame is often black); nothing when it can't be read. length: seconds, when known."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return
        fps, total = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if fps <= 0 or total <= 0:
            return
        step = max(1, int(fps * _every(length or total / fps)))
        for number in range(min(step // 2, total - 1), total, step)[:VIDEO["max_frames"]]:
            image = _read(cap, number, box)
            if image is None:
                return
            yield number, image
    finally:
        cap.release()


def video_frame(path, number, box):
    """One frame of a video, as video_frames reads it (a face's picture: photos/api_people.py), or None."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        return _read(cap, number, box) if cap.isOpened() else None
    finally:
        cap.release()


def _pictures(photo, box):
    if photo.video:
        return video_frames(photo.get_filepath(), photo.duration_s, box)
    return [(None, decode(photo.get_filepath(), box))]


def start(names, force=False):
    """The steps (by module name in photos.AI) that are on, each started once for the batch."""
    steps = []
    for name in names:
        try:
            step = importlib.import_module(f"apps.photos.AI.{name}").start(force)
        except Exception:
            logger.exception("AI indexing: the %s step failed; the other steps still run", name)
            continue
        if step is not None:
            steps.append(step)
    return steps


def run(photos, names, force=False, delay=0):
    """Run the named picture steps over these photos: photo by photo (frame by frame for a video), so each picture
    is decoded once for all of them."""
    steps = start(names, force)
    failed = set()
    for photo in photos:
        todo = [s for s in steps if s.wants(photo)]
        if not todo:
            continue
        found = {step: [] for step in todo}  # a step that fails on this photo leaves
        frames = 0
        try:
            for frame, image in _pictures(photo, max(s.decode for s in todo)):
                frames += 1
                for step in list(found):
                    try:
                        found[step].append((frame, step.look(image)))
                    except Exception:
                        logger.exception("AI indexing: the %s step failed on photo %s", step.name, photo.id)
                        failed.add(step.name)
                        del found[step]
        except Exception as e:
            print(f"Photo {photo.id} could not be decoded: {e}")
            continue
        if not frames:
            print(f"Photo {photo.id}: no frames could be read from the video, skipping.")
            continue
        for step, seen in found.items():
            try:
                step.save(photo, seen)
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
