from django.apps import AppConfig


class PhotosConfig(AppConfig):
    name = "apps.photos"

    def ready(self):
        from . import imaging
        imaging.register()  # Pillow opens HEIF (.heic, .heif, .hif) everywhere: ingest, thumbnails, AI
