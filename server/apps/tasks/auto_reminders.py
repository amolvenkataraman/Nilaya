"""Automatic task reminders, run every minute by beat (tasks.send_auto_reminders) while tasks.reminders is on:
tasks with a due date and no reminders of their own, Settings.reminder_minutes before (or at their list's lead times).
Each is sent once (SentReminder key per task and due date)."""

import datetime

from django.db.models import Count
from django.utils import timezone

from nilaya.notifications.models import SentReminder
from nilaya.notifications.service import Priority, notify, when_text

from .models import Project, Settings, Task
from .service import reminder_leads, reminder_recipients

LOOKAHEAD = datetime.timedelta(days=2)


def task_reminders(now=None):
    """Tasks due soon without reminders of their own: to the creator and assignees who can still open them
    (tasks.service.reminder_recipients), at the list's lead times if it has any, else each person's
    reminder_minutes."""
    now = now or timezone.now()
    settings = {}
    sent = 0
    longest = max((max(m) for m in Project.objects.exclude(reminder_minutes=[]).values_list("reminder_minutes", flat=True)
                   if m), default=0)
    horizon = now + max(LOOKAHEAD, datetime.timedelta(minutes=longest))
    tasks = (Task.objects.filter(done=False, due_at__gt=now, due_at__lte=horizon)
             .exclude(project__archived=True).annotate(n_rem=Count("reminders")).filter(n_rem=0)
             .select_related("owner", "project").prefetch_related("assignees"))
    for t in tasks:
        leads = reminder_leads(t)
        base = f"todo:{t.id}:{t.due_at.isoformat()}"
        for user in reminder_recipients(t):
            if leads:  # the list's leads replace everyone's own, as an event's reminders do
                keys = [f"{base}:{m}" for m in leads if t.due_at - datetime.timedelta(minutes=m) <= now]
            else:
                if user.id not in settings:  # field defaults for people who never opened the settings
                    settings[user.id] = Settings.objects.filter(user_id=user.id).first() or Settings()
                lead = settings[user.id].reminder_minutes
                keys = [base] if lead and t.due_at - datetime.timedelta(minutes=lead) <= now else []
            if keys and sum(SentReminder.claim(user, k) for k in keys):
                notify(user, f"Due {when_text(t.due_at, user)}: {t.title}", source="Tasks", url=f"/tasks?task={t.id}",
                       priority=Priority.HIGH if t.priority >= 15 else Priority.NORMAL,
                       expires_in=t.due_at - now)
                sent += 1
    return sent
