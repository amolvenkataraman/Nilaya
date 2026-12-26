# Architecture

How Nilaya fits together in 3.0. Running a server: [UPGRADING.md](UPGRADING.md); moving one from v2:
[v3/CUTOVER.md](v3/CUTOVER.md); apps, manifests and the SDK: [APPS.md](APPS.md); the tables: [v3/DATA_MODEL.md](v3/DATA_MODEL.md).

```mermaid
flowchart LR
    B["Browser<br/>React shell + apps"] -->|HTTPS, HTTP/2| N["nginx<br/>static files, signed photo URLs"]
    N -->|"/api/v3, /admin, /feeds, pages"| D["Daphne + Django<br/>platform + apps"]
    N -->|secure_link| L[("Photo library<br/>on disk")]
    D --> P[("PostgreSQL<br/>+ materialized views")]
    D --> R[("Redis<br/>cache, Celery broker")]
    R --> C["Celery worker + beat<br/>ingest, sync, reminders,<br/>matview refresh"]
    C --> P
    C --> L
    S["Syncthing<br/>(phones, cameras)"] -->|Ingest folder| L
    C -->|online| X["ICS / Google,<br/>ntfy, Gotify, email, Discord, webhooks"]
    D --> G["placewise<br/>(place names and search,<br/>offline, local service)"]
    C --> G
```

- **A platform and apps.** The platform (`server/nilaya/`) owns accounts, sign-in, API keys, notifications, feeds,
  maintenance, the loader and the SDK. Calendar, Tasks, Habits, Contacts, Photos and Places are apps
  (`server/apps/<id>/`), each with a manifest (`app.toml`) and a `register(ctx)`. Any app can be switched off in
  `nilaya.toml`, and more can be installed into the data folder (`manage.py app install`). See [APPS.md](APPS.md).
- **One React app at `/`** (`frontend/`): a shell (`src/shell/`: menu, palette, Home, notifications, settings) and
  the apps' web code (`src/apps/<id>/`, each with a `defineApp`), built only on the API. nginx serves its hashed
  bundles and checks signed `secure_link` URLs for photos and private files, so image bytes never pass through Python.
  An installed app ships a prebuilt module that the shell loads at run time; an import map (allowed by its hash in
  the CSP) hands it the shell's own React, router, query client and `@nilaya/sdk`.
- **Django** under Daphne serves the API, sign-in, ICS feeds and admin.
- **placewise**, a local service started with the platform (`deploy/nilaya.sh`, `127.0.0.1:8770`), names photos'
  places and answers place search offline from data packs on the server. The packs are chosen per server, so a small
  machine installs only the level of detail it can afford. Other programs on the server can use it too.
- **Celery** runs everything slow or scheduled: photo ingest and object detection, calendar auto-sync every 30
  minutes, reminders, clean-ups and materialized-view refreshes. Each app's beat entries are in its manifest.

## Layout

| Folder | What |
|---|---|
| `server/nilaya/` | The platform: settings (read from `nilaya.toml`), the loader and registry, `users` (`User`, preferences, sign-in), `apikeys`, `notifications`, `feeds`, `analytics`, `maintenance`, `geo` (placewise client), `netguard` (outbound requests to URLs people supply), `sdk` (what apps build on), `port` (the v2 copy) |
| `server/apps/calendar/` | Calendars, members, invites, categories, events, attendees, sync |
| `server/apps/tasks/` | Projects, buckets, labels, tasks, comments, relations, saved views |
| `server/apps/habits/`, `server/apps/contacts/` | Habits and check-ins; people, tags, interactions, imports |
| `server/apps/photos/` | Libraries, photos, shared albums, faces and people, screenshots, materialized views |
| `server/apps/places/` | Place groups and places |
| `frontend/src/` | `shell/`, `apps/<id>/`, `sdk/` (`@nilaya/sdk`), `components/`, `lib/` |
| `examples/bookmarks/` | The example app (MIT): what an installed app looks like |
| `deploy/` | `nilaya.sh` (tmux: Daphne, worker with beat, placewise, AI worker), `placewise.sh` (starts placewise afresh after a quiet spell), `nginx.conf`, `nilaya.example.toml` |

## Stack

| Layer | Tools |
|---|---|
| Backend | Python, Django 5.2, Django Ninja, Daphne (ASGI), Celery + django-celery-beat |
| Data | PostgreSQL 14+ (psycopg 3 pool, materialized views), Redis (cache, Celery broker) |
| Photos | Pillow, pi-heif, OpenCV, PyExifTool, placewise, D-FINE object detection on ONNX Runtime (optional) |
| Calendar | icalendar, python-dateutil (RRULE), zoneinfo |
| Frontend | React 19, React Router 7, TanStack Query 5, TypeScript, Vite 7, Tailwind 4, Base UI, Leaflet; no chart library |
| Serving | nginx (HTTP/2, `gzip_static`, `secure_link`) |

## API

Every app has a typed JSON API at `/api/v3/`, with interactive docs at `/api/v3/docs` and the schema at
`/api/v3/openapi.json`.

- **Per-app API keys** from Settings: read or write per app, optional expiry, shown once and stored hashed. Send
  `Authorization: Bearer nly_...`.
- **Guides for developers and AI agents** at `/api/v3/<app>/guide.md`, generated from the live schema.
- ISO 8601 datetimes with offsets, UUID ids for anything shareable, text values for choices, `_at` for times and
  `_on` for dates, errors as `{"detail": ...}`, 600 requests per minute per key.

```bash
curl -H "Authorization: Bearer $KEY" https://app.example.com/api/v3/tasks/?view=today
```

## Performance

Measured on a load-test library of 300,000 synthetic photos:

| What | Before | After | How |
|---|---:|---:|---|
| Photos timeline page | 162 ms | **23 ms** | `(date_taken, id)` index |
| Photos near a place | 86 ms | **14 ms** | latitude/longitude index |
| Photo stats | ~1.2 s | **~60 ms** | Redis per-user cache, cleared by a generation counter on any photo change |
| Page show after navigation | ~380 ms | **~100 ms** | route-level code splitting and data prefetch |
| Selecting a photo | 141 ms | **15 ms** | only the changed tiles re-render |
| Tasks list, 5,000 tasks | 409 KB, 949 ms to first rows | **85 KB, 353 ms** | keyset paging and windowed rows |
| Cold Photos load | 744 KB | **227 KB** | precompressed (`gzip_static`) bundles |

Also: a per-day photo rollup and a heat-map location cache as materialized views, refreshed `CONCURRENTLY` and coalesced through Celery; keyset paging wherever lists are long; a database connection pool; ETag/304 on API responses; content-hashed static files cached as `immutable`.

## Quirks that stay

- **Task and event priority run 0 to 20** (None, Low, Medium, High, Urgent in steps of 5): an ordered scale, so a
  number.
- **Calendar categories keep a `key`** (`meeting`, `focus`, …) for the ones Nilaya knows, so Insights finds your
  meetings even after you rename the category.
- **`date_taken` is the camera's wall clock**, stored as if in the server's time zone, because EXIF rarely says
  where you were; the daily photo view puts photos in days the same way.
- **Photo ids stay random (uuid4)**: the photo games pick at random by id. New shared rows elsewhere use uuid7.
