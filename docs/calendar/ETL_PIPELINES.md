# Calendar sync

A calendar with a `source` copies events in from it: an iCalendar link, a public Google calendar or a UWaterloo
WCMS site. Nothing is ever written back. The code is `server/apps/calendar/sync.py`; the Celery tasks are in
`tasks.py`. What a sync may change on an event, and what stays the person's, is in [KINDS.md](KINDS.md); the
`Calendar` and `Event` fields are in [DATA_MODEL.md](DATA_MODEL.md).

| `source` | `calendar_url` holds | Fetched with |
|---|---|---|
| `ics` | an `.ics` link (`webcal://` and `webcals://` are read as `https://`) | `fetch_feed`, through `nilaya.netguard` |
| `google` | a public Google calendar's id | Google Calendar API v3 `events.list`, with the key in `google_api_key.txt` |
| `wcms` | a UWaterloo WCMS site name | `openapi.data.uwaterloo.ca/v3/Wcms/<site>/events`, with the key in `uwaterloo_api_key.txt` |

The keys are optional files in the `[paths] secrets` folder. With `[site] online = false` (`ONLINE_MODE`) nothing
syncs: the automatic run stops at once, and *Sync now* and link previews answer 503.

```mermaid
flowchart LR
    B["beat: calendar-autosync<br/>every 30 min"] --> A["autosync_calendars"]
    A -->|one task per calendar| C["autosync_calendar(id)"]
    N["POST /api/v3/calendar/calendars/{id}/sync"] --> S
    C --> S["sync_calendar<br/>(one at a time per calendar)"]
    S --> I["sync_ical"] --> P1["parse_ics"] --> G["_ingest"]
    S --> O["sync_google"] --> P2["parse_google"] --> G
    S --> U["sync_uwaterloo"]
    G --> E[("Event rows")]
    U --> E
```

## When a sync runs

- **Automatically.** Beat runs `autosync_calendars` every 30 minutes (`calendar-autosync` in the calendar's
  manifest; the interval is in `CELERY_BEAT_SCHEDULE`). It queues one `autosync_calendar` task for each active
  calendar with a source and `auto_sync` on, so a slow source holds up one worker, not every calendar. ICS feeds are
  fetched with a conditional GET. When a calendar starts failing, its owner gets one notification for the streak.
