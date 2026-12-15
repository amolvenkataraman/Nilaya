# 3.0 cleanup: duplicates, misplaced code, bugs they cause

From a read-only audit of the v3 branch (14 Dec 2026). Each item names the copy that stays and where it lives.
Tick items off as they land. Phase letters follow the 3.0 plan.

## Bugs the duplicates cause (fix in 3.0, phase B, after the model work)

- [x] **Plain text is HTML-escaped.** bleach on plain-text fields stores `Tom & Jerry <3` as `Tom &amp; Jerry &lt;3`
  and the UI shows the entities: tasks/schemas.py, habits/api.py (strip all tags), calendar api_calendars.py,
  api_events.py, sync.py, photos/api_albums.py (bleach defaults). Keep contacts/records.text (control characters
  out, line ends normalised) as `nilaya/sdk/text.py: plain(text, limit)`; no bleach on plain text. The copy unescapes
  the affected v2 columns (tasks title/description, habit names/notes, calendar and event names/descriptions,
  album names/descriptions). sync.py's "the UI renders descriptions as HTML" is out of date: it doesn't.
- [x] **The server's day where the user's is meant.** `timezone.localdate()` in contacts/api.py (overdue and
  four more), contacts/models.py `next_due`, places/api_v2.py. One home: `nilaya/users/preferences.py` with
  `local_date(user)` and ZoneInfo zones (calendar's `recurrence.zone`/`valid_zone` move there; pytz goes). The
  hand-written copies (contacts/reminders, tasks auto_reminders, api_helpers, api_projects, calendar
  api_insights, photos api_insights, habits `_local_moment`) and the aliases (`user_tz`, `_tz`) use it.
- [x] **Agenda and insights see a different task list than Tasks.** calendar api_insights and the daily agenda
  filter tasks by owner; tasks `visible_tasks` (projects you can open, your loose tasks, tasks assigned to you)
  is right. Tasks offers it as a service; calendar uses that.
- [ ] **Reminder texts ignore the time/date format preferences** (tasks/tasks.py, auto_reminders, contacts
  reminders hard-code strftime). `preferences.format_when(user, dt)`.
- [ ] **Weak URL cleaner.** calendar/service.clean_url accepts credentials and empty hosts; contacts/profiles
  clean_url is the strict one: it moves to nilaya and both use it (notifications' safe_url too, if it fits).
- [ ] **Sharing finds inactive accounts** (photos api_albums, tasks api_projects, api_helpers don't filter
  is_active; calendar does). One `users.find_for_sharing(username)`.
- [x] **Zoneless datetimes** meant the server's zone in tasks: now the user's (`preferences.aware`). Calendar keeps
  the calendar's zone on purpose: an event belongs to its calendar, and the public API has no user.

## One copy, one home (phase B, after the model work)

- [x] Hashed bearer tokens (feeds.Feed, apikeys.Device, apikeys.ApiKey): an abstract `HashedToken` in
  nilaya/tokens.py (issue, from_token, constant-time check; expiry where the model has it).
- [ ] Image upload → safe JPEG (contacts sanitize_photo, users set_picture): `nilaya/images.py` (with EXIF
  rotation, the 40 MP cap, HTTP errors at the API edge).
- [ ] `User.display_name` (≈17 copies of `get_full_name() or username`) and one `UserBrief` schema.
- [ ] iCalendar/vCard text: escape and fold once (feeds/ics.esc is the correct one: vCard's misses `\r`);
  ics.calendar built on calendar_text.
- [ ] Per-user settings rows: an abstract `UserSettings` in the SDK (get-or-default).
- [x] Roles: every member table on sdk `Member` with text roles (the model work does this); photos'
  `subscribe_type__in=(0, 1)` ×7 becomes one `can_edit` query.
- [ ] uuid7 for every new shared row (calendar, photos, tasks, platform still default to uuid4).
- [ ] Bounding box around a point ×4 (none handles the antimeridian; photos' timeline filter does).
- [ ] One upload-size answer (413), one site-URL helper (feeds ×2, notifications), ShotPageOut → PageOut.
- [ ] "At HH:MM today, within a catch-up window" (habits 2 h, daily agenda 3 h): one helper.
- Frontend:
  - [x] one infinite-scroll hook (lib/scroll: useLoadMore, useNextPage, pageScroller; PhotoStream, tasks, Inbox,
    SharedAlbum)
  - [x] one element-size hook (lib/useSize: charts, photo grids, shared albums, the month view).
  - [x] SharedAlbum reuses PhotoStream's tile (apps/photos/PhotoTile.tsx).
  - [x] one colour palette in lib/colour.ts (calendar, tasks, habits) and ColourPicker everywhere.
  - [x] calendar's contact search uses the contacts hook (one cache: contacts' usePeopleSearch).
  - [x] lib/format.ts for durations (calendar Insights and dashboard WeekCard disagree: "45 min" vs "0.8 h"),
    sizes (fmtFileSize for bytes), video lengths; lib/dates dayLabel (past) and dayHeading (upcoming). Relative
    times stay in lib/dates (relTime; the bell's compact `ago`).
  - [x] the bell's app icons/colours come from the apps' manifests (every app's menu entry, lib/apps.ts EVERYTHING).
  - [x] shared pieces out of pages/: photos/util (used by places, public), settings ItemRow and PictureDialog,
    contacts FileDrop (places import and the picture dialog build their own). photos/util is Photos' areaLink.ts
    (Places gets it through Photos' exports); ItemRow and FileDrop are in components/ui (the SDK's UI kit), and the
    places import and the picture dialog use FileDrop; PictureDialog is the shell's (shell/users/).

## Into the app that owns it (phase D: apps register these through register(ctx))

- [x] Feeds: calendar and tasks build their own feeds (apps/calendar/feed.py, apps/tasks/feed.py); nilaya/feeds
  keeps tokens, routing and headers (once).
- [x] Maintenance jobs: the photo jobs move to apps/photos/maintenance.py; the platform keeps Job, Option and the
  registry.
- [x] Photo place naming (nilaya/geo/naming.py) → apps/photos (place_names.py; geo/naming.py keeps what a place is
  called, which place search shows too); local file serving (nilaya/localfiles.py, uses
  photos' signing) → apps/photos.
- [x] Reminders: calendar event reminders, the daily agenda and deadline copies leave tasks/auto_reminders.py
  for apps/calendar/reminders.py (each app its own settings: the model work splits ReminderSettings).
- [x] API guide intros: each app's own (nilaya/api_guides.py keeps the machinery).
- [x] No app imports another's API modules (places and calendar import photos.api_v2 `library`, PhotoOut):
  photos offers `library` as a service.
- [x] Contacts merge stops editing calendar rows: calendar listens to contacts_merged (the model work).
