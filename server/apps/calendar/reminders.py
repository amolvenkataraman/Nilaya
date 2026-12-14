"""Automatic calendar reminders, run every minute by beat (tasks.send_calendar_reminders):

- timed events, N minutes before they start                  (Settings.event_minutes)
- deadlines/assignments (events with no end)                  (deadline_minutes)
  An event's own reminders (EventReminder, e.g. 1 day and 1 hour before) replace the global
  lead for it; a member who muted a calendar (Member.notify=False) gets none from it.
  Repeating events remind per occurrence; cancelled events never remind.
- an optional morning agenda                                  (daily_agenda, agenda_time)
- optionally copy upcoming deadlines into the Tasks Inbox     (deadlines_to_tasks)

Events, deadlines and the agenda run while calendar.reminders is on, deadline copies while calendar.tasks is on (the
agenda counts due tasks only then); beat schedules the job while either is. Each reminder is sent once (SentReminder
key per item and occurrence). Private events are "Busy" (no title, location or description) for everyone but the
calendar's owner and admins, and are never copied into anyone else's Inbox.
"""

import datetime
import logging
from collections import defaultdict

from django.db.models import Max, Q
from django.utils import timezone

from nilaya import registry
from nilaya.notifications.models import SentReminder
from nilaya.notifications.service import Priority, notify, when_text
from nilaya.users import preferences

from .models import Calendar, EventReminder, Member, Settings
from .service import events_in_range, masked_for

log = logging.getLogger(__name__)
LOOKAHEAD = datetime.timedelta(days=2)


def event_reminders(now):
    settings = {}
    sent = 0
    longest = EventReminder.objects.aggregate(m=Max("minutes_before"))["m"] or 0
    horizon = now + max(LOOKAHEAD, datetime.timedelta(minutes=longest))
    active = Calendar.objects.filter(active=True).values("id")
    events = [e for e in events_in_range(active, now, horizon, related=("calendar",)) if e.start_at > now]
    own = defaultdict(list)
    for r in EventReminder.objects.filter(event_id__in={e.recurrence_parent_id or e.id for e in events}):
        own[r.event_id].append(r.minutes_before)
    subs = {}
    for s in Member.objects.filter(calendar__in={e.calendar_id for e in events}, visible=True,
                                   notify=True).select_related("user", "calendar"):
        subs.setdefault(s.calendar_id, []).append((s.user, s.role))
    for e in events:
        leads_own = [m for m in own.get(e.recurrence_parent_id or e.id, []) if m]
        if not leads_own and (e.kind == "all_day" or e.start_at > now + LOOKAHEAD):
            continue  # all-day events only remind when they have their own reminders
        deadline = e.kind == "deadline"
        base = f"ev:{e.ident()}:{e.start_at.isoformat()}"
        for user, role in subs.get(e.calendar_id, []):
            if leads_own:
                due = [m for m in leads_own if e.start_at - datetime.timedelta(minutes=m) <= now]
                keys = [f"{base}:{m}" for m in due]
            else:
                if user.id not in settings:  # field defaults for people who never opened the settings
                    settings[user.id] = Settings.objects.filter(user_id=user.id).first() or Settings()
                st = settings[user.id]
                lead = st.deadline_minutes if deadline else st.event_minutes
                keys = [base] if lead and e.start_at - datetime.timedelta(minutes=lead) <= now else []
            # Mark every due lead as sent, but notify once (a late-created event doesn't get 3 at once).
            if keys and sum(SentReminder.claim(user, k) for k in keys):
                masked = masked_for(e, user, role)
                name = "Busy" if masked else e.name
                title = f"Due {when_text(e.start_at, user)}: {name}" if deadline else f"{name} · {when_text(e.start_at, user)}"
                body = " · ".join(filter(None, [e.calendar.name, None if masked else e.location]))
                # Stale once the event is over (a deadline: once it's due): quiet hours won't push it afterwards.
                notify(user, title, body, source="Calendar", url="/calendar",
                       priority=Priority.HIGH if deadline or e.priority >= 15 else Priority.NORMAL,
                       expires_in=(e.end_at or e.start_at) - now)
                sent += 1
    return sent


def daily_agendas(now):
    sent = 0
    for st in Settings.objects.filter(daily_agenda=True).select_related("user"):
        user, tz = st.user, preferences.zone(st.user)
        local = timezone.localtime(now, tz)
        start = preferences.localize(tz, datetime.datetime.combine(local.date(), st.agenda_time))
        if not (start <= now < start + datetime.timedelta(hours=3)):
            continue
        if not SentReminder.claim(user, f"agenda:{local.date().isoformat()}"):
            continue
        # Local midnights: replace(hour=…) keeps the morning's UTC offset, an hour off on a DST day.
        day_start, day_end = preferences.midnight_bounds(local.date(), tz)
        roles = {s.calendar_id: s.role for s in Member.objects.filter(
            user=user, visible=True, calendar__active=True).select_related("calendar")}
        events = [e for e in events_in_range(list(roles), day_start, day_end, related=("calendar",))
                  if e.start_at >= day_start][:20]
        lines = [f"{timezone.localtime(e.start_at, tz).strftime('%-I:%M %p') if e.kind != 'all_day' else 'All day'} · "
                 f"{'Busy' if masked_for(e, user, roles.get(e.calendar_id)) else e.name}" for e in events[:6]]
        summary = f"{len(events)} event{'s' * (len(events) != 1)}"
        if registry.on("calendar.tasks"):
            from apps.tasks.service import visible_tasks
            due = visible_tasks(user).filter(done=False, due_at__lt=day_end)
            overdue = due.filter(due_at__lt=now).count()
            summary += f", {due.count()} task{'s' * (due.count() != 1)} due"
            if overdue:
                summary += f" ({overdue} overdue)"
        notify(user, f"Today: {summary}", "\n".join(lines) or "Nothing scheduled.", source="Agenda", url="/",
               priority=Priority.NORMAL, expires_in=datetime.timedelta(days=1))
        sent += 1
    return sent


def deadlines_to_tasks(now):
    from apps.tasks.models import Reminder, Task
    from apps.tasks.service import ensure_inbox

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
                                    priority=e.priority, project=inbox, bucket=inbox.buckets.filter(is_done=False).first(),
                                    event_ref=ident)
            Reminder.objects.create(task=t, relative_to="due", offset_s=-86400, fire_at=e.start_at - datetime.timedelta(days=1))
            made += 1
    return made


def _guarded(fn, *args):
    """One failing kind of reminder must not stop the others (the job runs every minute for everyone)."""
    try:
        return fn(*args)
    except Exception:
        log.exception("Calendar reminders: %s failed", fn.__name__)
        return 0


def run(now=None):
    now = now or timezone.now()
    out = {}
    if registry.on("calendar.reminders"):
        out.update(events=_guarded(event_reminders, now), agendas=_guarded(daily_agendas, now))
    if now.minute % 10 == 0 and registry.on("calendar.tasks"):
        out["deadline_tasks"] = _guarded(deadlines_to_tasks, now)
    return out
