# Calendar data model

The Calendar app (`apps.calendar`, label `calendar`): calendars, who can see them, invite codes, event categories,
events with their reminders and attendees, and each person's reminder settings. Models are in
`server/apps/calendar/models.py`; the one migration, `0001_initial`, is written from them.

- Own, subscribed and generated calendars, and what a synced event lets people change: [KINDS.md](KINDS.md).
- Importing from iCalendar links, Google and UWaterloo: [ETL_PIPELINES.md](ETL_PIPELINES.md).
- Tasks are their own app: [../tasks/DATA_MODEL.md](../tasks/DATA_MODEL.md).
- Coming from v2: [../v3/DATA_MODEL.md](../v3/DATA_MODEL.md) has the renames, table by table.

```mermaid
erDiagram
    User ||--o{ Calendar : owns
    User ||--o{ Member : "is"
    Calendar ||--o{ Member : "shared with"
    Calendar ||--o{ Invite : ""
    Calendar ||--o{ Event : ""
    User ||--o{ Category : owns
    Category |o--o{ Event : ""
    Event |o--o{ Event : "changed occurrences"
    Event ||--o{ EventReminder : ""
    Event ||--o{ Attendee : ""
    User ||--o| Settings : ""
```

`User` is the platform's `users.User`. Rows another app owns are pointed at by a UUID with no foreign key
(`place_ref`, `contact_ref`); when such a row goes, `receivers.py` clears or moves the refs (connected in `app.py`).

## `Calendar`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | uuid7 for new rows |
| `legacy_id` | int, null, unique | v2's integer id, so public links made before 3.0 still work (`Calendar.by_link`); null for new calendars |
| `name` | char(64) | not unique |
| `owner` | FK → User | CASCADE |
| `colour` | char(7) | `#rrggbb`, `''` = none |
| `icon` | char(24) | a key from `ICONS`, `''` = none |
| `description` | text | |
| `public` | bool | anyone with the link sees its events (`/api/v3/calendar/public/`) |
| `active` | bool | off: hidden everywhere and left out of sync and reminders, but kept |
| `source` | text choice | `''` (none), `ics`, `google`, `wcms`: where its events sync from |
| `calendar_url` | char(256) | the iCalendar link, Google calendar id or WCMS site; `''` for none |
| `kind` | text choice | `own`, `subscribed`, `generated` ([KINDS.md](KINDS.md)) |
| `generator` | JSON, null | a generated calendar's `{"provider": key, "spec": {...}}` |
| `time_zone` | char(64) | IANA name; `''` = the server's (`[site] time_zone`) |
| `tags` | JSON list | |
| `auto_sync` | bool | synced every 30 minutes (`calendar-autosync`) |
| `sync_past_months`, `sync_future_months` | small int | the sync window: from the first of this month minus past months to the first of this month plus future months (defaults 1 and 12) |
| `last_synced_at` | datetime, null | the last sync that worked |
| `last_sync_error` | text | `''` when the last sync worked |
| `sync_etag`, `sync_last_modified` | char | from the feed's last answer, for a conditional GET next time |
| `created_at`, `updated_at` | datetime | |

`role_of(user)` gives `owner` (always, for the owner), else the member row's role, else None. Owners and admins
edit (`EDITORS`).

## `Member`

Someone's access to a calendar. It subclasses the SDK's `Member` (`nilaya.sdk.models`), so it has `user`, `role`
and `visible` like every member table. The owner has a row too: it holds their own colour, visibility and reminder
switch.

| Field | Type | Notes |
|---|---|---|
| `id` | bigint | |
| `calendar` | FK → Calendar | CASCADE; `related_name='members'` |
| `user` | FK → User | CASCADE |
| `role` | text choice | `owner`, `admin` (edits), `viewer` (reads) |
| `visible` | bool | shown in this person's views |
| `busy_detail` | text choice | what they share as availability (`/calendar/availability`): `none`, `type` (busy times of the work-like starter categories, `TYPE_BUSY_CATEGORIES`) or `all` |
| `colour` | char(7) | their colour for the calendar; `''` = the calendar's |
| `notify` | bool | false: no automatic reminders from this calendar |

Unique (`calendar`, `user`).

## `Invite`

A code that adds whoever enters it to a calendar.

| Field | Type | Notes |
|---|---|---|
| `id` | bigint | |
| `calendar` | FK → Calendar | CASCADE |
| `code` | char(8), unique | |
| `uses` | int | how many joined with it |
| `active` | bool | |
| `expires_at` | datetime, null | null = never |
| `max_uses` | positive int, null | null = unlimited |
| `role` | text choice | `admin` or `viewer`: what joining gives |

`problem()` says why a code can't be used now; `claim()` counts a use atomically within `max_uses`.

## `Category`

A person's event categories. An event uses its calendar owner's categories.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | |
| `owner` | FK → User | CASCADE |
| `name` | char(64) | |
| `colour` | char(7) | `''` = the calendar's colour |
| `icon` | char(24) | |
| `position` | int | order in lists |
| `key` | char(16) | a starter category's stable name (`STARTER_CATEGORIES`: `uncategorized`, `meeting`, `focus`, `break`, `study`, `work`, `personal`, `exam`, `lecture`, `other`); `''` for one the person made |
| `created_at`, `updated_at` | datetime | |

