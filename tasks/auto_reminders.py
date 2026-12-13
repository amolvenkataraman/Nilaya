"""Automatic reminders, run every minute by beat (tasks.tasks.send_auto_reminders):

- timed calendar events, N minutes before they start         (ReminderSettings.event_minutes)
- calendar deadlines/assignments (events with no end)         (deadline_minutes)
  An event's own reminders (EventReminder, e.g. 1 day and 1 hour before) replace the global
  lead for it; a subscriber who muted a calendar (Subscriber.notify=False) gets none from it.
  Repeating events remind per occurrence; cancelled events never remind.
- todos with a due date and no reminders of their own         (todo_minutes)
- an optional morning agenda                                  (daily_agenda, agenda_time)
- optionally copy upcoming calendar deadlines into the Inbox  (deadlines_to_todos)

Each part runs only while its integration is on (Comptech/app_registry.json): events, deadlines and the agenda with
calendar.reminders, todos with tasks.reminders, deadline copies with calendar.tasks; the agenda counts todos only
with calendar.tasks. Beat schedules the job while any of them is on.

Each reminder is sent once (SentReminder key per item and occurrence). Private events are
"Busy" (no title, location or description) for everyone but the calendar's owner and admins,
and are never copied into anyone else's Inbox.
"""

import datetime
import logging
from collections import defaultdict

from django.db import IntegrityError
from django.db.models import Count, Max, Q
from django.utils import timezone

from Comptech import registry
from notifications.models import ReminderSettings, SentReminder
from notifications.service import Priority, notify
from scheduler.models import Calendar, EventReminder, Subscriber, Todo
from scheduler.service import events_in_range, masked_for
from tasks.service import reminder_leads, reminder_recipients
from users import preferences

log = logging.getLogger(__name__)
DEFAULTS = ReminderSettings()  # field defaults, for users who never opened the settings
LOOKAHEAD = datetime.timedelta(days=2)


def _settings(cache, user_id):
    if user_id not in cache:
        cache[user_id] = ReminderSettings.objects.filter(user_id=user_id).first() or DEFAULTS
    return cache[user_id]


_tz = preferences.zone


def _once(user, key):
    try:
        _, created = SentReminder.objects.get_or_create(user=user, key=key[:160])
        return created
    except IntegrityError:
        return False


def _when(dt, user):
    local = timezone.localtime(dt, _tz(user))
    today = timezone.localtime(timezone.now(), _tz(user)).date()
    day = "today" if local.date() == today else ("tomorrow" if local.date() == today + datetime.timedelta(days=1)
                                                 else local.strftime("%a %b %-d"))
    return f"{day} at {local.strftime('%-I:%M %p')}"


def event_reminders(now, cache):
    sent = 0
    longest = EventReminder.objects.aggregate(m=Max("minutes_before"))["m"] or 0
    horizon = now + max(LOOKAHEAD, datetime.timedelta(minutes=longest))
    active = Calendar.objects.filter(active=True).values("id")
    events = [e for e in events_in_range(active, now, horizon, related=("calendar",)) if e.startdate > now]
    own = defaultdict(list)
    for r in EventReminder.objects.filter(event_id__in={e.recurrence_parent_id or e.id for e in events}):
        own[r.event_id].append(r.minutes_before)
    subs = {}
    for s in Subscriber.objects.filter(calendar__in={e.calendar_id for e in events}, visible=True,
                                       notify=True).select_related("user", "calendar"):
        subs.setdefault(s.calendar_id, []).append((s.user, s.role))
    for e in events:
        leads_own = [m for m in own.get(e.recurrence_parent_id or e.id, []) if m]
        if not leads_own and (e.kind == "all_day" or e.startdate > now + LOOKAHEAD):
            continue  # all-day events only remind when they have their own reminders
        deadline = e.kind == "deadline"
        base = f"ev:{e.ident()}:{e.startdate.isoformat()}"
        for user, role in subs.get(e.calendar_id, []):
            if leads_own:
                due = [m for m in leads_own if e.startdate - datetime.timedelta(minutes=m) <= now]
                keys = [f"{base}:{m}" for m in due]
            else:
                st = _settings(cache, user.id)
                lead = st.deadline_minutes if deadline else st.event_minutes
                keys = [base] if lead and e.startdate - datetime.timedelta(minutes=lead) <= now else []
            # Mark every due lead as sent, but notify once (a late-created event doesn't get 3 at once).
            if keys and sum(_once(user, k) for k in keys):
                masked = masked_for(e, user, role)
                name = "Busy" if masked else e.name
                title = f"Due {_when(e.startdate, user)}: {name}" if deadline else f"{name} · {_when(e.startdate, user)}"
                body = " · ".join(filter(None, [e.calendar.name, None if masked else e.location]))
                # Stale once the event is over (a deadline: once it's due): quiet hours won't push it afterwards.
                notify(user, title, body, source="Calendar", url="/calendar",
                       priority=Priority.HIGH if deadline or e.priority >= 15 else Priority.NORMAL,
                       expires_in=(e.enddate or e.startdate) - now)
                sent += 1
    return sent


