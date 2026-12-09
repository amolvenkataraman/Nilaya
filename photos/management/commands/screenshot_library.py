"""Make a screenshot library (an Album of kind "screenshots") for a user, with its Ingest folder.

    python manage.py screenshot_library amol /mnt/ssd/Screenshots/ [--name Screenshots] [--flat]

The folder must be inside PHOTOS_ROOT (signed URLs are paths under it). Each device then syncs into
Ingest/<device name>/ (photos/screenshots/ingest.py). The library is the owner's only: no one else is subscribed.
A prototype stand-in for a "New screenshot library" form in Photos › Sources."""

import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from photos.indeximg import ingest_folder
from photos.models import SCREENSHOTS, Album, Album_Subscriber
from users.models import ComptechUser


class Command(BaseCommand):
    help = "Create a screenshot library for a user."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("location", help="folder for the library, inside PHOTOS_ROOT")
        parser.add_argument("--name", default="Screenshots")
        parser.add_argument("--flat", action="store_true", help="don't split by year and month within each device")

    def handle(self, *args, username, location, name, flat, **options):
        user = ComptechUser.objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"No user {username!r}")
        location = os.path.join(os.path.abspath(location), "")
        if not location.startswith(settings.PHOTOS_ROOT):
            raise CommandError(f"{location} isn't inside PHOTOS_ROOT ({settings.PHOTOS_ROOT})")
        if Album.objects.filter(location=location).exists():
            raise CommandError(f"A library already lives at {location}")
        os.makedirs(ingest_folder(location), exist_ok=True)
        album = Album.objects.create(name=name, owner=user, location=location, kind=SCREENSHOTS, split=not flat)
        Album_Subscriber.all_kinds.create(album=album, user=user, subscribe_type=0)
        self.stdout.write(f"Screenshot library {album.id} ({name}) at {location}; devices sync into {location}Ingest/<device>/")
