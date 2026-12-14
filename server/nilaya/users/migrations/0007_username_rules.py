# Usernames: lowercase a-z and 0-9 only (nilaya.users.models.UsernameValidator), because they become addresses
# (username@domain) once servers federate. Sign-in folds what's typed to lowercase, so existing usernames with
# capitals are lowercased here, or their owners couldn't sign in. Both kinds left over are listed in the
# migration's output for an admin to rename (the admin's user page): one with other characters (amol.v, cat_2)
# still signs in; one whose lowercase is another's username (Amol beside amol) can't until it's renamed.

import re

import nilaya.users.models
from django.db import migrations, models


def lowercase_usernames(apps, schema_editor):
    User = apps.get_model("users", "ComptechUser")
    taken = set(User.objects.values_list("username", flat=True))
    left = []
    for user in User.objects.exclude(username__regex=r"^[a-z0-9]+$").order_by("username"):
        lower = user.username.lower()
        if lower != user.username and lower not in taken:
            taken.discard(user.username)
            taken.add(lower)
            user.username = lower
            user.save(update_fields=["username"])
        if not re.fullmatch(r"[a-z0-9]+", user.username, re.ASCII):
            left.append(user.username)
    if left:
        print(f"\n  These usernames don't follow the new rule ({nilaya.users.models.USERNAME_RULE}); they still sign in, "
              f"but rename them before federating: {', '.join(left)}")


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0006_preferences'),
    ]

    operations = [
        migrations.AlterModelManagers(
            name='comptechuser',
            managers=[
                ('objects', nilaya.users.models.ComptechUserManager()),
            ],
        ),
        migrations.AlterField(
            model_name='comptechuser',
            name='username',
            field=models.CharField(error_messages={'unique': 'That username is already taken.'}, help_text='Usernames are lowercase letters and digits only (a-z, 0-9).', max_length=150, unique=True, validators=[nilaya.users.models.UsernameValidator()], verbose_name='username'),
        ),
        migrations.RunPython(lowercase_usernames, migrations.RunPython.noop),
    ]
