# Tasks data model

The Tasks app (`apps.tasks`, label `tasks`): projects (lists) with kanban buckets and members, labels, tasks with
reminders, comments and relations, saved views, and each person's reminder setting. Models are in
`server/apps/tasks/models.py`. Coming from v2, where tasks were the calendar's `Todo`:
[../v3/DATA_MODEL.md](../v3/DATA_MODEL.md).

```mermaid
erDiagram
    User ||--o{ Project : owns
    Project |o--o{ Project : "sub-projects"
    Project ||--o{ Member : "shared with"
    Project ||--o{ Bucket : ""
    Project |o--o{ Task : ""
    Bucket |o--o{ Task : ""
    Task |o--o{ Task : subtasks
    Task }o--o{ Label : ""
    Task ||--o{ Reminder : ""
    Task ||--o{ Comment : ""
    Task ||--o{ Relation : ""
    User ||--o{ SavedView : owns
```

## `Project`

A list of tasks. Everyone has one Inbox (`is_inbox`), made on first use (`service.ensure_inbox`).

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | |
| `owner` | FK → User | CASCADE |
| `parent` | FK → Project, null | CASCADE; nested projects |
| `name` | char(128) | |
| `description` | text | |
| `colour` | char(7) | `''` = none |
| `is_inbox`, `archived`, `favorite` | bool | |
| `position` | float | order in lists |
| `default_view` | char(8) | `list`, `board`, `table` or `calendar` |
| `remind` | text choice | who gets its tasks' reminders: `both` (creator and assignees), `creator`, `assignees` |
| `reminder_minutes` | JSON list | lead times for its tasks without reminders of their own; replace each person's `Settings.reminder_minutes` (`[]` = theirs) |
| `created_at`, `updated_at` | datetime | |

Unique: one Inbox per owner (`tasks_one_inbox_per_user`).

## `Member`

Someone a project is shared with; the owner isn't a member. Subclasses the SDK's `Member` (`user`, `role`,
`visible`). Roles in rising order: `read`, `write` (the default), `admin`. Unique (`project`, `user`).

## `Bucket`

A kanban column of a project: `id` (UUID), `project` (CASCADE), `name`, `position`, `limit` (0 = no WIP limit),
`is_done` (moving a task into it completes the task), `created_at`, `updated_at`.

## `Label`

`id` (UUID), `owner`, `name` (char 48), `colour`, `created_at`, `updated_at`. Unique (`owner`, `name`).

## `Task`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | |
| `parent` | FK → Task, null | CASCADE: subtasks go with their parent |
| `owner` | FK → User | CASCADE; who made it |
| `title` | char(256) | plain text |
| `description` | text | |
| `priority` | small int | 0–20, default 10 (None, Low, Medium, High, Urgent in steps of 5) |
| `done` | bool | |
| `due_at`, `start_at`, `end_at` | datetime, null | `end_at`: an end kept from imports |
| `done_at` | datetime, null | |
| `percent_complete` | small int, null | 0–100 |
| `time_spent_min` | small int, null | minutes |
| `project` | FK → Project, null | CASCADE; null = a loose task |
| `bucket` | FK → Bucket, null | SET_NULL |
| `position` | float | manual order in a project |
| `labels` | M2M → Label | |
| `assignees` | M2M → User | |
| `repeat` | text choice | `''` (doesn't repeat), `after_due`, `monthly`, `after_done` |
| `repeat_every_s` | positive int, null | the interval for `after_due` and `after_done` |
| `repeat_state` | JSON | where a repeat stands (`service.set_done`): `repeat_day`, `last_done`, `last_shift_s`, `times_done` |
| `favorite` | bool | |
| `colour` | char(7) | |
| `event_ref` | char(80), indexed | the calendar event it was made from: an event UUID or `<series uuid>:<occurrence>`; no foreign key |
| `import_ref` | char(64) | the original app's id, for imports |
| `created_at`, `updated_at` | datetime | |

Indexes, for the lists' filters and sorts: (`project`, `done`, `position`), (`owner`, `done`), (`done`, `due_at`),
(`done`, `done_at`), (`updated_at`).

Who sees a task (`service.visible_tasks`): tasks in projects you can open, your own loose tasks, and tasks assigned
to you. Calendar's agenda and Insights use the same list.

## `Reminder`

| Field | Type | Notes |
|---|---|---|
| `id` | bigint | |
| `task` | FK → Task | CASCADE |
| `at` | datetime, null | an absolute reminder |
| `relative_to` | text choice | `''` (at `at`), `due`, `start` |
| `offset_s` | int | from the due or start time; negative = before |
| `fire_at` | datetime, null, indexed | the resolved time, kept in step with the task (`resolve()`) |
| `sent_at` | datetime, null | |

## `Comment`, `Relation`, `SavedView`

- `Comment`: `id` (UUID), `task`, `author` (FK → User), `body`, `created_at`, `edited_at`.
- `Relation`: a directed link between two tasks, `kind` one of `related`, `blocks`/`blocked_by`,
  `duplicate_of`/`duplicated_by`, `precedes`/`follows`. The inverse row is made with it. Unique (`task`, `other`,
  `kind`).
- `SavedView`: a saved filter ("smart list"): `id` (UUID), `owner`, `name`, `filters` (the task list's query
  parameters as JSON), `position`.

## `Settings`

One row per person (`Settings.for_user`): `reminder_minutes` (default 60), how long before a task is due it reminds,
for tasks without reminders of their own; 0 = off. Sent by `auto_reminders.py` to the people
`service.reminder_recipients` names.
