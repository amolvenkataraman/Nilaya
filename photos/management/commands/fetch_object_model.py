"""
management command: python manage.py fetch_object_model [--check]

Puts the object-detection model (photos/AI/objects.json "model": pinned to one revision and one sha256) at
PHOTOS_OBJECTS_MODEL, once. Downloads only with ONLINE_MODE on; offline, copy the file there yourself (the
command prints the URL and checksum) and run it again to check it. Nothing else ever downloads the model.

  --check   only verify the file that is there (no download)
"""

import hashlib
import os
import tempfile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from photos.AI import objects


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Command(BaseCommand):
    help = "Download (ONLINE_MODE only) or verify the object-detection model file for Photos."

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true", help="Only verify the file that is there.")

    def handle(self, *args, **options):
        path = objects.model_path()
        if path is None:
            raise CommandError("PHOTOS_OBJECTS_MODEL is blank: object detection is switched off.")
        manual = (f"Copy it there yourself:\n  curl -L -o {path} '{objects.MODEL_URL}'\n"
                  f"  echo '{objects.MODEL_SHA256}  {path}' | sha256sum -c")

        if path.is_file():
            digest = sha256(path)
            if digest == objects.MODEL_SHA256:
                self.stdout.write(self.style.SUCCESS(f"{path}: OK ({objects.MODEL_NAME}, sha256 matches)."))
                return
            # Another export with the same labels (say D-FINE-S COCO) may be there on purpose: say so, don't replace it.
            raise CommandError(f"{path} is not the pinned file (sha256 {digest}, expected {objects.MODEL_SHA256}). "
                               "Delete it to fetch the pinned one, or keep it if you put it there on purpose.")
        if options["check"]:
            raise CommandError(f"No model file at {path}. {manual}")
        if not getattr(settings, "ONLINE_MODE", False):
            raise CommandError(f"No model file at {path}, and ONLINE_MODE is off, so nothing is downloaded. {manual}")

        import requests

        path.parent.mkdir(parents=True, exist_ok=True)
        self.stdout.write(f"Downloading {objects.MODEL_URL} ({objects.MODEL_SIZE / 1e6:.0f} MB)...")
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".download-")
        try:
            h = hashlib.sha256()
            with os.fdopen(fd, "wb") as f, requests.get(objects.MODEL_URL, stream=True, timeout=60) as r:
                r.raise_for_status()
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
            if h.hexdigest() != objects.MODEL_SHA256:
                raise CommandError(f"Downloaded file's sha256 is {h.hexdigest()}, expected {objects.MODEL_SHA256}: "
                                   "not installed.")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self.stdout.write(self.style.SUCCESS(f"{path}: installed and verified ({objects.MODEL_NAME})."))