Unique (`owner`, `key`) where `key` isn't empty. The key stays when a category is renamed, so code finds "the
meeting category" whatever it's called (Insights' meeting and focus hours). Everyone gets the starter set the first
time they need a category (`ensure_defaults`). `uncategorized` is each owner's default: events without a category
get it, it can't be deleted, and it isn't exported as an ICS category. `tech_break` exists only in data copied from v2.

## `Event`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | |
| `calendar` | FK → Calendar | CASCADE |
| `name` | char(256) | |
| `kind` | text choice | `event` (start and end), `all_day`, `deadline` (no end) |
| `start_at`, `end_at` | datetime | UTC instants; `end_at` null for a deadline |
| `start_on`, `end_on` | date, null | all-day events only; end exclusive |
| `category` | FK → Category, null | SET_NULL; filled with the owner's default on save |
| `priority` | small int, 0–20 | default 10; the reminder urgency, as a task's (15 and up remind as high priority) |
| `location` | char(256), null | free text |
| `place_ref` | UUID, null, indexed | a Places place |
| `meeting_url` | URL(500) | |
| `description` | text | plain text |
| `status` | text choice | `confirmed`, `tentative`, `cancelled` |
| `transparency` | text choice | `busy`, `free` (shown as free in availability) |
| `visibility` | text choice | `default`, `public`, `private` (others see it as "Busy") |
| `colour`, `icon` | char | override the category's and calendar's; `''` = none |
| `tags` | JSON list | |
| `time_zone` | char(64) | the zone it repeats in; `''` = the calendar's |
| `rrule` | text | RFC 5545 rule; `''` = doesn't repeat |
| `exdates`, `rdates` | JSON lists | occurrence keys, `YYYY-MM-DDTHH:MM:SSZ` |
| `recurrence_end` | datetime, null | end of the last occurrence; null = forever. Derived from the rule |
| `recurrence_parent` | FK → Event, null | CASCADE; set on a changed occurrence (an override row) |
| `original_start` | datetime, null | which occurrence an override replaces |
| `sync_id` | char(256), null | the source's id: the ICS UID, Google event id or WCMS key; overrides use `<uid>\|<original start key>` |
| `custom_info` | JSON | what a sync keeps about the source's copy (`removed_from_source`, `unsupported_rrule`) |
| `created_at`, `updated_at` | datetime | |
| `created_by` | FK → User, null | SET_NULL |

Indexes: (`calendar`, `start_at`) and (`calendar`, `end_at`). Unique (`calendar`, `sync_id`) where `sync_id` is set,
and (`recurrence_parent`, `original_start`) for overrides.

**Times.** `normalize()`, run on every save and bulk create, keeps the derived columns right: an all-day event's
dates are the truth and `start_at`/`end_at` are their local midnights in the event's calendar zone; a timed event's
kind follows its end (no end: a deadline); a new deadline is `free` unless said otherwise; a timed event without an
end gets an hour. It also works out `recurrence_end` and fills the default category.

**Repeats.** A repeating event is one row with an `rrule`, not one row per occurrence. A changed occurrence is a
row of its own pointing at its series (`recurrence_parent`, `original_start`); a deleted one is an `exdate`.
Clients name occurrences `<series uuid>:<original start key>` (`Event.ident`). Moving a series to another calendar
takes its overrides along. The expansion is in `recurrence.py` and `service.py`.

`display_colour()` picks the event's colour, then its category's, then the member's, then the calendar's; a
private event shown as busy takes only the member's or calendar's.

## `EventReminder`

An event's own reminder lead times. When an event has any, they replace each member's `Settings` lead for it.

| Field | Type | Notes |
|---|---|---|
| `event` | FK → Event | CASCADE; `related_name='reminders'` |
| `minutes_before` | positive int | |

Unique (`event`, `minutes_before`).

## `Attendee`

| Field | Type | Notes |
|---|---|---|
| `id` | bigint | |
| `event` | FK → Event | CASCADE; `related_name='attendees'` |
| `contact_ref` | UUID, null, indexed | a Contacts contact; cleared when it's deleted, moved when contacts are merged |
| `user` | FK → User, null | SET_NULL; an account on this server |
| `name`, `email` | char | kept when the contact goes |
| `rsvp` | text choice | `needs_action`, `accepted`, `declined`, `tentative` |
| `is_organizer` | bool | |

## `Settings`

One row per person: their automatic calendar reminders (`reminders.py`). Made on first use (`Settings.for_user`).

| Field | Type | Notes |
|---|---|---|
| `user` | one-to-one → User | CASCADE |
| `event_minutes` | positive int | before timed events; default 15; 0 = off |
| `deadline_minutes` | positive int | before deadlines; default 1440; 0 = off |
| `daily_agenda` | bool | a morning summary of the day |
| `agenda_time` | time | default 07:30 |
| `deadlines_to_tasks` | bool | copy upcoming deadlines into the Tasks Inbox (the `calendar.tasks` integration) |
