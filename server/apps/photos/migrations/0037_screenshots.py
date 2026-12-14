"""Screenshots: Album.kind, Album.screenshots_to and Photo.kind, the photos-only default managers, the Screenshot
proxy and the review list (ScreenshotCandidate); Album.location unique (two libraries never share a folder).

The two photo views read photos_photo directly (no manager), so they get `kind = 0` here: the heat map and the
per-day counts never count a screenshot. Postgres materialized views are recreated with their unique indexes; the
SQLite views are dropped around the table rebuild (as in 0024) and recreated."""

import importlib

import django.db.models.deletion
import django.db.models.manager
from django.conf import settings
from django.db import migrations, models

from nilaya.db_compat import PostgresOnly

_places = importlib.import_module("apps.photos.migrations.0029_location_cache_broken_gps")
_daily = importlib.import_module("apps.photos.migrations.0036_daily_day_starts_at_5")


def _only_photos(sql, old, new):
    assert sql.count(old) == 1, old
    return sql.replace(old, new)


PG_PLACES = _only_photos(_places.PG_FORWARD, "WHERE NOT photos_photo.hidden AND",
                         "WHERE photos_photo.kind = 0 AND NOT photos_photo.hidden AND")
PG_DAILY = _only_photos(_daily.PG_FORWARD, "WHERE NOT hidden AND", "WHERE kind = 0 AND NOT hidden AND")
LITE_PLACES = _only_photos(_places.SQLITE_NEW, "WHERE NOT hidden AND", "WHERE kind = 0 AND NOT hidden AND")
LITE_DAILY = _only_photos(_daily.SQLITE_NEW, "WHERE NOT hidden AND", "WHERE kind = 0 AND NOT hidden AND")


def _sqlite(*sql):
    def run(apps, schema_editor):
        if schema_editor.connection.vendor == "sqlite":
            for statement in sql:
                schema_editor.execute(statement)
    return run


DROP_VIEWS = ("DROP VIEW IF EXISTS photos_photo_location_cache", "DROP VIEW IF EXISTS photos_photo_daily")


def _no_shared_folders(apps, schema_editor):
    """Album.location becomes unique: say which libraries share a folder rather than fail on the index."""
    from django.db.models import Count
    Album = apps.get_model("photos", "Album")
    shared = list(Album.objects.values("location").annotate(n=Count("id")).filter(n__gt=1)
                  .values_list("location", flat=True))
    if shared:
        raise RuntimeError("Libraries share a folder; give each its own (Django admin › Albums) and migrate again: "
                           + ", ".join(shared))


class Migration(migrations.Migration):

    dependencies = [
        ('photos', '0036_daily_day_starts_at_5'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(_sqlite(*DROP_VIEWS), _sqlite(_places.SQLITE_NEW, _daily.SQLITE_NEW)),
        migrations.CreateModel(
            name='ScreenshotCandidate',
            fields=[
                ('photo', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='screenshot_review', serialize=False, to='photos.photo')),
                ('reason', models.CharField(max_length=64)),
                ('verdict', models.PositiveSmallIntegerField(blank=True, choices=[(0, 'Kept as a photo'), (1, 'Moved to screenshots')], null=True)),
            ],
        ),
        migrations.CreateModel(
            name='Screenshot',
            fields=[
            ],
            options={
                'proxy': True,
                'indexes': [],
                'constraints': [],
            },
            bases=('photos.photo',),
            managers=[
                ('objects', django.db.models.manager.Manager()),
                ('all_kinds', django.db.models.manager.Manager()),
            ],
        ),
        migrations.AlterModelOptions(
            name='album_subscriber',
            options={'base_manager_name': 'all_kinds', 'ordering': ['album_id']},
        ),
        migrations.AlterModelOptions(
            name='photo',
            options={'base_manager_name': 'all_kinds'},
        ),
        migrations.AlterModelManagers(
            name='album_subscriber',
            managers=[
                ('objects', django.db.models.manager.Manager()),
                ('all_kinds', django.db.models.manager.Manager()),
            ],
        ),
        migrations.AlterModelManagers(
            name='photo',
            managers=[
                ('objects', django.db.models.manager.Manager()),
                ('all_kinds', django.db.models.manager.Manager()),
            ],
        ),
        migrations.AddField(
            model_name='album',
            name='kind',
            field=models.CharField(choices=[('photos', 'Photos'), ('screenshots', 'Screenshots')], default='photos', max_length=16),
        ),
        migrations.AddField(
            model_name='album',
            name='screenshots_to',
            field=models.ForeignKey(blank=True, limit_choices_to={'kind': 'screenshots'}, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='screenshots_from', to='photos.album'),
        ),
        migrations.AddField(
            model_name='photo',
            name='kind',
            field=models.PositiveSmallIntegerField(choices=[(0, 'Photo'), (1, 'Screenshot')], default=0),
        ),
        migrations.AddIndex(
            model_name='photo',
            index=models.Index(fields=['kind', 'date_taken', 'id'], name='photo_kind_date_idx'),
        ),
        migrations.RunPython(_no_shared_folders, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='album',
            name='location',
            field=models.CharField(max_length=128, unique=True),
        ),
        PostgresOnly(migrations.RunSQL(PG_PLACES, _places.PG_FORWARD)),
        PostgresOnly(migrations.RunSQL(PG_DAILY, _daily.PG_FORWARD)),
        migrations.RunPython(_sqlite(LITE_PLACES, LITE_DAILY), _sqlite(*DROP_VIEWS)),
    ]
