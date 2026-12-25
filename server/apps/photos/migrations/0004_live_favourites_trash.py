"""Live Photos and motion photos (photos/live.py), files that can't be opened (photos/broken.py), favourites and
captions (favourites.py, captions.py), indexes over originals and RAWs, and Trash (photos/trash.py), for which the photo
views are made again without what is in it."""

from importlib import import_module

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

views = import_module("apps.photos.migrations.0002_views")


def remake(apps, schema_editor):
    views.drop(apps, schema_editor)
    views.create(apps, schema_editor, trash=True)


def back(apps, schema_editor):
    views.drop(apps, schema_editor)
    views.create(apps, schema_editor)


def index(name, *fields, only):
    return migrations.AddIndex("photo", models.Index(fields=fields, name=name, condition=models.Q(only)))


class Migration(migrations.Migration):

    dependencies = [
        ("photos", "0003_library_keep_days"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField("library", "refused", models.JSONField(blank=True, default=list)),
        migrations.AddField("photo", "live_filepath", models.CharField(blank=True, max_length=512, null=True)),
        migrations.AddField("photo", "live_md5", models.CharField(blank=True, max_length=32, null=True)),
        migrations.AddField("photo", "motion_start", models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField("photo", "motion_size", models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField("photo", "content_id", models.CharField(blank=True, max_length=64, null=True)),
        migrations.AddField("photo", "caption", models.TextField(blank=True, null=True)),
        migrations.AddField("photo", "trashed_at", models.DateTimeField(blank=True, null=True)),
        index("photo_orig_idx", "library", "orig_filepath", only=("orig_filepath__isnull", False)),
        index("photo_raw_idx", "library", "raw_filepath", only=("raw_filepath__isnull", False)),
        index("photo_content_id_idx", "content_id", only=("content_id__isnull", False)),
        index("photo_captioned_idx", "library", only=("caption__gt", "")),
        index("photo_trashed_idx", "trashed_at", only=("trashed_at__isnull", False)),
        migrations.CreateModel(
            name="Favourite",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("photo", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="photos.photo")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("user", "photo"), name="photos_favourite_uniq")],
            },
        ),
        migrations.RunPython(remake, back),
    ]
