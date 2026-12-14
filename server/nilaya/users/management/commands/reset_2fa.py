"""Turns off someone's two-step sign-in from the server's shell: for when the only admin lost their phone and
recovery codes (staff can also do it in the admin: Users > select > Reset two-step sign-in)."""

from django.core.management.base import BaseCommand, CommandError

from nilaya.users import two_factor
from nilaya.users.models import ComptechUser


class Command(BaseCommand):
    help = "Turn off two-step sign-in for a user (they're notified, and can turn it on again in Settings)"

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        try:
            user = ComptechUser.objects.get_by_natural_key(username)
        except ComptechUser.DoesNotExist:
            raise CommandError(f"No user {username}") from None
        done = two_factor.turn_off(user, by="The server's admin")
        self.stdout.write(f"Two-step sign-in turned off for {user.username}." if done else f"{user.username} didn't have it on.")
