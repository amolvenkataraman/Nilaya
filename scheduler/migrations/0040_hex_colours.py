"""Colours become lowercase #rrggbb (CSS names, #rgb, #rrggbbaa, rgb() converted; unparseable ones get the
field's default and are printed). Only #rrggbb is accepted from now on (Comptech.colours). The calendar and
subscriber columns shrink from 16 to 7 characters after the conversion, so no stored value is too long for them."""

import django.core.validators
from django.db import migrations, models

from Comptech.colours import hex_migration


class Migration(migrations.Migration):

    dependencies = [
        ('scheduler', '0039_todo_list_indexes'),
    ]

    operations = [
        migrations.RunPython(hex_migration("scheduler", {
            "Calendar": ["colour"], "Subscriber": ["colour"], "EventCategory": ["colour"], "Event": ["colour"],
            "Todo": ["colour"]}), migrations.RunPython.noop),
        migrations.AlterField(
            model_name='calendar',
            name='colour',
            field=models.CharField(default='#000000', max_length=7, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.AlterField(
            model_name='event',
            name='colour',
            field=models.CharField(blank=True, max_length=7, null=True, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.AlterField(
            model_name='eventcategory',
            name='colour',
            field=models.CharField(blank=True, default='', max_length=7, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.AlterField(
            model_name='subscriber',
            name='colour',
            field=models.CharField(blank=True, default=None, max_length=7, null=True, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
        migrations.AlterField(
            model_name='todo',
            name='colour',
            field=models.CharField(blank=True, default='', max_length=7, validators=[django.core.validators.RegexValidator('^#[0-9a-f]{6}\\Z', 'Colours look like #rrggbb (lowercase).')]),
        ),
    ]
