"""Object detection for Photos: D-FINE-N trained on COCO (80 classes), run with ONNX Runtime (photos/AI/dfine.py).

Optional: it needs `pip install -r requirements-ai.txt` (onnxruntime) and the model file (PHOTOS_OBJECTS_MODEL,
fetched once with `manage.py fetch_object_model`; docs/photos/ETL_PIPELINES.md). Without either, run() logs one
line and returns: photos get no object tags and everything else works. Nothing here downloads anything.

Which model, and what its labels mean, is data: objects.json next to this file.
- "model": the file, where `manage.py fetch_object_model` gets it (pinned revision) and its sha256.
- "labels": one entry per model label, in the model's order: the id Nilaya stores and the names search and
  Browse use for it. Stored ids are Objects365 class indexes (0 person, 5 car, 92 dog, ...), the ids the earlier
  Objects365 models stored, so tags from before keep their meaning; names are the ones those tags had.
- "synonyms" and "groups": more search words for those names (photos/search.py).

Stored: ai_index_info["objects"] = the ids found, ai_index_info["objects_model"] = the model file's name.
"""

import json
import logging
import time
from pathlib import Path

from django.conf import settings

from photos.models import Photo
from photos import imaging

logger = logging.getLogger(__name__)

DATA = json.loads(Path(__file__).with_name("objects.json").read_text())

MODEL_FILE, MODEL_URL, MODEL_SHA256, MODEL_SIZE, MODEL_NAME = (
    DATA["model"][k] for k in ("file", "url", "sha256", "size", "name"))
LABEL_IDS = [entry["id"] for entry in DATA["labels"]]
NAME_TO_ID_MAPPING = {name: entry["id"] for entry in DATA["labels"] for name in entry["names"]}
OBJECT_SYNONYMS = DATA["synonyms"]
OBJECT_GROUPS = DATA["groups"]

# 0.5: docs/photos/OBJECT_DETECTION_COMPARISON.md (0.4 finds more, and more wrong ones)
CONFIDENCE_THRESHOLD = DATA["threshold"]

MAX_FRAMES = 60


def label_to_id(label):
    """Model label -> the object id Nilaya stores (objects.json "labels"), else None."""
    return LABEL_IDS[label] if 0 <= label < len(LABEL_IDS) else None


def model_path():
    """The model file (PHOTOS_OBJECTS_MODEL), or None when object detection is switched off with a blank value."""
    path = getattr(settings, "PHOTOS_OBJECTS_MODEL", Path(settings.BASE_DIR) / "models" / MODEL_FILE)
    return Path(path) if path else None


def load_detector():
    """The detector, or None (after one log line) when it's switched off, not installed or has no model file."""
    path = model_path()
    if path is None:
        logger.info("Object detection is off (PHOTOS_OBJECTS_MODEL is blank): photos get no object tags")
        return None
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        logger.warning("Object detection skipped: onnxruntime isn't installed (pip install -r requirements-ai.txt)")
        return None
    if not path.is_file():
        logger.warning("Object detection skipped: no model file at %s (python manage.py fetch_object_model)", path)
        return None
    from photos.AI.dfine import Detector
    detector = Detector(path, threads=getattr(settings, "PHOTOS_AI_THREADS", 1))
    if detector.num_classes not in (None, len(LABEL_IDS)):
        logger.warning("Object detection skipped: %s has %s classes, photos/AI/objects.json lists %s labels",
                       path, detector.num_classes, len(LABEL_IDS))
        return None
    detector.name = path.stem  # recorded with the tags: ai_index_info["objects_model"]
    return detector


def detect_ids(detector, image):
    """Nilaya object ids found in one RGB PIL image at CONFIDENCE_THRESHOLD."""
    found = set()
    for label, _score, _box in detector.detect(image, CONFIDENCE_THRESHOLD):
        object_id = label_to_id(label)
        if object_id is not None:
            found.add(object_id)
    return found


def _frame_interval_seconds(duration_seconds):
    """Returns the sampling interval in seconds based on video duration."""
    if duration_seconds < 15:
        return 0.5
    elif duration_seconds < 300:   # up to 5 minutes
        return 2
    elif duration_seconds < 1800:  # up to 30 minutes
        return 10
    else:
        return 30


def _extract_video_frames(filepath, duration_seconds=None):
    """Extract evenly-spaced frames from a video. Returns list of PIL Images (RGB)."""
    import cv2
    from PIL import Image

    cap = cv2.VideoCapture(filepath)
    if not cap.isOpened():
        return []

    fps = cap.get(cv2.CAP_PROP_FPS)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    if fps <= 0 or total_frames <= 0:
        cap.release()
        return []

    if duration_seconds is None or duration_seconds <= 0:
        duration_seconds = total_frames / fps

    interval_sec = _frame_interval_seconds(duration_seconds)
    frame_step = max(1, int(fps * interval_sec))

    # Skip the very first frame (often black/loading) by starting at frame_step // 2
    start = min(frame_step // 2, total_frames - 1)

    frames = []
    pos = start
    while pos < total_frames and len(frames) < MAX_FRAMES:
        cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
        ret, frame = cap.read()
        if not ret:
            break
        frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        pos += frame_step

    cap.release()
    return frames


def run(images, force_reindex=False, delay=0):
    if type(images) is Photo:
        images = [images]

    detector = load_detector()
    if detector is None:
        return

    for img in images:

        already_indexed = (
            hasattr(img, "ai_index_info") and
            img.ai_index_info is not None and
            img.ai_index_info.get("objects")  # non-empty list only
        )
        if already_indexed and not force_reindex:
            print(f"Photo {img.id} already indexed, skipping.")
            continue

        try:
            if img.video:
                duration = img.length or None
                frames = _extract_video_frames(img.get_filepath(), duration)
                if not frames:
                    print(f"Photo {img.id} could not extract frames, skipping.")
                    continue

                object_numbers = set()
                for frame in frames:
                    object_numbers |= detect_ids(detector, frame)

                print(f"Photo {img.id} (video, {duration}s, {len(frames)} frames) indexed with objects: {sorted(object_numbers)}")

            else:
                from photos.AI.dfine import load_image
                object_numbers = detect_ids(detector, load_image(img.get_filepath(), imaging.open_image))
                print(f"Photo {img.id} indexed with objects: {sorted(object_numbers)}")

            img.merge_ai_index_info(objects=sorted(object_numbers), objects_model=getattr(detector, "name", None))

            if delay > 0:
                time.sleep(delay)

        except Exception as e:
            print(f"Photo {img.id} failed to index: {e}")
            continue
