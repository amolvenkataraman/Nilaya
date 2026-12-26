"""Screenshots arriving: a screenshot library's Ingest, and screenshots that turn up in a photo library's Ingest.

A screenshot is ingested like any photo (photos.ingest import_file: same dedupe by bytes, same details and one
thumbnail) and filed the same way, in `<year>/<month>/` (or the top when the library isn't split by date), only
dated by its name first: desktop screenshots carry no EXIF and a plain copy loses the mtime.

A photo library routes screenshots only when it names a screenshot library to send them to (Library.screenshots_to);
without one its Ingest is a plain photo ingest, nothing is checked. With one, a file with a strong screenshot
signal (photos.screenshots.detect) never becomes a photo: it goes to that library. A medium signal imports it as a
photo and lists it for review."""

import os

from django.db.models import Q

from apps.photos.AI.duplicates import md5_hash
from apps.photos.indeximg import ingest_folder
from apps.photos.ingest import added_again, drop_if_old, import_file, ingest_lock, keep_days, kind_of, same_content
from apps.photos.models import Photo

from . import detect
from .models import Screenshot, ScreenshotCandidate


def ingest_file(library, user, family, path, st):
    """One file from a screenshot library's Ingest (or routed here from a photo library's): a new screenshot, or
    None when it is in the library already."""
    return import_file(library, user, family, path, st, detect.date_from_name(path))


def held_in(path, libraries):
    """The item (photo or screenshot) of these libraries holding this Ingest file's bytes, wherever it is filed, or
    None. Found by MD5 or by name, then compared byte for byte: a screenshot imported as a photo before its library
    sent screenshots anywhere stays that photo, and one already routed isn't routed again if it was filed under
    another date."""
    name = os.path.basename(path)
    rows = Photo.all_kinds.filter(library__in=libraries).filter(
        Q(md5_hash=md5_hash(path)) | Q(filepath=name) | Q(filepath__endswith=f"/{name}")).select_related("library")
    for item in rows:
        try:
            if same_content(path, item.get_filepath()):
                return item
        except OSError:
            pass
    return None


class Router:
    """Photo ingest's per-file step for a photo library that sends its screenshots to `library.screenshots_to`:
    photos are imported as usual, screenshots go to that library."""

    def __init__(self, library):
        self.target = library.screenshots_to
        # Sizes of the target's screenshots so far: a PNG of one of those sizes is a medium signal too.
        self.sizes = frozenset(Screenshot.objects.filter(library=self.target).exclude(width=None)
                               .values_list("width", "height").distinct()[:200])

    def photo_or_screenshot(self, library, user, family, path, st):
        rel = os.path.relpath(path, ingest_folder(library.path))
        signal = detect.classify(path, rel, self.sizes)
        if signal.strong:
            held = held_in(path, family + [self.target])
            # A photo imported before its library sent screenshots anywhere stays one (the Find job lists it).
            if held is not None:
                restored = added_again(held, st)
                drop_if_old(path, st, f"File {rel} is already in the library (as {held.filepath})",
                            keep_days(library, kind_of(path)))
                return restored
            self._route(path, st, rel, signal)
            return None
        photo = import_file(library, user, family, path, st)
        if photo is not None and signal.medium:
            ScreenshotCandidate.objects.get_or_create(photo=photo, defaults={"reason": signal.reason})
        return photo

    def _route(self, path, st, rel, signal):
        """Put a screenshot from this photo library's Ingest in the screenshot library, under that library's ingest
        lock (its own ingest and moves place files there too)."""
        target = self.target
        with ingest_lock(target.pk) as held:
            if not held:
                print(f"  -> File {rel} is a screenshot, and {target.name} is busy (an ingest or a move). "
                      "Retaining in Ingest for the next run.")
                return
            print(f"  -> File {rel} is a screenshot ({signal.reason}): to {target.name}")
            ingest_file(target, target.owner, [target], path, st)
