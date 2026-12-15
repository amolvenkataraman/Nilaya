import logging

from celery import shared_task
from django.utils import timezone

from nilaya import registry
from nilaya.notifications.service import Priority, notify
from nilaya.users import preferences

from .models import Reminder
from .service import due_reminders, reminder_recipients

log = logging.getLogger(__name__)


@shared_task
def send_due_reminders():
    """Every minute (beat): notify for reminders that came due (missed ones older than a day are skipped), to the
    task's creator and assignees who can still open it (service.reminder_recipients)."""
    sent = 0
    for r in due_reminders():
        # Claimed before anything is sent, so an overlapping run (a slow minute, a second worker) can't send it again.
        # A reminder that then fails is lost rather than retried every minute.
        if not Reminder.objects.filter(pk=r.pk, sent_at__isnull=True).update(sent_at=timezone.now()):
            continue
        try:
            sent += send_reminder(r.task)
        except Exception:  # one bad row must not hold up everyone else's reminders
            log.exception("Task reminder %s failed", r.pk)
    return sent


def send_reminder(t):
    """Notify everyone a task's reminders go to; returns how many were notified."""
    now = timezone.now()
    # Stale once the task is due: held for quiet hours past then, it isn't pushed (notifications.tasks).
    expires = t.due_at - now if t.due_at and t.due_at > now else None
    people = reminder_recipients(t)
    for user in people:
        when = timezone.localtime(t.due_at, preferences.zone(user)).strftime("%a %b %-d, %-I:%M %p") \
            if t.due_at else ""
        notify(user, f"Reminder: {t.title}", f"Due {when}" if when else "", source="Tasks", url=f"/tasks?task={t.id}",
               priority=Priority.HIGH if t.priority >= 15 else Priority.NORMAL, expires_in=expires)
    return len(people)


@shared_task
def send_auto_reminders():
    """Every minute (beat): reminders for tasks due soon that have none of their own (auto_reminders). None while
    tasks.reminders is off (a run queued before it was switched off)."""
    from .auto_reminders import task_reminders

    return task_reminders() if registry.on("tasks.reminders") else None
