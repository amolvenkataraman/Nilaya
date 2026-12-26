"""manage.py ingest: run Ingest from the shell, for every library or the ones named, as the Ingest button does.

--move is for bringing in photos you already have, once: put the folder in a library's Ingest folder and run
`manage.py ingest --library 3 --move`. Each file imported leaves Ingest instead of staying as a second copy (on the
same disk it's the same file under a new name: no extra space, nothing rewritten). Only a file whose library copy is
proven to hold the same bytes leaves; one already in the library, one that can't be read, a RAW with no photo to go
with, and anything that fails stays in Ingest. Ingest folders' usual retention ([photos] keep_*_days) still applies
to what stays.
"""

from django.core.management.base import BaseCommand, CommandError

from apps.photos.indeximg import photo_ingest_for_library
from apps.photos.models import SCREENSHOTS, Library, refresh_photo_matviews
from apps.photos.tasks import index_new


class Command(BaseCommand):
    help = "Ingest every library's Ingest folder, or the libraries named; --move takes the files out of Ingest."

    def add_arguments(self, parser):
        parser.add_argument("--library", type=int, action="append", metavar="ID",
                            help="a library's id (Photos › Libraries, or the admin); repeat for more. Default: all")
        parser.add_argument("--move", action="store_true",
                            help="each file imported leaves Ingest (for a one-off import of existing photos)")

    def handle(self, *args, library=None, move=False, **options):
        libraries = Library.objects.all()  # both kinds
        if library:
            libraries = libraries.filter(id__in=library)
            missing = set(library) - set(libraries.values_list("id", flat=True))
            if missing:
                raise CommandError(f"No library with id {', '.join(map(str, sorted(missing)))}")
        new, busy = [], []
        for lib in libraries.select_related("owner").order_by("id"):
            photos = photo_ingest_for_library(lib, lib.owner, refresh_matviews=False, move=move)
            if photos is None:
                busy.append(lib.name)
                continue
            self.stdout.write(f"{lib.name} (id {lib.id}): {len(photos)} new"
                              + (f"; {len(lib.refused)} can't be opened (see above)" if lib.refused else ""))
            if lib.kind != SCREENSHOTS:  # screenshots get no indexing
                new.extend(photos)
        refresh_photo_matviews()
        index_new(new)
        if busy:
            raise CommandError(f"Being ingested already, so skipped: {', '.join(busy)}. Run it again once that's done.")
