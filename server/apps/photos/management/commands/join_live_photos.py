"""Join the Live Photos imported before Nilaya knew them: a photo and its clip, listed as a separate video, become one
photo that plays (photos/live.py). Motion photos (Google, Samsung) are marked as having a clip too.

    python manage.py join_live_photos --dry-run   # list the pairs, change nothing
    python manage.py join_live_photos             # join them

A pair is two files with the same identifier inside, never a guess by name or time. Files stay where they are, byte for
byte; the clip's own entry goes, and its places in albums go to the photo. Running it again is harmless.
"""

from django.core.management.base import BaseCommand

from apps.photos.live import join_library
from apps.photos.models import PHOTOS, Library, refresh_photo_matviews


class Command(BaseCommand):
    help = "Join Live Photos with their clips, and mark motion photos, in every photo library."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="list the pairs, change nothing")

    def handle(self, *args, dry_run, **options):
        total = {}
        for library in Library.objects.filter(kind=PHOTOS).order_by("id"):
            found = join_library(library, dry_run, lambda pair, name=library.name: self.stdout.write(f"{name}: {pair}"))
            if found["busy"]:
                self.stdout.write(f"{library.name} is being ingested: its pairs were left for another run")
            for what, n in found.items():
                total[what] = total.get(what, 0) + n
        if total.get("joined") and not dry_run:
            refresh_photo_matviews()
        would = "would be " if dry_run else ""
        self.stdout.write(
            f"{total.get('joined', 0):,} Live Photos {would}joined with their clips, {total.get('motion', 0):,} motion photos"
            + (f"; {total['hidden']:,} left alone (only the clip is hidden)" if total.get("hidden") else "")
            + (f"; {total['unreadable']:,} files couldn't be read" if total.get("unreadable") else ""))
