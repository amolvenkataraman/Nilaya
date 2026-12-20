"""The calendar.tasks integration, Calendar's side (apps/calendar/app.toml): due tasks on the agenda, in Insights and
in the morning agenda, an event's task, and deadlines copied into the Tasks Inbox.

app.py loads it with ctx.when("calendar.tasks", ...), so it runs only while Calendar and Tasks are both on: the one
calendar module that may import Tasks. The calendar's code asks for it as services.get("calendar.tasks") (None while
the integration is off). Tasks' side, a task made from an event, asks Calendar's service (service.CalendarService).
"""

import datetime

from django.db.models import Q
from django.utils import timezone

from apps.tasks.models import Reminder, Task
from apps.tasks.service import ensure_inbox, visible_tasks
from nilaya.notifications.models import SentReminder

from .models import Member, Settings
from .service import events_in_range, masked_for


class CalendarTasks:
    def task_for(self, user, ident):
        """The id of the user's task made from this event (its ident), or None."""
        t = Task.objects.filter(owner=user, event_ref=ident).values_list("id", flat=True).first()
        return str(t) if t else None

    def event_refs(self, user):
        """The idents of the events the user has made tasks from."""
        return set(Task.objects.filter(owner=user).exclude(event_ref="").values_list("event_ref", flat=True))

    def agenda(self, user, end, since=None):
        """The open tasks the user can see that are due before `end` (and from `since` on, if given), soonest first,
        as agenda items (calendar's GET agenda), at most 200."""
        tasks = visible_tasks(user).filter(done=False, due_at__lt=end)
        if since is not None:
            tasks = tasks.filter(due_at__gte=since)
        return [{"kind": "task", "id": str(t.id), "title": t.title, "start_at": t.due_at, "end_at": None,
                 "colour": (t.project.colour if t.project_id and t.project.colour else "#64748b"),
                 "calendar": t.project.name if t.project_id else "Tasks", "priority": t.priority}
                for t in tasks.select_related("project").order_by("due_at")[:200]]

    def insights(self, user, prev_start, start, end):
        """Insights' tasks for the period [start, end) and the one before it, [prev_start, start)."""
        tasks = visible_tasks(user)
        return {"done": tasks.filter(done_at__gte=start, done_at__lt=end).count(),
                "done_previous": tasks.filter(done_at__gte=prev_start, done_at__lt=start).count(),
                "created": tasks.filter(created_at__gte=start, created_at__lt=end).count(),
                "due": tasks.filter(due_at__gte=start, due_at__lt=end).count(),
                "overdue_now": tasks.filter(done=False, due_at__lt=timezone.now()).count()}

    def due(self, user, before, now):
        """(open tasks due before `before`, how many of them are overdue at `now`), for the morning agenda."""
        due = visible_tasks(user).filter(done=False, due_at__lt=before)
        return due.count(), due.filter(due_at__lt=now).count()

    def deadlines_to_tasks(self, now):
        """Deadlines in the next 14 days copied into the Inbox of everyone who asked for it (Settings), once each,
        with a reminder a day before (reminders.run, every 10 minutes)."""
        made = 0
        for st in Settings.objects.filter(deadlines_to_tasks=True).select_related("user"):
            user = st.user
            roles = {s.calendar_id: s.role for s in Member.objects.filter(
                user=user, visible=True, calendar__active=True).select_related("calendar")}
            for e in events_in_range(list(roles), now, now + datetime.timedelta(days=14), extra=Q(kind="deadline"),
                                     related=("calendar",)):
                if e.start_at < now or masked_for(e, user, roles.get(e.calendar_id)):
                    continue  # someone else's private deadline stays out of this Inbox
                ident = e.ident()
                if (Task.objects.filter(owner=user, event_ref=ident).exists()
                        or not SentReminder.claim(user, f"d2t:{ident}")):
                    continue
                inbox = ensure_inbox(user)
                t = Task.objects.create(owner=user, title=e.name[:256], description=e.description, due_at=e.start_at,
                                        priority=e.priority, project=inbox,
                                        bucket=inbox.buckets.filter(is_done=False).first(), event_ref=ident)
                Reminder.objects.create(task=t, relative_to="due", offset_s=-86400,
                                        fire_at=e.start_at - datetime.timedelta(days=1))
                made += 1
        return made


def register(ctx):
    ctx.service("calendar.tasks", CalendarTasks())
