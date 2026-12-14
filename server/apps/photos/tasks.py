import importlib

from celery import shared_task
from celery.utils.log import get_task_logger
from django.conf import settings

from apps.photos.models import *
from nilaya.users.models import ComptechUser
from apps.photos.indeximg import photo_ingest_for_album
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
            user = ComptechUser.objects.get(id=user_id)
        except ComptechUser.DoesNotExist:
            logger.error(f"User with ID {user_id} does not exist.")
            return
        # Owner/editor only, of every kind of library: one Ingest brings in photos and screenshots alike.
        album_subs = Album_Subscriber.all_kinds.filter(user=user, subscribe_type__in=[0, 1]).select_related("album")
        albums = [i.album for i in album_subs]
    else:
        albums = list(Album.objects.all())  # every kind: Album has no photos-only manager

    all_new_photos = []
    per_user = {}  # who to tell: the user who started it, else each album's owner -> [(album, count)]
    busy = []  # albums another ingest is working on: left to it
    for album in albums:
        logger.info(f"Ingesting photos for album {album.name} (ID: {album.id})")
        task_user = user if user_id else album.owner
        new_photos = photo_ingest_for_album(album, task_user, False)
        if new_photos is None:
            busy.append(album.name)
            continue
        if album.kind != SCREENSHOTS:  # screenshots get no AI indexing
            all_new_photos.extend(new_photos)
        if new_photos:
            per_user.setdefault(task_user, []).append((album, len(new_photos)))

    logger.info("Refreshing photo location cache materialized view")
    refresh_photo_location_cache()

    if getattr(settings, 'PHOTOS_AI_INDEX_ON_INGEST', False) and all_new_photos:
        new_photo_ids = [str(p.id) for p in all_new_photos]
        logger.info(f"Triggering AI indexing for {len(new_photo_ids)} newly ingested photos")
        ai_index_photos.delay(new_photo_ids)

    for who, parts in per_user.items():
        photos = sum(n for album, n in parts if album.kind != SCREENSHOTS)
        shots = sum(n for album, n in parts if album.kind == SCREENSHOTS)
        counts = [f"{n} new {what}{'s' if n != 1 else ''}" for n, what in ((photos, "photo"), (shots, "screenshot")) if n]
        notify(who, f"Ingest finished: {' and '.join(counts)}", ", ".join(f"{n} in {album.name}" for album, n in parts),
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

    photos = list(Photo.objects.filter(id__in=photo_ids).select_related("album"))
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
def find_faces(album_ids=None):
    """Look for faces in the photos and videos not looked at yet, in these libraries (default: every library with
    face scanning on), then group them into each account's people (the step's finish). Nightly (catching up on
    libraries the AI install hadn't seen yet) and when a library's face scanning is switched on. On the "ai" queue."""
    from apps.photos.AI import faces, pipeline
    if faces.missing():
        return
    albums = Album.objects.filter(faces=True)
    if album_ids is not None:
        albums = albums.filter(id__in=album_ids)
    photos = list(Photo.objects.filter(album__in=albums).filter(faces.not_done()).select_related("album"))
    if photos:
        pipeline.run(photos, ["faces"])


@shared_task
def group_faces(user_id):
    """Group the faces an account sees into its people: after it was given a library. On the "ai" queue."""
    from apps.photos import people
    user = ComptechUser.objects.filter(id=user_id, is_active=True).first()
    if user is not None:
        people.update(user)
