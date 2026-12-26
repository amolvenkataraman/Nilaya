"""manage.py fix_video_times [--dry-run]: videos taken in another time zone get the clock time of the place.

Phones other than iPhones date their videos in UTC. Imports before this command existed turned that into the server's
time, so a video from a trip sat hours away from the photos taken with it. Only videos that know where they were taken
and still have that first guess are changed: a date set another way stays. Files stay where they are; safe to repeat."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.photos.models import Photo, refresh_photo_matviews
from apps.photos.photofile import exiftool_date, make_naive, read_exiftool, zone_near


class Command(BaseCommand):
    help = "Give videos taken in another time zone the clock time of the place."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="only say what would change")

    def handle(self, *args, dry_run, **options):
        changed = 0
        videos = Photo.objects.filter(video=True, date_taken__isnull=False).exclude(latitude=None).exclude(longitude=None)
        for video in videos.select_related("library").iterator():
            meta = read_exiftool(video.get_filepath())
            if not meta or not video.latitude or not video.longitude:
                continue
            here, there = exiftool_date(meta, None), exiftool_date(meta, zone_near(video.latitude, video.longitude))
            if here == there or make_naive(video.date_taken).replace(microsecond=0) != here:
                continue
            changed += 1
            self.stdout.write(f"{video.filepath}: {here} -> {there}")
            if not dry_run:
                video.date_taken = timezone.make_aware(there)
                video.save(update_fields=["date_taken"])
        if changed and not dry_run:
            refresh_photo_matviews()
        self.stdout.write(f"{changed} video{'' if changed == 1 else 's'} {'would be ' if dry_run else ''}changed.")
