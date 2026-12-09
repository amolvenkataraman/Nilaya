"""
management command: python manage.py fetch_object_model [--faces] [--check]

Puts the Photos AI model files where the app looks for them, once, each pinned to one revision and one sha256 in
its data file: the object-detection model (photos/AI/objects.json "model") at PHOTOS_OBJECTS_MODEL, and with
--faces the face detector and recognizer (photos/AI/faces.json "models") in PHOTOS_FACE_MODELS. Downloads only
with ONLINE_MODE on; offline, copy the files there yourself (the command prints the URLs and checksums) and run it
again to check them. Nothing else ever downloads a model.

  --faces   the face models instead of the object model
  --check   only verify the files that are there (no download)
"""

import hashlib
import os
import tempfile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from photos.AI import faces, objects


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def registry(which):
    """[(name, path, url, sha256, size)] of the model files `which` ("objects" or "faces") needs."""
    if which == "faces":
        folder = faces.model_dir()
        if folder is None:
            raise CommandError("PHOTOS_FACE_MODELS is blank: faces are switched off.")
        return [(m["name"], folder / m["file"], m["url"], m["sha256"], m["size"]) for m in faces.MODELS.values()]
    path = objects.model_path()
    if path is None:
        raise CommandError("PHOTOS_OBJECTS_MODEL is blank: object detection is switched off.")
    return [(objects.MODEL_NAME, path, objects.MODEL_URL, objects.MODEL_SHA256, objects.MODEL_SIZE)]


class Command(BaseCommand):
    help = "Download (ONLINE_MODE only) or verify the AI model files for Photos (object tags; faces with --faces)."

    def add_arguments(self, parser):
        parser.add_argument("--faces", action="store_true", help="The face models instead of the object model.")
        parser.add_argument("--check", action="store_true", help="Only verify the files that are there.")

    def handle(self, *args, **options):
        for entry in registry("faces" if options["faces"] else "objects"):
            self.fetch(*entry, check=options["check"])

    def fetch(self, name, path, url, expected, size, check=False):
        manual = (f"Copy it there yourself:\n  curl -L -o {path} '{url}'\n"
                  f"  echo '{expected}  {path}' | sha256sum -c")

        if path.is_file():
            digest = sha256(path)
            if digest == expected:
                self.stdout.write(self.style.SUCCESS(f"{path}: OK ({name}, sha256 matches)."))
                return
            # Another export with the same labels (say D-FINE-S COCO) may be there on purpose: say so, don't replace it.
            raise CommandError(f"{path} is not the pinned file (sha256 {digest}, expected {expected}). "
                               "Delete it to fetch the pinned one, or keep it if you put it there on purpose.")
        if check:
            raise CommandError(f"No model file at {path}. {manual}")
        if not getattr(settings, "ONLINE_MODE", False):
            raise CommandError(f"No model file at {path}, and ONLINE_MODE is off, so nothing is downloaded. {manual}")

        import requests

        path.parent.mkdir(parents=True, exist_ok=True)
        self.stdout.write(f"Downloading {url} ({size / 1e6:.1f} MB)...")
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".download-")
        try:
            h = hashlib.sha256()
            with os.fdopen(fd, "wb") as f, requests.get(url, stream=True, timeout=60) as r:
                r.raise_for_status()
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
            if h.hexdigest() != expected:
                raise CommandError(f"Downloaded file's sha256 is {h.hexdigest()}, expected {expected}: not installed.")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self.stdout.write(self.style.SUCCESS(f"{path}: installed and verified ({name})."))
