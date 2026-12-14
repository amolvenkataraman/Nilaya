# Nilaya 3.0 data model

3.0 starts from a fresh database (one `0001` per app, written from the models) that `tools/port_from_v2` fills
from a v2 database. This page is the rule book and the field-by-field list; the copy script follows it.

## Rules

1. **Ids.** UUID primary keys on every row that can be shared or later sent to another server; new rows get
   time-ordered UUIDv7 (`nilaya.sdk.ids.uuid7`). bigint stays for local, high-volume rows (faces, habit entries, sent
   reminders, usage, member rows, reminders). Every UUID that exists in v2 is kept by the copy.
2. **Who.** `owner` is the account that owns a row. `account` is a site account a row is linked to (a contact who
   has an account here). `user` appears only in member rows and per-user rows (settings, preferences).
3. **Time.** A datetime named after something that happens ends in `_at` (`created_at`, `due_at`, `read_at`); a
   date ends in `_on` (`paused_on`, `start_on`). A field that *is* the date with no subject keeps a plain name
   (`Entry.date`, `Interaction.date`). Every shared row has `created_at` and `updated_at`.
4. **Choices** are text (`role = "admin"`, `source = "google"`). Ordered scales stay numbers (priority).
5. **Units** are in the name: `size_kb`, `duration_s`, `offset_s`, `repeat_every_s`, `time_spent_min`.
6. **No colour** is `''` on every colour field (never NULL, never `#000000`). Colours are lowercase `#rrggbb`.
7. **One sharing shape.** Every member table subclasses `nilaya.sdk.models.Member` (`user`, `role`, `visible`)
   and adds its thing's foreign key with a unique (thing, user).
8. **No foreign key crosses apps.** A row points at another app's row with a `<thing>_ref` UUID (no constraint);
   the owning app sends a signal when such a row goes (`nilaya.sdk.signals`), and the pointing app clears or moves
   its refs. Foreign keys to `users.User` are the platform's and are fine everywhere.
9. **JSON that code filters on is a column.** JSON stays for free-form data (`config`, `preferences`, `exif`).
10. **Photo times are untouched.** `Photo.date_taken` and the daily view keep v2's meaning exactly.

## Platform

