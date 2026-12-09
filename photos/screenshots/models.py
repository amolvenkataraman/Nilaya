"""The screenshot models. Screenshot is a proxy of Photo (same table, same files and thumbnails) whose manager
returns screenshots only; ScreenshotInfo holds what only screenshots have, beside the Photo row so Photo stays as
it is; ScreenshotCandidate is the review list of photos that may be screenshots."""

from django.db import models

from photos.models import PHOTO, SCREENSHOT, Photo


class ScreenshotManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(kind=SCREENSHOT)


class Screenshot(Photo):
    objects = ScreenshotManager()

    class Meta:
        proxy = True


class ScreenshotInfo(models.Model):
    """A screenshot's device (its Ingest subfolder), app (from the name, when the phone puts it there), the name it
    arrived with, and the size and MD5 of the file as it arrived: after compression the library file differs, and
    those still let ingest tell that a file in Ingest is already in the library (photos.screenshots.ingest)."""
    photo = models.OneToOneField(Photo, on_delete=models.CASCADE, primary_key=True, related_name="shot")
    device = models.CharField(max_length=64, default="Unknown", db_index=True)
    app = models.CharField(max_length=64, blank=True, default="")
    source_name = models.CharField(max_length=128, db_index=True)
    orig_size = models.BigIntegerField(null=True, blank=True)
    orig_md5 = models.CharField(max_length=32, null=True, blank=True)

    def __str__(self):
        return f"{self.source_name} from {self.device}"


class ScreenshotCandidate(models.Model):
    """A photo that looks like a screenshot on a medium signal only: imported as a photo, and listed for the owner
    to decide. The answer is kept (verdict), so a photo kept as a photo isn't asked about again."""
    photo = models.OneToOneField(Photo, on_delete=models.CASCADE, primary_key=True, related_name="screenshot_review")
    reason = models.CharField(max_length=64)
    # None: not decided yet; PHOTO: kept as a photo; SCREENSHOT: moved to the screenshots.
    verdict = models.PositiveSmallIntegerField(null=True, blank=True, choices=((PHOTO, "Kept as a photo"),
                                                                               (SCREENSHOT, "Moved to screenshots")))
    found = models.DateTimeField(auto_now_add=True)
