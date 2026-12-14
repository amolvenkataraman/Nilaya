from celery import shared_task
from celery.utils.log import get_task_logger

from django.conf import settings as _settings
from apps.calendar.models import Calendar
from apps.calendar.sync import sync_calendar
from nilaya.notifications.service import notify, Priority

logger = get_task_logger(__name__)


@shared_task
def autosync_calendars():
    """Sync every active auto-sync calendar over its window ([this month − past, + future months)), each in a task
    of its own: a slow or hanging source then holds up one worker for at most its download deadline, not every
    other calendar's sync. A calendar still syncing from the last run is skipped (sync_calendar's lock)."""
    if not _settings.ONLINE_MODE:
        print("Calendar sync task has been cancelled because the server is in offline mode.")
        return
    ids = list(Calendar.objects.exclude(source="").filter(auto_sync=True, active=True).values_list("id", flat=True))
    for cal_id in ids:
        autosync_calendar.delay(cal_id)
    return len(ids)


@shared_task
def autosync_calendar(calendar_id):
    """Sync one calendar; each outcome is recorded on it (last_synced_at / last_sync_error) and the owner is
    notified when a sync starts failing. ICS feeds use a conditional GET."""
    cal = Calendar.objects.exclude(source="").filter(id=calendar_id, auto_sync=True, active=True) \
        .select_related("owner").first()
    if cal is None or not _settings.ONLINE_MODE:
        return None
    was_failing = bool(cal.last_sync_error)
    status = sync_calendar(cal)
    if status == "busy":
        print(f"{cal.name} is being synced by someone right now; skipped.")
    elif status:
        print(f"{cal.name} has been synced{' (not modified)' if status == 'not_modified' else ''}!")
    else:
        print(f"An error ocurred syncing {cal.name}")
        if not was_failing:  # once per failure streak, not every run
            notify(cal.owner, f"Couldn't sync {cal.name}",
                   "The calendar's source didn't respond or returned an error. Its events weren't updated.",
                   source="Calendar", url="/calendar", priority=Priority.HIGH)
    return status


@shared_task
def send_calendar_reminders():
    """Every minute (beat): event and deadline reminders, morning agendas, deadline->task copies (reminders.py)."""
    from .reminders import run

    return run()