| v2 | 3.0 | Changes |
|---|---|---|
| `users` (v2's user model) | `users.User` | + `kind` (member, friend, guest, remote, service; default member), + `home` (blank: this server). `timezone` → `time_zone`. `description` default `''`. Dropped: `friends`, `newuser`, `birthday`. |
| `users.UserGroup` | same | `picture` upload path `users/group_pictures` (no doubled `media/`); `description` default `''` |
| `users.FriendRequest` | dropped | |
| `users.TwoFactor` | same | `enabled_on` → `enabled_at` |
| `apikeys.Device` | same | `created_on`/`last_used_on` → `created_at`/`last_used_at` |
| `apikeys.ApiKey` | same | `created_on`, `expires_on`, `last_used_on` → `_at` |
| `notifications.Notification` | same | `created_on`, `expires_on` → `_at`. Dropped `device_group`. `user` stays (per-user row). |
| `notifications.NotificationChannel` | same | `created_on` → `created_at` |
| `notifications.ReminderSettings` | split | event, deadline, agenda and deadlines-to-tasks fields → `calendar.Settings`; `todo_minutes` → `tasks.Settings.reminder_minutes` |
| `notifications.SentReminder` | same | `sent_on` → `sent_at` |
| `feeds.Feed` | same | `created_on`, `last_fetched_on` → `_at` |
| `maintenance.Run` | same | `created_on`, `started_on`, `finished_on` → `_at`; `heartbeat` → `heartbeat_at` |
| `analytics.Usage` | same | |

## Calendar (`apps.calendar`, label `calendar`)

| v2 | 3.0 | Changes |
|---|---|---|
| `Calendar` | same | UUID id; + `legacy_id` (v2's integer, for old public links; null for new). `calendar_type` 0/1/2/50 → `source` `''`/`ics`/`google`/`wcms`. `calendar_url` never NULL (`''` for none). `colour` default `''`. |
| `Subscriber` | `Member` | `subscribe_type` 0/1/2 → `role` `owner`/`admin`/`viewer` (the owner keeps a member row: it holds their colour, visibility and reminder switch). `display_busy` 0/1/2 → `busy_detail` `none`/`type`/`all`. `colour` NULL → `''`. Unique (calendar, user). |
| `Invite` | same | `role` 1/2 → `admin`/`viewer`. `expires_on` → `expires_at`. |
| `EventCategory` | `Category` | UUID id. `legacy_id` → `key`, a starter category's stable name (0 `uncategorized`, 1 `meeting`, 2 `focus`, 3 `break`, 4 `study`, 5 `work`, 6 `personal`, 7 `tech_break`, 8 `exam`, 9 `lecture`, 100 `other`; '' for the user's own), unique per owner: code finds "the meeting category" by key, whatever it's called. `uncategorized` is the default: one per owner, can't be deleted, left out of exported CATEGORIES. |
| `Event` | same | `startdate`/`enddate` → `start_at`/`end_at`; `start_date`/`end_date` → `start_on`/`end_on`; `event_category` → `category`; `place` FK → `place_ref` UUID; + `priority` (0–20, default 10: the reminder urgency, from v2's `custom_info.legacy_priority`); `created_on`/`updated_on` → `_at`; `colour`/`icon`/`description` never NULL. Dropped `allday`, the numeric `category` (and the API's `legacy_category`), `custom_info`'s `legacy_*` keys. |
| `EventReminder` | same | |
| `EventAttendee` | `Attendee` | `contact` FK → `contact_ref` UUID |
| `CalendarMigrationLog` | dropped | |
| `Todo` | moves to Tasks | |
| — | `Settings` (per user) | `event_minutes`, `deadline_minutes`, `daily_agenda`, `agenda_time`, `deadlines_to_tasks` from `notifications.ReminderSettings` |

## Tasks (`apps.tasks`)

| v2 | 3.0 | Changes |
|---|---|---|
| `calendar.Todo` | `tasks.Task` | `user` → `owner`; `name` → `title`; `complete_by` → `due_at`; `start_on` → `start_at`; `completed`/`completed_on` → `done`/`done_at`; `repeat_mode` 0–3 → `repeat` `''`/`after_due`/`monthly`/`after_done`; `repeat_every` → `repeat_every_s`; `time_spent` → `time_spent_min`; `custom_info.event_id` → `event_ref` (text: an event UUID or `<series uuid>:<occurrence>`), `.end` → `end_at`, `.ref` → `import_ref` (the original app's id), the repeat keys (`repeat_day`, `last_shift_s`, `last_done`, `times_done`) → `repeat_state` JSON, `.calendar` dropped (the event has it); `created_on`/`updated_on` → `_at`; `description` never NULL. Dropped `status`. |
| `Project` | same | `created_on`/`updated_on` → `_at` |
| `ProjectMember` | `Member` | `role` 0/1/2 → `read`/`write`/`admin` |
| `Bucket`, `Label` | same | UUID ids (saved-view filters follow) |
| `Reminder` | same | `todo` → `task`; `offset` → `offset_s`; `relative_to` choices `''`/`due`/`start` |
| `Comment` | same | `todo` → `task`; `created_on`/`edited_on` → `_at` |
| `Relation` | same | `todo`/`other` → `task`/`other`; `kind` choices |
| `SavedView` | same | filter ids follow the new ids |
| — | `Settings` (per user) | `reminder_minutes` from `ReminderSettings.todo_minutes` |

## Habits, Contacts, Places

| v2 | 3.0 | Changes |
|---|---|---|
| `habits.Habit` | same | `user` → `owner`; `start_date`/`end_date` → `start_on`/`end_on`; `created_on`/`updated_on` → `_at` |
| `habits.Entry` | same | `updated_on` → `updated_at` |
| `contacts.Person` | `contacts.Contact` | `user` → `account`; `created_on`/`updated_on` → `_at`; `anniversary` → `anniversary_on` |
| `contacts.Tag` | same | UUID id |
| `contacts.Interaction`, `Relationship` | same | `person`/`other` → `contact`/`other`; `created_on` → `_at` |
| `contacts.DismissedDuplicate` | same | dropped `owner` |
| `places.LocationGroup` | `places.Group` | UUID id; `is_public` → `public`; + `created_at`, `updated_at` |
| `places.Location` | `places.Place` | + `created_at`; `updated_on` → `updated_at`; `address` never NULL |
| `places.GroupPreference` | same | |

## Photos

| v2 | 3.0 | Changes |
|---|---|---|
| `Album` | `Library` | `location` → `path`; `kind` stays text. Dropped `parent_album`, `oldestdate`, `newestdate`, `picture`. Keeps its bigint id. |
| `Album_Subscriber` | `LibraryMember` | `subscribe_type` → `role` (`owner`, `editor`, `viewer`); unique (library, user) |
| `Photo` | same | `album` → `library`; `filepath` 512 long; `kind` 0/1 → `photo`/`screenshot`; `device` → `''`/`phone`/`tablet`/`computer`; `orientation` → small integer; `size`/`size_total` → `size_kb`/`size_total_kb`; `length` → `duration_s`; `main_color` → `colour`; `photo_exif_tags` → `exif`. Dropped `metadata`. `date_taken`, paths and hashes unchanged. |
| `ShareAlbum` | `Album` | same UUIDs; + `created_at`, `updated_at` |
| `ShareAlbum_Photo` | `AlbumPhoto` | unique (album, photo); + `added_at`, `position` |
| `ShareAlbum_Subscriber` | `AlbumMember` | `role` (`owner`, `editor`, `viewer`) |
| `Person` | `FacePerson` | `contact` FK → `contact_ref` UUID |
| `FaceAssignment` | same | `account` → `user`; `source` 0–3 → `auto`/`confirmed`/`rejected`/`hidden` |
| `Face`, `ScreenshotCandidate` | same | |
