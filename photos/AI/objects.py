"""Object detection for Photos: D-FINE-N trained on COCO (80 classes), run with ONNX Runtime (photos/AI/dfine.py).

Optional: it needs `pip install -r requirements-ai.txt` (onnxruntime) and the model file (PHOTOS_OBJECTS_MODEL,
fetched once with `manage.py fetch_object_model`; docs/photos/ETL_PIPELINES.md). Without either, start() logs one
line and returns None: photos get no object tags and everything else works. Nothing here downloads anything.

Which model, and what its labels mean, is data: objects.json next to this file.
- "model": the file, where `manage.py fetch_object_model` gets it (pinned revision) and its sha256.
- "labels": one entry per model label, in the model's order: the id Nilaya stores and the names search and
  Browse use for it. Stored ids are Objects365 class indexes (0 person, 5 car, 92 dog, ...), the ids the earlier
  Objects365 models stored, so tags from before keep their meaning; names are the ones those tags had.
- "synonyms" and "groups": more search words for those names (photos/search.py).

Runs as a step of photos/AI/pipeline.py (one decode per photo, and one read of each sampled video frame, shared
with faces).
Stored: ai_index_info["objects"] = the ids found, ai_index_info["objects_model"] = the model file's name.
"""

import json
import logging
from pathlib import Path

from django.conf import settings

from photos.AI.dfine import INPUT_SIZE as DFINE_INPUT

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


class Step:
    """The objects step of photos/AI/pipeline.py: photos (decoded at least 640 x 640) and videos (their sampled
    frames: the objects of all of them)."""
    name = "objects"
    decode = DFINE_INPUT

    def __init__(self, detector, force):
        self.detector, self.force = detector, force

    def wants(self, photo):
        return self.force or not (photo.ai_index_info or {}).get("objects")  # an empty list is tried again

    def look(self, image):
        return detect_ids(self.detector, image)

    def save(self, photo, found):
        ids = sorted(set().union(*(ids for _, ids in found)))
        print(f"Photo {photo.id}{' (video, %d frames)' % len(found) if photo.video else ''} indexed with objects: {ids}")
        photo.merge_ai_index_info(objects=ids, objects_model=getattr(self.detector, "name", None))

    def finish(self):
        pass


def start(force=False):
    detector = load_detector()
    return Step(detector, force) if detector is not None else None
