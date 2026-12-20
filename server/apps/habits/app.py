"""Habits plugs into the platform here (manifest: [server] register = "apps.habits.app:register", docs/APPS.md)."""

INTRO = """Track habits you want to build (or limit), one entry per habit per day.

- **Days are the user's local calendar dates** (their profile time zone), as `YYYY-MM-DD`. "Today" and
  `POST {id}/check` always use the user's date, not the server's. Any past day from `start_on` on can
  be logged or edited (backfill); future days can't (400).
- **Kinds:** `yesno` (an entry's `value` is 1 = done, 0 = not) or `measurable` (an amount in `unit`,
  e.g. 8 glasses, 20 minutes, 5 km).
- **Goals:** `goal` `at_least` or `at_most` a `target` per `period` (`day`, `week`, `month`).
  "At least 3 times a week" = yesno, at_least, target 3, period week. "At most 2 coffees a day" =
  measurable, at_most, target 2, unit "coffees". `at_most` needs a measurable habit; an unlogged day
  counts as 0, so it's kept unless you log going over.
- **Schedule:** `daily`, `weekdays` (bitmask, Monday = 1, Tuesday = 2, Wednesday = 4 ... Sunday = 64;
  127 = every day) or `interval` (every `interval` days from `start_on`). Days off the schedule never
  break a streak; logging one anyway counts as a bonus.
- **Skipping** (`skipped: true` on an entry) excuses a day: it neither counts nor breaks the streak. For
  week/month goals, skipped days scale the target down in proportion. Pausing a habit (`paused: true`)
  stops reminders; resuming marks the paused days as skipped. Archived habits leave Today but keep stats.
- **Streaks** count days, or weeks/months for week/month goals (`streak_unit`). Only a missed day/period
  breaks one; today (or this week) not done yet is still pending.
- **Score** is a smoothed habit strength from 0 to 100 (recent days weigh more, like Loop Habit Tracker).
- **Heatmap** `levels` has one character per day from `start` to `end` (today): `0`-`4` intensity,
  `s` skipped, `o` not scheduled, `-` before the habit started. `values` holds each day's amount (or null).
- **Today's flags** (`GET today`, `POST {id}/check`), kept separate on purpose:
  `done` = a finished checklist item (an `at_least` habit whose day/period goal is met; always false for
  `at_most`); `goal_met` = the goal is reached, or an `at_most` limit is kept so far; `done_today` = today's
  own entry does the job (a ticked yes/no habit, a daily amount reached, or anything logged towards a
  week/month goal), so a weekly habit ticked today is `done_today` but not `done` until the week's goal
  is met; `status` sums it up in one word: `done`, `partial` (progress, goal not met yet), `pending`,
  `kept` / `over` (limits), `skipped`, `off` (not scheduled today, or paused). Show a tick for
  `done_today`, a finished row for `done`, and limits by `kept` / `over`.
- **Reminders:** `reminder_time` (local `HH:MM`) on `reminder_days` (same bitmask) notifies through the
  user's notification channels if the habit isn't done yet. `PATCH settings` turns on an evening nudge
  ("2 habits left today").

Phone shortcut: `POST /api/v3/habits/{id}/check` with an API key (`habits:write`) and no body toggles a
yes/no habit for today, or adds 1 to a measurable one; send `{"amount": 250}` to add more,
`{"done": true}` to set it explicitly, or `{"date": "YYYY-MM-DD"}` for an earlier day."""


def register(ctx):
    ctx.guide(INTRO)