def todo_reminders(now, cache):
    """Tasks due soon without reminders of their own: to the creator and assignees who can still open them
    (tasks.service.reminder_recipients), at the list's lead times if it has any, else each person's todo_minutes."""
    from tasks.models import Project
    sent = 0
    longest = max((max(m) for m in Project.objects.exclude(reminder_minutes=[]).values_list("reminder_minutes", flat=True)
                   if m), default=0)
    horizon = now + max(LOOKAHEAD, datetime.timedelta(minutes=longest))
    todos = (Todo.objects.filter(completed=False, complete_by__gt=now, complete_by__lte=horizon)
             .exclude(project__archived=True).annotate(n_rem=Count("reminders")).filter(n_rem=0)
             .select_related("user", "project").prefetch_related("assignees"))
    for t in todos:
        leads = reminder_leads(t)
        base = f"todo:{t.id}:{t.complete_by.isoformat()}"
        for user in reminder_recipients(t):
            if leads:  # the list's leads replace everyone's own, as an event's reminders do
                keys = [f"{base}:{m}" for m in leads if t.complete_by - datetime.timedelta(minutes=m) <= now]
            else:
                lead = _settings(cache, user.id).todo_minutes
                keys = [base] if lead and t.complete_by - datetime.timedelta(minutes=lead) <= now else []
            if keys and sum(_once(user, k) for k in keys):
                notify(user, f"Due {_when(t.complete_by, user)}: {t.name}", source="Tasks", url=f"/tasks?task={t.id}",
                       priority=Priority.HIGH if t.priority >= 15 else Priority.NORMAL,
                       expires_in=t.complete_by - now)
                sent += 1
    return sent


def daily_agendas(now):
    sent = 0
    for st in ReminderSettings.objects.filter(daily_agenda=True).select_related("user"):
        user, tz = st.user, _tz(st.user)
        local = timezone.localtime(now, tz)
        start = preferences.localize(tz, datetime.datetime.combine(local.date(), st.agenda_time))
        if not (start <= now < start + datetime.timedelta(hours=3)):
            continue
        if not _once(user, f"agenda:{local.date().isoformat()}"):
            continue
        # Local midnights: replace(hour=…) keeps the morning's UTC offset, an hour off on a DST day.
        day_start, day_end = preferences.midnight_bounds(local.date(), tz)
        roles = {s.calendar_id: s.role for s in Subscriber.objects.filter(
            user=user, visible=True, calendar__active=True).select_related("calendar")}
        events = [e for e in events_in_range(list(roles), day_start, day_end, related=("calendar",))
                  if e.startdate >= day_start][:20]
        lines = [f"{timezone.localtime(e.startdate, tz).strftime('%-I:%M %p') if not e.allday else 'All day'} · "
                 f"{'Busy' if masked_for(e, user, roles.get(e.calendar_id)) else e.name}" for e in events[:6]]
        summary = f"{len(events)} event{'s' * (len(events) != 1)}"
        if registry.on("calendar.tasks"):
            due = Todo.objects.filter(user=user, completed=False, complete_by__lt=day_end)
            overdue = due.filter(complete_by__lt=now).count()
            summary += f", {due.count()} todo{'s' * (due.count() != 1)} due"
            if overdue:
                summary += f" ({overdue} overdue)"
        notify(user, f"Today: {summary}", "\n".join(lines) or "Nothing scheduled.", source="Agenda", url="/",
               priority=Priority.NORMAL, expires_in=datetime.timedelta(days=1))
        sent += 1
    return sent


def deadlines_to_todos(now):
    from tasks.models import Reminder
    from tasks.service import ensure_inbox

    made = 0
    for st in ReminderSettings.objects.filter(deadlines_to_todos=True).select_related("user"):
        user = st.user
        roles = {s.calendar_id: s.role for s in Subscriber.objects.filter(
            user=user, visible=True, calendar__active=True).select_related("calendar")}
        for e in events_in_range(list(roles), now, now + datetime.timedelta(days=14), extra=Q(kind="deadline"),
                                 related=("calendar",)):
            if e.startdate < now or masked_for(e, user, roles.get(e.calendar_id)):
                continue  # someone else's private deadline stays out of this Inbox
            ident = e.ident()
            if Todo.objects.filter(user=user, custom_info__event_id=ident).exists() or not _once(user, f"d2t:{ident}"):
                continue
            inbox = ensure_inbox(user)
            t = Todo.objects.create(user=user, name=e.name[:256], description=e.description, complete_by=e.startdate,
                                    priority=e.priority, project=inbox, bucket=inbox.buckets.filter(is_done=False).first(),
                                    custom_info={"event_id": ident, "calendar": e.calendar.name})
            Reminder.objects.create(todo=t, relative_to="due", offset=-86400, fire_at=e.startdate - datetime.timedelta(days=1))
            made += 1
    return made


def _guarded(fn, *args):
    """One failing kind of reminder must not stop the others (the job runs every minute for everyone)."""
    try:
        return fn(*args)
    except Exception:
        log.exception("Automatic reminders: %s failed", fn.__name__)
        return 0


def run(now=None):
    now = now or timezone.now()
    cache = {}
    out = {}
    if registry.on("calendar.reminders"):
        out.update(events=_guarded(event_reminders, now, cache), agendas=_guarded(daily_agendas, now))
    if registry.on("tasks.reminders"):
        out["todos"] = _guarded(todo_reminders, now, cache)
    if now.minute % 10 == 0 and registry.on("calendar.tasks"):
        out["deadline_todos"] = _guarded(deadlines_to_todos, now)
    if now.minute == 0 and now.hour == 4:
        SentReminder.objects.filter(sent_on__lt=now - datetime.timedelta(days=30)).delete()
    return out
