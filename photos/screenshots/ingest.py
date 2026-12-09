"""Screenshots arriving: a screenshot library's Ingest, and screenshots that turn up in a photo library's Ingest.

A screenshot library's Ingest has one folder per device (`Ingest/Pixel 9/...`, `Ingest/Work laptop/...`), which
each device's sync app (Syncthing Send Only on the device, Receive Only here) fills; files straight in Ingest
come from an "Unknown" device. A screenshot goes to `<device>/<year>/<month>/<name>` in the library (or
`<device>/<name>` when the library isn't split by date), dated by its name first: desktop screenshots carry no
EXIF and a plain copy loses the mtime.

In a photo library's Ingest, a file with a strong screenshot signal (photos.screenshots.detect) never becomes a
photo: it goes to the owner's screenshot library (or, without one, stays in Ingest), filed under the phone the
library's photos come from (`phone_of`), or the computer its name says. A medium signal imports it as a photo, as
before, and lists it for review.

Ingest's rule holds: a file leaves Ingest only once the library holds the same bytes. A screenshot that was
compressed or moved since no longer has the bytes it arrived with; its name, size and MD5 then say it is known
(`known`), and the Ingest copy is left alone rather than imported a second time."""

import logging
import os
from collections import Counter

from django.conf import settings
from django.db.models import Q

from photos.AI.duplicates import md5_hash
from photos.indeximg import (_drop_if_old, _library_slot, date_folder, import_file, ingest_folder, ingest_lock,
                             same_content)
from photos.models import SCREENSHOTS, Album, Photo
from photos.photofile import _extract_date_taken

from . import detect
from .models import Screenshot, ScreenshotCandidate, ScreenshotInfo

logger = logging.getLogger(__name__)

UNKNOWN_DEVICE = "Unknown"


def device_folder(name):
    """A device name as a library folder: no path separators, no leading dot, within the column."""
    name = name.replace("/", " ").replace("\\", " ").strip().lstrip(".").strip()
    return name[:64] or UNKNOWN_DEVICE


def device_of(album, path):
    """The device a file in this screenshot library's Ingest came from: the first folder under Ingest."""
    rel = os.path.relpath(path, ingest_folder(album.location))
    parts = rel.split(os.sep)
    return device_folder(parts[0]) if len(parts) > 1 else UNKNOWN_DEVICE


def library_folder(album, device, dt):
    return f"{device}/" + date_folder(album, dt)


def screenshot_library(owner):
    """The owner's screenshot library (the first, if several), or None."""
    return Album.objects.filter(owner=owner, kind=SCREENSHOTS).order_by("id").first()


def known(path, st):
    """The screenshot that arrived as this file (same name, size and MD5 as it arrived), or None. Looked up by
    name and size first (indexed), so the file is only hashed when one might match."""
    name = os.path.basename(path)[:128]
    candidates = list(ScreenshotInfo.objects.filter(source_name=name, orig_size=st.st_size)
                      .select_related("photo__album"))
    if not candidates:
        return None
    digest = md5_hash(path)
    return next((c.photo for c in candidates if c.orig_md5 == digest), None)


def _skip_known(path, st):
    """True when the file is a known screenshot (and so must not be imported again): its Ingest copy goes once
    old if the library file still has the same bytes, else stays (only bytes prove a copy)."""
    shot = known(path, st)
    if shot is None:
        return False
    name = os.path.basename(path)
    try:
        same = same_content(path, shot.get_filepath())
    except OSError:
        same = False
    if same:
        _drop_if_old(path, st, getattr(settings, "PHOTOS_INGEST_RETENTION_DAYS", 365),
                     f"File {name} is already a screenshot (as {shot.filepath})")
    else:
        print(f"  -> File {name} is already a screenshot ({shot.filepath}, compressed or moved since). Retaining in Ingest.")
    return True


def ingest_file(album, user, family, path, st, device=None):
    """One file from a screenshot library's Ingest (or routed here from a photo library's): a new screenshot, or
    None when it is in the library already."""
    if _skip_known(path, st):
        return None
    name = os.path.basename(path)
    dt = detect.date_from_name(name) or _extract_date_taken(path)
    device = device or device_of(album, path)

    def kept(photo):
        ScreenshotInfo.objects.create(photo=photo, device=device, app=detect.app_from_name(name)[:64],
                                      source_name=name[:128], orig_size=st.st_size, orig_md5=md5_hash(path))
    return import_file(album, user, family, path, st, library_folder(album, device, dt), dt, kept)


