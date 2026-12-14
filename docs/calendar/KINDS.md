# Calendar kinds

Every calendar has a `kind` (`Calendar.kind`, `CalendarOut.kind`). Constants live in `scheduler/calendar_kinds.json`.

| Kind | Events come from | Events can be | Listed in |
|------|------------------|---------------|-----------|
| `own` | you, and optionally a source (iCalendar link, public Google calendar, UWaterloo WCMS) synced over a window of months | yours: anything. Synced ones: only the fields a sync never writes | `GET /calendar/calendars` |
| `subscribed` | one source, all of it (no window): an iCalendar link, a public Google calendar or UWaterloo WCMS; what leaves the source is deleted | nothing: no adding, editing or deleting | `GET /calendar/calendars` |
| `generated` | a provider, computed on request; nothing stored | nothing | `GET /calendar/calendars?generated=true` only |

Calendar-level settings (name, colours, icon, time zone, auto-sync, sharing, …) stay editable for owners and admins
in every kind. A subscribed calendar can become `own` (`PATCH {"kind": "own"}`; its events stay and keep syncing);
nothing else changes kind. Django admin can edit any row, but the next sync overwrites what the source owns.

## Synced events

An event is *synced* when it has a `sync_id` and its calendar still has a source. A sync writes its name, description,
location, status, show-as (transparency), time zone, kind, times and dates, repeat rule, exceptions and dates, and
(for changed occurrences) which occurrence it replaces. People may change only what a sync never writes,
`synced_editable` in `calendar_kinds.json`:

`category_id`/`category`, `colour`, `icon`, `tags`, `visibility`, `meeting_url`, `place_id`, `reminders`,
`completed`, `priority`, and its attendees.

The server enforces this on every write path (`scheduler/api_events.py`): `PATCH` with any other field is 403 (so is
drag/resize, which sends times), `DELETE` is 403, a synced series changes only as a whole (`scope=all`) or where the
source itself changed an occurrence, and events can't be moved into or created in a subscribed or generated calendar.
Duplicating a synced event makes an ordinary event of your own. Disconnecting a calendar (`calendar_type: 0`) makes
its events fully yours.

Every event in a list or detail carries `access` for the caller: `full`, `limited` (synced) or `none` (no edit rights,
or a subscribed or generated calendar). `GET /calendar/kinds` returns `synced_editable` and the providers.

## Generated calendars and providers

A generated calendar is a `Calendar` with `kind: "generated"` and `generator: {"provider": key, "spec": {...}}`.
Providers are registered in `calendar_kinds.json` under `generated.providers` (key → dotted `path`, `label`,
`description`, `example` spec); another project plugs in by adding an entry whose `path` it can import. A provider is a
class with:

```python
class Provider:
    version = 1  # optional: bump to drop cached results after a change

    def clean(self, spec: dict) -> dict: ...
        # the spec checked and normalised; ValueError with a readable reason otherwise

    def generate(self, spec: dict, first: date, last: date, tz: ZoneInfo) -> Iterable[Occurrence]: ...
        # what falls on the local days first..last (inclusive) in tz, the calendar's zone
```

`Occurrence` (`scheduler/generators.py`): `uid` (stable, unique in the calendar, starting with its local date
`YYYY-MM-DD`), `name`, `start`/`end` (dates for all-day, end exclusive; aware datetimes for timed, no end = a
deadline), optional `description`, `colour` (#rrggbb), `icon`, `tags`, `busy`. Something that needs a place
(sunrise, a region's holidays) takes it from its spec; the calendar's `time_zone` is set from the account's on
creation.

`generate` must be pure: results are cached per provider, version, spec, zone and days for
`generated.cache_seconds`. Event ids are `gen:<calendar id>:<uid>`; `GET /calendar/events/gen:…` regenerates that day
to find one.

No provider is built in yet, and the web app doesn't show generated calendars: they're for the API, and for the
providers to come.

## Loading

`GET /calendar/events` lists own and subscribed calendars. Generated calendars are listed only when asked for by id
(`calendar=<id>&calendar=<id>`), so they never hold up the main request. Each uncached generation is timed per provider
(a running average); above `generated.slow_ms` the provider is *slow* (`generator.slow` on the calendar). A client
asks for its fast generated calendars in one request and for each slow one separately, alongside the main events
request, so each arrives when ready.

## Migration (0041)

Existing calendars stay `own`, except clear mirrors of a source, which become `subscribed`: a source of any kind that
syncs automatically, where every event came from it and none was changed in a field a sync doesn't write, is
cancelled or has left the source. Nothing is deleted by the migration; each synced calendar's outcome and reason is
recorded in `CalendarMigrationLog` (step `0041_calendar_kinds`, see `manage.py calendar_migration_report`).
