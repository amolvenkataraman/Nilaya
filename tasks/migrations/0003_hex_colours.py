"""Colours become lowercase #rrggbb (CSS names, #rgb, #rrggbbaa, rgb() converted; unparseable ones get the
field's default and are printed). Only #rrggbb is accepted from now on (Comptech.colours)."""

import django.core.validators
from django.db import migrations, models

from Comptech.colours import hex_migration


class Migration(migrations.Migration):

    dependencies = [
        ('tasks', '0002_project_reminders'),
    ]

    operations = [
        migrations.AlterField(
            model_name='label',
            name='colour',
            field=models.CharField(blank=True, default='', max_length=7, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.AlterField(
            model_name='project',
            name='colour',
            field=models.CharField(blank=True, default='', max_length=7, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.RunPython(hex_migration("tasks", {"Project": ["colour"], "Label": ["colour"]}), migrations.RunPython.noop),
    ]
