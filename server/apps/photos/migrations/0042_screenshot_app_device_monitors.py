"""A screenshot's app, device and monitors are stored (photos/models.py, photos/screenshots/screens.py). The ones
already there get their app from their name and their device from their size and EXIF here; their monitors (and
the bigger thumbnail) come when `manage.py screenshot_thumbnails` makes their thumbnails again.
Postgres adds the columns in place; SQLite (local testing) rebuilds the table, so its two plain views are dropped
around the rebuild and made again as they were (0037)."""

import importlib

from django.db import migrations, models

_views = importlib.import_module("apps.photos.migrations.0037_screenshots")

BATCH = 2000


def fill(apps, schema_editor):
    from apps.photos.screenshots.detect import app_from_name
    from apps.photos.screenshots.screens import device
    Photo = apps.get_model("photos", "Photo")
    rows = []
    shots = Photo.objects.filter(kind=1).only("id", "filepath", "width", "height", "photo_exif_tags")
    for photo in shots.iterator(BATCH):
        software = (photo.photo_exif_tags or {}).get("Software")
        photo.app, photo.device = app_from_name(photo.filepath), device(photo.width, photo.height, software)
        rows.append(photo)
        if len(rows) == BATCH:
            Photo.objects.bulk_update(rows, ["app", "device"])
            rows = []
    Photo.objects.bulk_update(rows, ["app", "device"])


class Migration(migrations.Migration):

    dependencies = [
        ('photos', '0041_whole_blur_scores'),
    ]

    operations = [
        migrations.RunPython(_views._sqlite(*_views.DROP_VIEWS), _views._sqlite(_views.LITE_PLACES, _views.LITE_DAILY)),
        migrations.AddField(
            model_name='photo',
            name='app',
            field=models.CharField(blank=True, db_index=True, default='', max_length=64),
        ),
        migrations.AddField(
            model_name='photo',
            name='device',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='photo',
            name='monitors',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.RunPython(_views._sqlite(_views.LITE_PLACES, _views.LITE_DAILY), _views._sqlite(*_views.DROP_VIEWS)),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
