from celery import shared_task
from celery.utils.log import get_task_logger
from django.conf import settings

from photos.models import *
from users.models import ComptechUser
from photos.indeximg import photo_ingest_for_album
from notifications.service import notify

logger = get_task_logger(__name__)


@shared_task(ignore_result=True)
def refresh_photo_views(views):
    """Coalesced refresh queued by photos.cache.schedule_matview_refresh."""
    from photos.cache import run_scheduled_refresh
    run_scheduled_refresh(views)


@shared_task
def ingest_all_photos(user_id=None):
    if user_id:
        try:
            user = ComptechUser.objects.get(id=user_id)
        except ComptechUser.DoesNotExist:
            logger.error(f"User with ID {user_id} does not exist.")
            return
        album_subs = user.album_subscribed.filter(subscribe_type__in=[0, 1])  # owner/editor only
        albums = [i.album for i in album_subs]
    else:
        albums = list(Album.objects.all())

    all_new_photos = []
    per_user = {}  # who to tell: the user who started it, else each album's owner
    busy = []  # albums another ingest is working on: left to it
    for album in albums:
        logger.info(f"Ingesting photos for album {album.name} (ID: {album.id})")
        task_user = user if user_id else album.owner
        new_photos = photo_ingest_for_album(album, task_user, False)
        if new_photos is None:
            busy.append(album.name)
            continue
        all_new_photos.extend(new_photos)
        if new_photos:
            per_user.setdefault(task_user, []).append(f"{len(new_photos)} in {album.name}")

    logger.info("Refreshing photo location cache materialized view")
    refresh_photo_location_cache()

    if getattr(settings, 'PHOTOS_AI_INDEX_ON_INGEST', False) and all_new_photos:
        new_photo_ids = [str(p.id) for p in all_new_photos]
        logger.info(f"Triggering AI indexing for {len(new_photo_ids)} newly ingested photos")
        ai_index_photos.delay(new_photo_ids)

    for who, parts in per_user.items():
        total = sum(int(p.split(" ", 1)[0]) for p in parts)
        notify(who, f"Ingest finished: {total} new photo{'s' if total != 1 else ''}", ", ".join(parts),
               source="Photos", url="/photos")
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
    that fails (a missing library or model, a bug) is logged and the others still run. Routed to the "ai" queue,
    which one worker process serves (Comptech.sh): the face models alone take ~1 GB."""
    import importlib

    from photos.AI import pipeline

    photos = list(Photo.objects.filter(id__in=photo_ids))
    logger.info(f"Running AI indexing on {len(photos)} photos")

    failed = []
    for step in FILE_STEPS:
        try:
            importlib.import_module(f"photos.AI.{step}").run(photos)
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
    from photos.AI import faces, pipeline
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
    from photos import people
    user = ComptechUser.objects.filter(id=user_id, is_active=True).first()
    if user is not None:
        people.update(user)
