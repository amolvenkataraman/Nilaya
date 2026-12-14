"""Tasks plugs into the platform here (manifest: [server] register = "apps.tasks.app:register", docs/APPS.md)."""

from . import feed

INTRO = """A Vikunja-class task manager built around projects.

- **Projects** nest via `parent_id`. Every user has exactly one **Inbox** (`is_inbox`), where tasks without
  a project go. Projects can be shared with members (role `read`, `write` or `admin`).
- **Buckets** are kanban columns. Exactly one per project may be `is_done`: moving a task into it completes the
  task, and completing a task moves it there. `limit` is a WIP limit; a move into a full column returns 400.
- **Priority** is 0–20: 0 None, 5 Low, 10 Medium (the default), 15 High, 20 Urgent. `priority_label` gives the name.
- **Importing from another app:** `POST /` also takes `done` + `done_at` (create it already completed, at that time), `created_at`, `end` and `import_ref` (the original id, e.g. `vikunja:#12`); `PATCH` takes `done_at`, `created_at`, `end` and `import_ref` to backfill. Dates must be in the past.
- **Repeating** (`repeat`): `""` none, `after_due` every `repeat_every_s` seconds after the due date, `monthly`,
  `after_done` every `repeat_every_s` seconds after completion. Completing a repeating task moves its dates forward and
  keeps it open (`POST {id}/done` returns `repeated: true`).
- **Reminders:** absolute (`at`) or relative (`relative_to: due|start`, `offset_s` in seconds, negative = before).
  They're delivered through the user's notification channels. `GET|PATCH settings` holds the automatic reminder
  before tasks that have none of their own (`reminder_minutes`, 0 = off).
- **Quick add** (`POST quick {text}`) parses natural language:
  `Pay rent tomorrow 5pm *bills +Home !3 every month` gives labels `*word` or `*"two words"`,
  project `+Name`, priority `!1`–`!4`, dates (today, tomorrow, fri, next week, Nov 20, 2026-12-01, in 3 days,
  5pm, 17:30) and repeats (daily, weekly, every 2 days, every month).
- **List filters** combine: `view` (today, upcoming, overdue, nodate, favorites, assigned, done), `project`,
  `label=<id>,<id>` (all must match), `priority_min`, `q`, `due_before`/`due_after`, `parent`, `top_level`, `bucket`
  (a board column; needs `project`), `sort`. Saved views (`/views`) store these parameters as JSON.
- **Paging:** `GET /` returns `{items, total, next}`, 100 tasks by default (`limit` up to 500). Pass the returned
  `next` as `cursor` for the following page until it's null; cursors are keyset (stable while tasks change) and
  belong to their `sort`. `count=false` skips `total` (null) on later pages. `offset` still works without a cursor.
- **Board:** `GET projects/{id}/board?per=50` returns every column with `total`/`open` counts and its first `per`
  top-level tasks plus a `next` cursor (page on with `GET /?project=…&bucket=…&top_level=true&sort=position&cursor=…`);
  `items=false` returns counts only. Projects carry `open_count` and `done_count`.
- **Ordering:** `POST projects/{id}/place {ids, after|before}` puts tasks right after (or before) another task;
  `POST {id}/move` takes `after`/`before` too. The server picks positions between the neighbours, renumbering the
  project only when they're too close (`renumbered: true`). `reorder {ids}` still sets positions 0..n.
- **Bulk:** `POST bulk {ids (≤500) | filter, action}` with `action` done, reopen, update (`priority`, `favorite`,
  `due`, `due_day` keeping each task's time, `clear_due`, `add_label`, `remove_label`), move (`project_id`) or
  delete. `filter` takes the list filters and covers up to 5000 matching tasks (`more: true` when there are more).
  Tasks you can't edit are skipped and counted in `failed`; with `ids` the changed tasks come back in `tasks`.
- Relations are stored in both directions (blocks ↔ blocked_by, precedes ↔ follows, duplicate_of ↔ duplicated_by)."""


def register(ctx):
    ctx.feed("tasks", feed.build)
    ctx.guide(INTRO)
