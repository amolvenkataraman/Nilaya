"""Calendar plugs into the platform here (manifest: [server] register = "apps.calendar.app:register",
docs/APPS.md)."""

from nilaya.sdk import signals

from . import feed, receivers
from .service import CalendarService

INTRO = """Calendars the user owns or subscribes to, and their events.

- **Event kinds:** `event` (`start_at` + `end_at`), `all_day` (`start_on`/`end_on` dates, end exclusive),
  `deadline` (an assignment: `start_at` only, `end_at` null).
- **Roles:** `owner`/`admin` can edit a calendar's events; `viewer` is read-only (writes return 403).
- `GET events` needs a `start`/`end` range (max 400 days) and returns events overlapping it.
- `GET agenda?days=14` merges upcoming events, deadlines and due tasks, sorted. It's the simplest feed for widgets.
- `GET insights?period=week|month&date=YYYY-MM-DD` reports where time went: hours by category, calendar,
  weekday and hour (a 7×24 `heat` matrix, Monday first), busiest day, typical start and end, tasks
  done, and photos taken, each compared with the previous period.
- `GET|PATCH settings` holds the automatic calendar reminders: minutes before events and deadlines (0 = off),
  a morning agenda, and copying deadlines into Tasks.
- Synced calendars (ICS, Google, etc.) are refreshed by the server; edits to them may be overwritten."""


def register(ctx):
    ctx.feed("calendar", feed.build)
    ctx.service("calendar", CalendarService())
    ctx.on(signals.place_deleted, receivers.place_deleted, always=True)
    ctx.on(signals.contact_deleted, receivers.contact_deleted, always=True)
    ctx.on(signals.contacts_merged, receivers.contacts_merged, always=True)
    ctx.guide(INTRO)
    ctx.when("calendar.tasks", "apps.calendar.with_tasks")  # Calendar's side of tasks, while Tasks is on too
