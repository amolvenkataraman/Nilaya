"""Trash (photos/trash.py): when a photo was put there, an index over just those, and the photo views made again
without them."""

from importlib import import_module

from django.db import migrations, models

views = import_module("apps.photos.migrations.0002_views")


def remake(apps, schema_editor):
    views.drop(apps, schema_editor)
    views.create(apps, schema_editor, trash=True)


def back(apps, schema_editor):
    views.drop(apps, schema_editor)
    views.create(apps, schema_editor)


class Migration(migrations.Migration):

    dependencies = [
        ('photos', '0007_library_refused'),
    ]

    operations = [
        migrations.AddField(
            model_name='photo',
            name='trashed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name='photo',
            index=models.Index(condition=models.Q(('trashed_at__isnull', False)), fields=['trashed_at'], name='photo_trashed_idx'),
        ),
        migrations.RunPython(remake, back),
    ]
