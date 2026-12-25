import importlib

from celery import shared_task
from celery.utils.log import get_task_logger
from django.conf import settings

from apps.photos.models import *
from nilaya.users.models import User
from apps.photos.indeximg import photo_ingest_for_library
from nilaya.notifications.service import notify

logger = get_task_logger(__name__)


@shared_task(ignore_result=True)
def refresh_photo_views(views):
    """Coalesced refresh queued by photos.cache.schedule_matview_refresh."""
    from apps.photos.cache import run_scheduled_refresh
    run_scheduled_refresh(views)


@shared_task
def ingest_all_photos(user_id=None):
    if user_id:
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            logger.error(f"User with ID {user_id} does not exist.")
            return
        # Owner/editor only, of every kind of library: one Ingest brings in photos and screenshots alike.
        library_subs = LibraryMember.all_kinds.filter(user=user).editing().select_related("library")
        libraries = [i.library for i in library_subs]
    else:
        libraries = list(Library.objects.all())  # every kind: Library has no photos-only manager

    all_new_photos = []
    per_user = {}  # who to tell: the user who started it, else each library's owner -> [(library, count)]
    refused = {}  # who to tell -> how many files can't be opened: new ones, and all of them when someone asked
    busy = []  # libraries another ingest is working on: left to it
    for library in libraries:
        logger.info(f"Ingesting photos for library {library.name} (ID: {library.id})")
        task_user = user if user_id else library.owner
        known = {f["name"] for f in library.refused}
        new_photos = photo_ingest_for_library(library, task_user, False)
        if new_photos is None:
            busy.append(library.name)
            continue
        cant = sum(bool(user_id) or f["name"] not in known for f in library.refused)
        if cant:
            refused[task_user] = refused.get(task_user, 0) + cant
        if library.kind != SCREENSHOTS:  # screenshots get no AI indexing
            all_new_photos.extend(new_photos)
        if new_photos:
            per_user.setdefault(task_user, []).append((library, len(new_photos)))

    logger.info("Refreshing photo location cache materialized view")
    refresh_photo_matviews()

    index_new(all_new_photos)

    for who, parts in per_user.items():
        photos = sum(n for library, n in parts if library.kind != SCREENSHOTS)
        shots = sum(n for library, n in parts if library.kind == SCREENSHOTS)
        counts = [f"{n} new {what}{'s' if n != 1 else ''}" for n, what in ((photos, "photo"), (shots, "screenshot")) if n]
        notify(who, f"Ingest finished: {' and '.join(counts)}",
               ", ".join(f"{n} in {library.name}" for library, n in parts) + _cant_open(refused.pop(who, 0), ". "),
               source="Photos", url="/photos" if photos else "/photos/screenshots")
    if user_id and not per_user:
        cant = refused.pop(user, 0)
        nothing = "No photos came in." if cant else "No new files were found in your Ingest folders."
        notify(user, "Ingest finished: nothing new", nothing
               + (f" {', '.join(busy)} {'was' if len(busy) == 1 else 'were'} already being ingested; that run adds"
                  " what's new there." if busy else "") + _cant_open(cant, " "),
               source="Photos", url="/photos/libraries" if cant else "/photos", priority=0)
    for who, n in refused.items():
        notify(who, "Some files can't be opened", _cant_open(n), source="Photos", url="/photos/libraries")

    logger.info("Photo ingestion and location cache refresh complete.")


def _cant_open(n, before=""):
    """What an ingest's notification says about files that stayed in Ingest (photos/broken.py); "" for none."""
    if not n:
        return ""
    return f"{before}{n} file{'s' if n != 1 else ''} can't be opened and stayed in Ingest: Photos › Libraries says why."


def index_new(photos):
    """After an ingest: md5 and blur on the main queue, always; object tags and faces on the "ai" queue only when
    [photos] index_on_ingest is on, so an install without the AI worker never piles up tasks nobody takes."""
    ids = [str(p.id) for p in photos]
    if not ids:
        return
    index_files.delay(ids)
    if getattr(settings, 'PHOTOS_AI_INDEX_ON_INGEST', False):
        logger.info(f"Triggering AI indexing for {len(ids)} newly ingested photos")
        ai_index_photos.delay(ids)


FILE_STEPS = ("duplicates", "quality")  # cheap first: a crash in a model can't cost them
PICTURE_STEPS = ("objects", "faces")  # one decode per photo for both (photos/AI/pipeline.py)


@shared_task
def index_files(photo_ids):
    """md5 (duplicates) and blur score (quality) for these photos: cheap, no models, so on the main queue where every
    install has a worker. Each step runs on its own: one that fails is logged and the other still runs."""
    photos = list(Photo.objects.filter(id__in=photo_ids).select_related("library"))
    failed = []
    for step in FILE_STEPS:
        try:
            importlib.import_module(f"apps.photos.AI.{step}").run(photos)
        except Exception:
            logger.exception(f"Indexing: the {step} step failed; the other step still runs")
            failed.append(step)
    logger.info(f"Duplicates and blur for {len(photos)} photos done." + (f" Failed: {', '.join(failed)}." if failed else ""))


@shared_task
def ai_index_photos(photo_ids):
    """Object tags and faces for these photos (each on its own: a missing model is logged and the other still runs).
    Routed to the "ai" queue (settings CELERY_TASK_ROUTES); md5 and blur are index_files, on the main queue."""
    from apps.photos.AI import pipeline

    photos = list(Photo.objects.filter(id__in=photo_ids).select_related("library"))
    logger.info(f"Running AI indexing on {len(photos)} photos")
    failed = sorted(pipeline.run(photos, PICTURE_STEPS))
    logger.info("AI indexing complete." + (f" Failed: {', '.join(failed)}." if failed else ""))


@shared_task(ignore_result=True)
def find_faces_nightly():
    """Beat's nightly faces run (catching up on libraries the AI install hadn't seen yet), on the main queue: it queues
    find_faces on the "ai" queue only when this server can run faces and a library has them on. Without that check, an
    install with no AI worker gained one unread message a night in Redis."""
    from apps.photos.AI import faces
    if faces.missing() or not Library.objects.filter(faces=True).exists():
        return
    find_faces.delay()


@shared_task
def find_faces(library_ids=None):
    """Look for faces in the photos and videos not looked at yet, in these libraries (default: every library with
    face scanning on), then group them into each account's people (the step's finish). Nightly (catching up on
    libraries the AI install hadn't seen yet) and when a library's face scanning is switched on. On the "ai" queue."""
    from apps.photos.AI import faces, pipeline
    if faces.missing():
        return
    libraries = Library.objects.filter(faces=True)
    if library_ids is not None:
        libraries = libraries.filter(id__in=library_ids)
    photos = list(Photo.objects.filter(library__in=libraries).filter(faces.not_done()).select_related("library"))
    if photos:
        pipeline.run(photos, ["faces"])


@shared_task(ignore_result=True)
def empty_old_trash():
    """Beat's daily run: delete for good what has been in Trash for its days (photos/trash.py)."""
    from apps.photos import trash
    gone = trash.purge(trash.expired())
    logger.info(f"Deleted {gone} photos whose days in Trash were over.")


@shared_task
def group_faces(user_id):
    """Group the faces an account sees into its people: after it was given a library. On the "ai" queue."""
    from apps.photos import people
    user = User.objects.filter(id=user_id, is_active=True).first()
    if user is not None:
        people.update(user)
