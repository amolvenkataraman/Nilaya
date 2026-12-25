"""manage.py ingest_file: ingest particular files on this server into a library, without its Ingest folder.

    python manage.py ingest_file --library 3 /mnt/data/Phone/IMG_1234.HEIC /mnt/data/Phone/IMG_1234.DNG
    python manage.py ingest_file --library 3 --move ~/Downloads/trip/*.jpg

Each file goes through the same ingest as an Ingest folder's (photos/ingest.py): the same checks, dedupe by bytes,
date folders, RAW pairing (a photo and its RAW given together pair up) and screenshot routing. The library is always
named, never guessed, and the files become its owner's (`--user` for one of its editors).

By default the files are only read: copied in, never moved, deleted or changed, even one the library holds already.
`--move` lets go of each file once the library holds the same bytes (a hard link on the same disk: nothing copied);
a file that is already one of a library's own stays where it is.
"""

import os

from django.core.management.base import BaseCommand, CommandError

from apps.photos.ingest import Run, accepted, ingest_paths
from apps.photos.models import SCREENSHOTS, Library, LibraryMember
from apps.photos.tasks import index_new
from nilaya.users.models import User


class Command(BaseCommand):
    help = "Ingest files on this server into a library (read only; --move takes them out of where they are)."

    def add_arguments(self, parser):
        parser.add_argument("paths", nargs="+", help="the files to ingest")
        parser.add_argument("--library", type=int, required=True, metavar="ID",
                            help="the library they go into (Photos › Libraries shows ids)")
        parser.add_argument("--user", default="", help="whose they become: a username that owns or edits the "
                                                       "library (default: its owner)")
        parser.add_argument("--move", action="store_true", help="each file imported leaves where it was")

    def handle(self, *args, paths, library, user="", move=False, **options):
        lib = Library.objects.select_related("owner").filter(id=library).first()
        if lib is None:
            raise CommandError(f"No library with id {library}")
        person = lib.owner
        if user:
            person = User.objects.filter(username=user.lower()).first()
            if person is None:
                raise CommandError(f"No account named {user}")
            if not LibraryMember.all_kinds.filter(library=lib, user=person).editing().exists():
                raise CommandError(f"{person.username} doesn't own or edit {lib.name}")

        # An admin names these files: follow links to what they name (ingest itself never follows one).
        files, skipped = [], []
        for path in paths:
            real = os.path.realpath(path)
            (files if os.path.isfile(real) and accepted(real) else skipped).append(real if os.path.isfile(real) else path)
        for path in skipped:
            self.stderr.write(f"Skipped {path}: not a photo, video or RAW file")
        if not files:
            raise CommandError("Nothing to ingest")

        new = ingest_paths(lib, person, files, Run(move=move, held="drop" if move else "leave"), wait=60)
        if new is None:
            raise CommandError(f"{lib.name} is being ingested; try again once that's done")
        from apps.photos.models import refresh_photo_matviews
        refresh_photo_matviews()
        if lib.kind != SCREENSHOTS:
            index_new(new)
        left = [p for p in files if os.path.exists(p)] if move else []
        self.stdout.write(f"{lib.name}: {len(new)} new of {len(files)}"
                          + (f"; {len(left)} stayed where they were (see above)" if left else ""))
