"""Colours become lowercase #rrggbb (CSS names, #rgb, #rrggbbaa, rgb() converted; unparseable ones get the
field's default and are printed). Only #rrggbb is accepted from now on (Comptech.colours)."""

import django.core.validators
from django.db import migrations, models

from Comptech.colours import hex_migration


class Migration(migrations.Migration):

    dependencies = [
        ('habits', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='habit',
            name='colour',
            field=models.CharField(blank=True, default='', max_length=7, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.RunPython(hex_migration("habits", {"Habit": ["colour"]}), migrations.RunPython.noop),
    ]
