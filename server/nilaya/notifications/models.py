import uuid

from django.db import IntegrityError, models

from nilaya.users.models import User


class Priority(models.IntegerChoices):
    LOW = 0, "Low"
    NORMAL = 10, "Normal"
    HIGH = 15, "High"
    URGENT = 20, "Urgent"


class Notification(models.Model):
    """One message for one user, shown in the bell menu and delivered to their channels."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name='ID')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notification_user')
    title = models.CharField(max_length=128, null=False, blank=False)
    source = models.CharField(max_length=128, null=False, blank=False)  # app that sent it, e.g. "Calendar"
    description = models.TextField(null=True, blank=True)
    url = models.CharField(max_length=512, blank=True, default="")  # in-app link, e.g. /calendar/
    created_at = models.DateTimeField(auto_now_add=True)
    priority = models.SmallIntegerField(default=Priority.NORMAL)
    expires_at = models.DateTimeField(auto_now=False, null=True, blank=True)
    read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    # Set while the pushes to channels wait for the user's quiet hours to end (notifications.quiet); null otherwise.
    deliver_after = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "read", "-created_at"], name="notif_user_read_idx"),
            # Partial: almost every row is null, and the minutely flush only looks for the held ones.
            models.Index(fields=["deliver_after"], condition=models.Q(deliver_after__isnull=False), name="notif_held_idx"),
        ]

    def __str__(self):
        return f"{self.title} for {self.user.username}"


class NotificationChannel(models.Model):
    """Somewhere outside the app a user's notifications are pushed to (phone, email, chat, ...)."""

    class Kind(models.TextChoices):
        NTFY = "ntfy", "ntfy"
        GOTIFY = "gotify", "Gotify"
        EMAIL = "email", "Email"
        DISCORD = "discord", "Discord webhook"
        WEBHOOK = "webhook", "Webhook (JSON, e.g. Home Assistant)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notification_channels")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    name = models.CharField(max_length=64)
    config = models.JSONField(default=dict, blank=True)  # kind-specific: url, token, address, secret
    enabled = models.BooleanField(default=True)
    min_priority = models.SmallIntegerField(default=Priority.LOW)  # only deliver at/above this
    created_at = models.DateTimeField(auto_now_add=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} '{self.name}' for {self.user.username}"


class SentReminder(models.Model):
    """Dedupe key for automatic reminders (one row per thing reminded about, per occurrence)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=160)
    sent_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = [("user", "key")]

    @classmethod
    def claim(cls, user, key):
        """True the first time (user, key) is claimed, so the caller sends its reminder; False ever after, also when
        another worker claimed it at the same moment."""
        try:
            return cls.objects.get_or_create(user=user, key=key[:160])[1]
        except IntegrityError:
            return False
