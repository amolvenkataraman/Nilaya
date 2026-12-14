"""A person's cover is the best of their faces (people.best_cover), re-picked as faces come, unless the account chose
one (cover_chosen)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('photos', '0039_hex_colours'),
    ]

    operations = [
        migrations.AddField(
            model_name='person',
            name='cover_chosen',
            field=models.BooleanField(default=False),
        ),
    ]
