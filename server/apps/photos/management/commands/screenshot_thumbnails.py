"""Make every screenshot's thumbnail again: the ones made before screenshots had their own thumbnail style get their monitors, their device
read again with them, and the bigger screenshot thumbnail (Photo.thumbnail_box). Apps and monitor picks set by hand
stay. Files are never changed.

    python manage.py screenshot_thumbnails
"""

from django.core.management.base import BaseCommand

from apps.photos.screenshots.models import Screenshot

BATCH = 200


class Command(BaseCommand):
    help = "Make every screenshot's thumbnail again (monitors, device, size)."

    def handle(self, *args, **options):
        shots = Screenshot.objects.select_related("library")
        total = shots.count()
        for n, shot in enumerate(shots.iterator(chunk_size=BATCH), 1):
            shot.gen_thumbnail()
            if n % BATCH == 0 or n == total:
                self.stdout.write(f"{n} of {total} screenshots")
