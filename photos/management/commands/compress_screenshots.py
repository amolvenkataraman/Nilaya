"""Compress PNG screenshots losslessly (photos/screenshots/compress.py): WebP, or JPEG XL past WebP's 16383 px.

    python manage.py compress_screenshots --dry-run       # what it would save
    python manage.py compress_screenshots [--library ID] [--limit N]

Each new file is checked pixel for pixel against the PNG before the PNG is removed. Also in Maintenance as
"Compress screenshots"."""

from django.core.management.base import BaseCommand, CommandError

from photos.models import SCREENSHOTS, Album
from photos.screenshots.compress import compress_library, describe


class Command(BaseCommand):
    help = "Compress PNG screenshots losslessly (verified pixel-exact before the PNG goes)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="encode and verify, but change nothing")
        parser.add_argument("--library", type=int, help="one screenshot library's id")
        parser.add_argument("--limit", type=int)

    def handle(self, *args, dry_run, library, limit, **options):
        album = None
        if library:
            album = Album.objects.filter(id=library, kind=SCREENSHOTS).first()
            if album is None:
                raise CommandError(f"No screenshot library {library}")
        report = compress_library(album, dry_run=dry_run, limit=limit,
                                  progress=lambda i, n: self.stdout.write(f"\r{i}/{n}", ending="") if i % 25 == 0 else None)
        self.stdout.write("\n" + describe(report))
