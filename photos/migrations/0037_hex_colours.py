"""Colours become lowercase #rrggbb (CSS names, #rgb, #rrggbbaa, rgb() converted; unparseable ones get the
field's default and are printed). Only #rrggbb is accepted from now on (Comptech.colours)."""

import django.core.validators
from django.db import migrations, models

from Comptech.colours import hex_migration


class Migration(migrations.Migration):

    dependencies = [
        ('photos', '0036_daily_day_starts_at_5'),
    ]

    operations = [
        migrations.AlterField(
            model_name='photo',
            name='main_color',
            field=models.CharField(blank=True, max_length=7, null=True, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.RunPython(hex_migration("photos", {"Photo": ["main_color"]}), migrations.RunPython.noop),
    ]
