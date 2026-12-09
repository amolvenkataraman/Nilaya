"""The screenshot models. Screenshot is a proxy of Photo (same table, same files and thumbnails) whose manager
returns screenshots only; ScreenshotCandidate is the review list of photos that may be screenshots. Nothing else is
stored for a screenshot: its device is the first folder of its path, its app is in its name (photos.screenshots)."""

from django.db import models

from photos.models import PHOTO, SCREENSHOT, Photo


class ScreenshotManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(kind=SCREENSHOT)


class Screenshot(Photo):
    objects = ScreenshotManager()

    class Meta:
        proxy = True


class ScreenshotCandidate(models.Model):
    """A photo that looks like a screenshot on a medium signal only: imported as a photo, and listed for the owner
    to decide. The answer is kept (verdict), so a photo kept as a photo isn't asked about again."""
    photo = models.OneToOneField(Photo, on_delete=models.CASCADE, primary_key=True, related_name="screenshot_review")
    reason = models.CharField(max_length=64)
    # None: not decided yet; PHOTO: kept as a photo; SCREENSHOT: moved to the screenshots.
    verdict = models.PositiveSmallIntegerField(null=True, blank=True, choices=((PHOTO, "Kept as a photo"),
                                                                               (SCREENSHOT, "Moved to screenshots")))