def phone_of(album, target):
    """The device folder in the screenshot library `target` for screenshots from the photo library `album`. A photo
    library's Ingest doesn't say which device filled it, but its recent photos do: the camera model most of them
    carry (a phone's screenshots sync with its camera roll). The screenshot library's folder for that phone is used
    when one names it ("moto g stylus" for "moto g stylus 5G (2022)"); the library's own name when no photo of it
    carries a model."""
    recent = list(Photo.objects.filter(album=album).exclude(camera_model=None).exclude(camera_model="")
                  .order_by("-date_taken").values_list("camera_model", flat=True)[:200])
    if not recent:
        return device_folder(album.name)
    model = Counter(m.strip() for m in recent).most_common(1)[0][0]
    devices = ScreenshotInfo.objects.filter(photo__album=target).values_list("device", flat=True).distinct()
    matching = [d for d in devices if d.lower() in model.lower() or model.lower() in d.lower()]
    return max(matching, key=len) if matching else device_folder(model)


def device_from(name, phone):
    """The device of a screenshot that came by way of a photo library: a computer's, when its name is that
    computer's screenshot name (a Mac's "Screenshot … at …"), else the library's phone (phone_of)."""
    return detect.computer_from_name(name) or phone


def same_photo(path, family):
    """The photo of the library family holding this Ingest file's bytes, wherever it is filed, or None. Found by MD5
    (rows made since md5_hash existed) or by name, then compared byte for byte: a screenshot imported as a photo
    before routing existed stays that photo even when its date, and so its folder, now reads differently."""
    name = os.path.basename(path)
    rows = Photo.objects.filter(album__in=family).filter(
        Q(md5_hash=md5_hash(path)) | Q(filepath=name) | Q(filepath__endswith=f"/{name}")).select_related("album")
    for photo in rows:
        try:
            if same_content(path, photo.get_filepath()):
                return photo
        except OSError:
            pass
    return None


class Router:
    """Photo ingest's per-file step for one photo library: photos as before, screenshots routed away."""

    def __init__(self, album):
        self.album = album
        self.target = screenshot_library(album.owner)
        # Sizes of the owner's screenshots so far: a PNG of one of those sizes is a medium signal too.
        self.sizes = frozenset(Screenshot.objects.filter(owner=album.owner).exclude(width=None)
                               .values_list("width", "height").distinct()[:200])
        self.phone = phone_of(album, self.target) if self.target else None

    def photo_or_screenshot(self, album, user, family, path, st):
        if _skip_known(path, st):
            return None
        rel = os.path.relpath(path, ingest_folder(album.location))
        signal = detect.classify(path, rel, self.sizes)
        dt = _extract_date_taken(path)
        folder = date_folder(album, dt)
        if signal.strong and _library_slot(path, album, family, folder, os.path.basename(path))[0] != "in library":
            photo = same_photo(path, family)
            if photo is not None:  # imported as a photo before routing existed: it stays one (the Find job lists it)
                _drop_if_old(path, st, getattr(settings, "PHOTOS_INGEST_RETENTION_DAYS", 365),
                             f"File {rel} is already a photo (as {photo.filepath})")
                return None
            return self._route(path, st, rel, signal)
        photo = import_file(album, user, family, path, st, folder, dt)
        if photo is not None and signal.medium:
            ScreenshotCandidate.objects.get_or_create(photo=photo, defaults={"reason": signal.reason})
        return photo

    def _route(self, path, st, rel, signal):
        """Put a screenshot from this photo library's Ingest in the screenshot library, under that library's ingest
        lock (its own ingest, compression and moves place files there too). Not a new photo: returns None."""
        if self.target is None:
            print(f"  -> File {rel} looks like a screenshot ({signal.reason}) and there's no screenshot library "
                  "to put it in. Retaining in Ingest.")
            return None
        with ingest_lock(self.target.pk) as held:
            if not held:
                print(f"  -> File {rel} is a screenshot, and {self.target.name} is busy (an ingest, compression or "
                      "move). Retaining in Ingest for the next run.")
                return None
            print(f"  -> File {rel} is a screenshot ({signal.reason}): to {self.target.name}")
            ingest_file(self.target, self.target.owner, [self.target], path, st,
                        device=device_from(os.path.basename(path), self.phone))
        return None