- **Now.** `POST /api/v3/calendar/calendars/{id}/sync` (owners and admins; the calendar's settings › Sync now). The
  optional body `{start, end, token}` syncs a chosen range of months instead of the window (up to three years; not
  for a subscribed calendar), and `token` is a Google OAuth access token for a private Google calendar. No
  conditional GET. 409 if the calendar is syncing already.
- **Preview.** `POST /api/v3/calendar/preview-source` reads a link without saving anything: its name, colour, how many
  events and series it has, and the next few. One message for every failure of an ICS link, so the answers can't be
  used to map what responds on the LAN.

`sync_calendar` holds a cache lock per calendar (15 minutes, so a crashed run's lock goes by itself); a second sync
of the same calendar gets `"busy"`. It returns `True`, `False` or `"not_modified"`, and records the outcome on the
calendar: `last_synced_at` when it worked, `last_sync_error` (`''` when it worked), `sync_etag` and
`sync_last_modified`.

## The window

- An **own** calendar syncs `[first of this month − sync_past_months, first of this month + sync_future_months)`,
  in the calendar's zone (`service.sync_window`). A one-off event is imported when it lies wholly inside; a series
  when its first occurrence is before the window's end.
- A **subscribed** calendar syncs all of the source, with no window.

A conditional GET is used only while the window hasn't moved since the last sync (same month, or a subscribed
calendar) and the last sync worked, because a 304 says nothing about months the last sync didn't ask for.

## Fetching

- Every request has a 30-second timeout for connecting and for each read (`SYNC_TIMEOUT`). An ICS download must be
  done in 60 seconds (`SYNC_DEADLINE`, checked between chunks); Google's pages likewise, checked before each page.
- An ICS feed is read in chunks up to 20 MB (`FEED_MAX_BYTES`). `nilaya.netguard` refuses links that point at this
  server or a reserved address, and checks every redirect and the address it connects to.
- Google: `singleEvents=false` (series come back as one event with their recurrence, changed and cancelled
  occurrences as exceptions), `showDeleted=true`, 2,500 per page, every page; `timeMin`/`timeMax` unless the calendar
  is subscribed.

## From source events to events (ICS and Google)

`parse_ics` and `parse_google` turn the source into items, and `_ingest` writes them, all in one transaction.

| Event field | ICS | Google |
|---|---|---|
| `sync_id` | `UID` | `id`, or `recurringEventId` for an occurrence |
| `name` | `SUMMARY` (plain text, "Untitled" when empty) | `summary` |
| `description` | `DESCRIPTION` (HTML becomes plain text) | `description` |
| `location` | `LOCATION` | `location` |
| `status` | `STATUS` | `status` |
| `transparency` | `TRANSP: TRANSPARENT` → `free` | `transparency: transparent` → `free` |
| `kind`, times, dates | `DTSTART`, `DTEND` or `DURATION`: a date is all-day (one day without an end); a timed event without an end ends when it starts | `start`, `end`: `date` is all-day, `dateTime` timed; no end is a deadline |
| `time_zone` | the `DTSTART` zone (`''` for all-day) | `start.timeZone` |
| `rrule`, `exdates`, `rdates` | `RRULE`, `EXDATE`, `RDATE` | `recurrence[]` |
| `original_start` | `RECURRENCE-ID` | `originalStartTime` |

- **Repeats.** A repeating event is one series row. Its rule is checked and normalised (`recurrence.normalize_rrule`);
  one that can't be handled is kept as its first occurrence only, with the rule in `custom_info.unsupported_rrule`.
- **Changed occurrences** become override rows of their series (`recurrence_parent`, `original_start`, `sync_id`
  `<uid>|<original start key>`) and take the series' category. **Cancelled occurrences** become `exdates` of their
  series. An occurrence whose series isn't in the calendar is kept as a one-off event.
- **Zones.** Outlook's Windows zone names are mapped to IANA ones (`WINDOWS_ZONES`); times with no zone are read in
  the calendar's zone.
- **Only changes are written.** A row is saved only when the source changed something, so an unchanged feed writes
  nothing and the events' ETag stays the same. Each write has its own savepoint: one bad item is skipped and
  counted, and the rest of the sync stands.
- **Gone from the source.** A cancelled event becomes `status = cancelled`. An event that is no longer listed: an
  override is deleted (the occurrence goes back to the rule); in an own calendar any other event inside the window
  is marked cancelled with `custom_info.removed_from_source` and comes back if the source lists it again; in a
  subscribed calendar it's deleted.

`_ingest` returns counts (`saved`, `series`, `overrides`, `cancelled_occurrences`, `removed`, `skipped`), which the
worker prints.

## UWaterloo WCMS

`sync_uwaterloo` is simpler: each listed event inside the window is saved by its `uniqueKey` (`title` → `name`,
`content` → `description`, `eventStartDate`/`eventEndDate` → times). No repeats, and nothing is marked cancelled; in
a subscribed calendar, events the site no longer lists are deleted. The window check reads the times as
America/Toronto; the saved event reads a time without an offset in the calendar's zone.

## Errors

| What fails | What happens |
|---|---|
| The fetch or the parse (HTTP error, timeout, too large, not ICS, a blocked link) | The sync returns `False`; no event changes; `last_sync_error` is set and the owner is notified once |
| One item | Skipped and counted in `skipped`; the rest are saved |
| A source that answers slowly | Stopped at the 60-second deadline, as a failure |
| Another sync of the same calendar running | `"busy"`: the automatic run skips it, *Sync now* answers 409 |

Nothing retries by itself: the next automatic run, 30 minutes later, tries again.
