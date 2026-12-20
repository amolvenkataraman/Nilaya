"""Tasks: tasks, projects, kanban buckets, labels, reminders, comments, relations and saved views."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from nilaya.colours import validate_hex
from nilaya.sdk.models import Member as SdkMember
from nilaya.sdk.models import uuid_pk


class Project(models.Model):
    REMIND = [("both", "The creator and the assignees"), ("creator", "The creator"), ("assignees", "The assignees")]

    id = uuid_pk()
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_projects")
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True, default="")
    colour = models.CharField(max_length=7, blank=True, default="", validators=[validate_hex])
    is_inbox = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)
    favorite = models.BooleanField(default=False)
    position = models.FloatField(default=0)
    default_view = models.CharField(max_length=8, default="list")  # list | board | table | calendar
    # Reminders for the list's tasks, as a calendar has for its events: who gets them (service.reminder_recipients),
    # and lead times for tasks without reminders of their own, which replace each person's
    # Settings.reminder_minutes as an event's own reminders replace its calendar setting ([] = theirs).
    remind = models.CharField(max_length=9, choices=REMIND, default="both")
    reminder_minutes = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "name"]
        constraints = [models.UniqueConstraint(fields=["owner"], condition=models.Q(is_inbox=True),
                                               name="tasks_one_inbox_per_user")]

    def __str__(self):
        return f"{self.name} ({self.owner})"


class Member(SdkMember):
    """Someone a project is shared with (its owner isn't a member). Roles in rising order: read, write, admin."""
    ROLES = ("read", "write", "admin")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="members")
    role = models.CharField(max_length=12, choices=[("read", "Can view"), ("write", "Can edit"), ("admin", "Admin")],
                            default="write")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="tasks_member_uniq")]

    @classmethod
    def rank(cls, role):
        """A role's place in ROLES (read 0, write 1, admin 2), for "at least" checks; -1 for no role."""
        return cls.ROLES.index(role) if role in cls.ROLES else -1


class Bucket(models.Model):
    """A kanban column. Moving a task into the done bucket completes it."""
    id = uuid_pk()
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="buckets")
    name = models.CharField(max_length=64)
    position = models.FloatField(default=0)
    limit = models.PositiveSmallIntegerField(default=0)  # 0 = no WIP limit
    is_done = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "id"]


class Label(models.Model):
    id = uuid_pk()
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_labels")
    name = models.CharField(max_length=48)
    colour = models.CharField(max_length=7, blank=True, default="", validators=[validate_hex])
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        unique_together = [("owner", "name")]


class Task(models.Model):
    REPEATS = [("", "Does not repeat"), ("after_due", "Every interval after the due date"), ("monthly", "Monthly"),
               ("after_done", "Every interval after completion")]

    id = uuid_pk()
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=256)
    description = models.TextField(blank=True, default="")
    priority = models.SmallIntegerField(default=10)
    done = models.BooleanField(default=False)
    due_at = models.DateTimeField(null=True, blank=True)
    start_at = models.DateTimeField(null=True, blank=True)
    end_at = models.DateTimeField(null=True, blank=True)  # an end date kept alongside start/due (imports)
    done_at = models.DateTimeField(null=True, blank=True)
    percent_complete = models.PositiveSmallIntegerField(null=True, blank=True)
    time_spent_min = models.PositiveSmallIntegerField(null=True, blank=True)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True, related_name="tasks")
    bucket = models.ForeignKey(Bucket, on_delete=models.SET_NULL, null=True, blank=True, related_name="tasks")
    position = models.FloatField(default=0)
    labels = models.ManyToManyField(Label, blank=True, related_name="tasks")
    assignees = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="assigned_tasks")
    repeat = models.CharField(max_length=10, choices=REPEATS, blank=True, default="")
    repeat_every_s = models.PositiveIntegerField(null=True, blank=True)  # for after_due and after_done
    # Where a repeat stands (service.set_done): repeat_day (a monthly repeat's day of the month), last_done and
    # last_shift_s (the last step, undone by reopening within the hour), times_done.
    repeat_state = models.JSONField(default=dict, blank=True)
    favorite = models.BooleanField(default=False)
    colour = models.CharField(max_length=7, blank=True, default="", validators=[validate_hex])
    # The calendar event it was made from: an event UUID, or "<series uuid>:<occurrence>" (no foreign key: Calendar's).
    event_ref = models.CharField(max_length=80, blank=True, default="", db_index=True)
    import_ref = models.CharField(max_length=64, blank=True, default="")  # the original app's id, for imports
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # The Tasks lists' filters and sorts (manual order in a project, open/done, due, done date, recent).
        indexes = [
            models.Index(fields=["project", "done", "position"], name="task_project_open_pos"),
            models.Index(fields=["owner", "done"], name="task_owner_done"),
            models.Index(fields=["done", "due_at"], name="task_done_due"),
            models.Index(fields=["done", "done_at"], name="task_done_at"),
            models.Index(fields=["updated_at"], name="task_updated"),
        ]

    def __str__(self):
        return f"{self.title} for {self.owner.username}."


class Reminder(models.Model):
    """Absolute (at) or relative to the task's due/start date (relative_to + offset_s, negative = before)."""
    RELATIVE = [("", "At a time"), ("due", "The due date"), ("start", "The start date")]
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="reminders")
    at = models.DateTimeField(null=True, blank=True)
    relative_to = models.CharField(max_length=8, choices=RELATIVE, blank=True, default="")
    offset_s = models.IntegerField(default=0)
    fire_at = models.DateTimeField(null=True, blank=True, db_index=True)  # resolved time, kept in sync
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["fire_at"]

    def resolve(self):
        base = {"due": self.task.due_at, "start": self.task.start_at}.get(self.relative_to)
        self.fire_at = self.at if not self.relative_to else (
            base + timezone.timedelta(seconds=self.offset_s) if base else None)
        return self.fire_at


class Comment(models.Model):
    id = uuid_pk()
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_comments")
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]


class Relation(models.Model):
    """Directed link; the inverse row is created alongside it (blocks <-> blocked_by, ...)."""
    KINDS = {"related": "related", "blocks": "blocked_by", "blocked_by": "blocks",
             "duplicate_of": "duplicated_by", "duplicated_by": "duplicate_of",
             "precedes": "follows", "follows": "precedes"}

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="relations")
    other = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=[(k, k.replace("_", " ").capitalize()) for k in KINDS])

    class Meta:
        unique_together = [("task", "other", "kind")]


class SavedView(models.Model):
    """A saved filter ("smart list"): the task-list query parameters, stored as JSON."""
    id = uuid_pk()
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_views")
    name = models.CharField(max_length=64)
    filters = models.JSONField(default=dict)
    position = models.FloatField(default=0)

    class Meta:
        ordering = ["position", "name"]


class Settings(models.Model):
    """A person's automatic task reminders (auto_reminders). 0 minutes = off."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_settings")
    reminder_minutes = models.PositiveIntegerField(default=60)  # before tasks are due (if they have no own reminders)

    class Meta:
        verbose_name_plural = "settings"

    def __str__(self):
        return f"Task settings for {self.user.username}"

    @classmethod
    def for_user(cls, user):
        return cls.objects.get_or_create(user=user)[0]
