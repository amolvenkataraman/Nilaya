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
    busy = []  # libraries another ingest is working on: left to it
    for library in libraries:
        logger.info(f"Ingesting photos for library {library.name} (ID: {library.id})")
        task_user = user if user_id else library.owner
        new_photos = photo_ingest_for_library(library, task_user, False)
        if new_photos is None:
            busy.append(library.name)
            continue
        if library.kind != SCREENSHOTS:  # screenshots get no AI indexing
            all_new_photos.extend(new_photos)
        if new_photos:
            per_user.setdefault(task_user, []).append((library, len(new_photos)))

    logger.info("Refreshing photo location cache materialized view")
    refresh_photo_matviews()

    if getattr(settings, 'PHOTOS_AI_INDEX_ON_INGEST', False) and all_new_photos:
        new_photo_ids = [str(p.id) for p in all_new_photos]
        logger.info(f"Triggering AI indexing for {len(new_photo_ids)} newly ingested photos")
        ai_index_photos.delay(new_photo_ids)

    for who, parts in per_user.items():
        photos = sum(n for library, n in parts if library.kind != SCREENSHOTS)
        shots = sum(n for library, n in parts if library.kind == SCREENSHOTS)
        counts = [f"{n} new {what}{'s' if n != 1 else ''}" for n, what in ((photos, "photo"), (shots, "screenshot")) if n]
        notify(who, f"Ingest finished: {' and '.join(counts)}", ", ".join(f"{n} in {library.name}" for library, n in parts),
               source="Photos", url="/photos" if photos else "/photos/screenshots")
    if user_id and not per_user:
        notify(user, "Ingest finished: nothing new", "No new files were found in your Ingest folders."
               + (f" {', '.join(busy)} {'was' if len(busy) == 1 else 'were'} already being ingested; that run adds"
                  " what's new there." if busy else ""),
               source="Photos", url="/photos", priority=0)

    logger.info("Photo ingestion and location cache refresh complete.")


FILE_STEPS = ("duplicates", "quality")  # cheap first: a crash in a model can't cost them
PICTURE_STEPS = ("objects", "faces")  # one decode per photo for both (photos/AI/pipeline.py)


@shared_task
def ai_index_photos(photo_ids):
    """md5 (duplicates), blur score (quality), object tags and faces for these photos. Each step runs on its own: one
    that fails (a missing library or model, a bug) is logged and the others still run. Routed to the "ai" queue
    (settings CELERY_TASK_ROUTES)."""
    from apps.photos.AI import pipeline

    photos = list(Photo.objects.filter(id__in=photo_ids).select_related("library"))
    logger.info(f"Running AI indexing on {len(photos)} photos")

    failed = []
    for step in FILE_STEPS:
        try:
            importlib.import_module(f"apps.photos.AI.{step}").run(photos)
        except Exception:
            logger.exception(f"AI indexing: the {step} step failed; the other steps still run")
            failed.append(step)
    failed += sorted(pipeline.run(photos, PICTURE_STEPS))

    logger.info("AI indexing complete." + (f" Failed: {', '.join(failed)}." if failed else ""))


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


@shared_task
def group_faces(user_id):
    """Group the faces an account sees into its people: after it was given a library. On the "ai" queue."""
    from apps.photos import people
    user = User.objects.filter(id=user_id, is_active=True).first()
    if user is not None:
        people.update(user)
