"""The photo views: per-spot counts for the heat map and per-day counts (apps/photos/sql/). Materialized views on
PostgreSQL (refreshed by apps.photos.models.refresh_photo_matviews), plain views on SQLite (the local test instance).
Written by hand; tools/v3_migrations.py keeps it after the generated migrations."""

from pathlib import Path

from django.conf import settings
from django.db import migrations

SQL = Path(__file__).resolve().parent.parent / "sql"
VIEWS = ("location_cache", "daily")


def create(apps, schema_editor, trash=False):
    """trash=False: without the views' trashed_at test, a column that only comes with 0004_live_favourites_trash."""
    vendor = "postgres" if schema_editor.connection.vendor == "postgresql" else "sqlite"
    for view in VIEWS:
        sql = (SQL / f"{view}.{vendor}.sql").read_text().replace("{time_zone}", settings.TIME_ZONE)
        schema_editor.execute(sql if trash else sql.replace(" AND trashed_at IS NULL", ""))


def drop(apps, schema_editor):
    kind = "MATERIALIZED VIEW" if schema_editor.connection.vendor == "postgresql" else "VIEW"
    for view in VIEWS:
        schema_editor.execute(f"DROP {kind} IF EXISTS photos_photo_{view}")


class Migration(migrations.Migration):

    dependencies = [("photos", "0001_initial")]

    operations = [migrations.RunPython(create, drop)]
