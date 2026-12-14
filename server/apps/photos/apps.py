from django.apps import AppConfig


def _library_given(instance, created, **kw):
    """Someone was given a library: the faces in it are grouped into their people (photos/people.py)."""
    if created:
        from django.db import transaction

        from .tasks import group_faces
        transaction.on_commit(lambda: group_faces.delay(instance.user_id))


class PhotosConfig(AppConfig):
    name = "apps.photos"

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import imaging
        imaging.register()  # Pillow opens HEIF (.heic, .heif, .hif) everywhere: ingest, thumbnails, AI
        from .cache import bump
        from .models import LibraryMember, Photo
        # Any photo change makes the cached library aggregates stale (photos/cache.py).
        post_save.connect(lambda **kw: bump(), sender=Photo, weak=False, dispatch_uid="photos-cache-save")
        post_delete.connect(lambda **kw: bump(), sender=Photo, weak=False, dispatch_uid="photos-cache-delete")
        post_save.connect(_library_given, sender=LibraryMember, dispatch_uid="photos-faces-library-given")

        from . import receivers
        receivers.connect()
