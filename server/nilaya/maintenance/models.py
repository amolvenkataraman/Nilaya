"""One run of a maintenance job (maintenance/jobs.py): who started it, its options, progress and outcome."""

import datetime
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

ACTIVE = ("queued", "running")
HEARTBEAT = datetime.timedelta(seconds=30)  # how often a running job says it's alive (maintenance.tasks)
# A running run that hasn't said so for this long died with its worker. A queued one this old was lost (the worker
# crashed or restarted with it, or it never reached the queue): with four workers a run waits seconds, not minutes.
RUNNING_STALE = HEARTBEAT * 6
QUEUED_STALE = datetime.timedelta(minutes=30)


class Run(models.Model):
    QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"
    STATUSES = [(s, s) for s in (QUEUED, RUNNING, DONE, FAILED)]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.CharField(max_length=40, db_index=True)
    options = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=QUEUED)
    done = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(null=True, blank=True)
    summary = models.CharField(max_length=300, blank=True)  # one line for the list
    result = models.JSONField(default=dict, blank=True)  # job-specific detail (e.g. sample changes)
    log = models.TextField(blank=True)  # a command's output, trimmed
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)  # last sign of life while running

    class Meta:
        ordering = ["-created_at"]
        constraints = [  # one run of a job at a time, however many people press Run at once
            models.UniqueConstraint(fields=["job"], condition=Q(status__in=ACTIVE), name="maintenance_one_active_run"),
        ]

    def __str__(self):
        return f"{self.job} ({self.status})"

    @classmethod
    def fail_stale(cls, now, **filters):
        """Mark queued and running runs whose worker is gone as failed, so they stop blocking their job.
        Returns how many."""
        alive = now - RUNNING_STALE
        last_sign = (Q(heartbeat_at__lt=alive) | Q(heartbeat_at__isnull=True, started_at__lt=alive)
                     | Q(heartbeat_at__isnull=True, started_at__isnull=True, created_at__lt=alive))
        dead = (Q(status=cls.RUNNING) & last_sign) | Q(status=cls.QUEUED, created_at__lt=now - QUEUED_STALE)
        stopped = cls.objects.filter(dead, **filters).filter(status=cls.RUNNING).update(
            status=cls.FAILED, finished_at=now, summary="Stopped answering (the worker crashed or restarted)")
        lost = cls.objects.filter(dead, **filters).filter(status=cls.QUEUED).update(
            status=cls.FAILED, finished_at=now, summary="Never started (the worker didn't pick it up)")
        return stopped + lost
