import re
import uuid

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import RegexValidator
from django.db import models
from django.utils.deconstruct import deconstructible

USERNAME_RULE = "Usernames are lowercase letters and digits only (a-z, 0-9)"


@deconstructible
class UsernameValidator(RegexValidator):
    """Usernames become addresses (username@domain) once servers federate, where another server keeps them: only
    a-z and 0-9, so there's no @, +, look-alike letters or two names differing in case. Typed capitals are folded
    to lowercase (ComptechUser.normalize_username) rather than refused."""
    regex = r"^[a-z0-9]+\Z"
    message = USERNAME_RULE + "."
    flags = re.ASCII


class ComptechUserManager(UserManager):
    def get_by_natural_key(self, username):
        # Sign-in (browser, phones, DAV) finds "Amol" as amol: every username is stored lowercase.
        return super().get_by_natural_key(username.strip().lower() if isinstance(username, str) else username)


# Create your models here.
class UserGroup(models.Model):
    name = models.CharField(max_length=32)
    description = models.CharField(max_length=512, default="No description")
    picture = models.ImageField(upload_to="media/users/group_pictures", null=True, blank=True)
    priority = models.IntegerField(default=1)
    public = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.name}"
    
class ComptechUser(AbstractUser):
    username_validator = UsernameValidator()

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name='ID')
    username = models.CharField(
        "username", max_length=150, unique=True, validators=[username_validator], help_text=USERNAME_RULE + ".",
        error_messages={"unique": "That username is already taken."},
    )
    description = models.CharField(max_length=512, default="No description")
    birthday = models.DateField(null=True, blank=True)
    timezone = models.CharField(max_length=32, default='Canada/Eastern')
    profile_picture = models.ImageField(upload_to="users/profile_pictures", default='profile_picture.png')
    friends = models.ManyToManyField("self", related_name='user_friends', blank=True)
    user_groups = models.ManyToManyField(UserGroup, blank=True)
    newuser = models.BooleanField(default=True)
    preferences = models.JSONField(default=dict, blank=True)  # only what the user changed; users.preferences has the defaults

    REQUIRED_FIELDS = ['first_name', 'last_name', 'password']

    objects = ComptechUserManager()

    def __str__(self):
        return f"{self.username}"

    @classmethod
    def normalize_username(cls, username):
        # create_user, createsuperuser and the admin's forms all come through here.
        username = super().normalize_username(username)
        return username.strip().lower() if isinstance(username, str) else username

    def save(self, *args, **kwargs):
        # A new password (set_password, from Settings, the admin or manage.py changepassword; not a hash
        # upgrade) signs every phone out: its device token and the app keys it got (apikeys.Device). Keys
        # made by hand in Settings stay. Other browser sessions need nothing: Django checks a hash of the password.
        new_password = self._password is not None and not self._state.adding
        super().save(*args, **kwargs)
        if new_password:
            self.devices.all().delete()

class FriendRequest(models.Model):
    fromuser = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name='friend_request_from')
    touser = models.ForeignKey(ComptechUser, on_delete=models.CASCADE, related_name='friend_request_to')


class TwoFactor(models.Model):
    """Two-step sign-in for one person: the row exists only while it's on (users/two_factor.py)."""
    user = models.OneToOneField(ComptechUser, on_delete=models.CASCADE, primary_key=True, related_name="two_factor")
    secret = models.CharField(max_length=200)  # the authenticator app's key, encrypted with settings.TWO_FACTOR_KEY
    enabled_on = models.DateTimeField(auto_now_add=True)
    last_step = models.BigIntegerField(default=0)  # the time step of the newest code accepted: no code works twice
    recovery_codes = models.JSONField(default=list)  # SHA-256 of each unused one

    def __str__(self):
        return f"two-step sign-in: {self.user_id}"
