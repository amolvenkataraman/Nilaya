# Architecture

How Nilaya (code name Comptech) fits together. Deployment and upgrades: [UPGRADING.md](UPGRADING.md).

```mermaid
flowchart LR
    B["Browser<br/>React SPA"] -->|HTTPS, HTTP/2| N["nginx<br/>static files, signed photo URLs"]
    N -->|"/api, /admin, /feeds, pages"| D["Daphne + Django<br/>Django Ninja V2 API"]
    N -->|secure_link| L[("Photo library<br/>on disk")]
    D --> P[("PostgreSQL<br/>+ materialized views")]
    D --> R[("Redis<br/>cache, Celery broker")]
    R --> C["Celery worker + beat<br/>ingest, sync, reminders,<br/>matview refresh"]
    C --> P
    C --> L
    S["Syncthing<br/>(phones, cameras)"] -->|Ingest folder| L
    C -->|ONLINE_MODE| X["ICS / Google,<br/>ntfy, Gotify, email, Discord, webhooks"]
    D --> G["placewise<br/>(place names and search,<br/>offline, local service)"]
    C --> G
```

- **One React app at `/`** (`frontend/`), built only on the V2 API. nginx serves its hashed bundles and checks signed `secure_link` URLs for photos and private files, so image bytes never pass through Python.
- **Django** under Daphne serves the API, sign-in, ICS feeds and admin.
- **placewise**, a local service started with the platform (`Comptech.sh`, `127.0.0.1:8770`), names photos' places and answers place search offline from data packs on the server. The packs are chosen per server, so a small machine installs only the level of detail it can afford. Other programs on the server can use it too.
- **Celery** runs everything slow or scheduled: photo ingest and object detection, calendar auto-sync every 30 minutes, reminders, clean-ups and materialized-view refreshes. Beat registers its own schedules.

## Django apps

| App | What |
|---|---|
| `scheduler/` | Calendar: calendars, subscribers, events, invites; also `Todo`, the Tasks app's table |
| `tasks/` | Tasks API: projects, buckets, labels, saved views, comments, relations |
| `habits/`, `contacts/` | Habits and check-ins; people, groups, interactions, imports |
| `photos/` | Libraries (`Album`), photos, shared albums (`ShareAlbum`), materialized views |
| `map/` | Places: location groups and locations |
| `notifications/` | Inbox, channels, automatic reminders |
| `feeds/`, `apikeys/`, `analytics/` | Private ICS feeds, per-app API keys, daily usage counts |
| `maintenance/` | Staff maintenance jobs (Settings › Maintenance) |
| `geo/` | placewise client |
| `users/`, `mainsite/` | `ComptechUser`, preferences, sign-in; site-wide pieces |

## Stack

| Layer | Tools |
|---|---|
| Backend | Python, Django 5.2, Django Ninja (V2 API), Channels + Daphne, Celery + django-celery-beat |
| Data | PostgreSQL 14+ (psycopg 3 pool, materialized views), Redis (cache, broker, channels) |
| Photos | Pillow, pi-heif, OpenCV, PyExifTool, placewise, D-FINE object detection on ONNX Runtime (optional) |
| Calendar | icalendar, python-dateutil (RRULE) |
| Frontend | React 19, React Router 7, TanStack Query 5, TypeScript, Vite 7, Tailwind 4, Base UI, Leaflet; no chart library |
| Serving | nginx (HTTP/2, `gzip_static`, `secure_link`) |

## API

Every app has a typed JSON API at `/api/v2/`, with interactive docs at `/api/v2/docs` and the schema at `/api/v2/openapi.json`.

- **Per-app API keys** from Settings: read or write per app, optional expiry, shown once and stored hashed. Send `Authorization: Bearer nly_...`.
- **Guides for developers and AI agents** at `/api/v2/<app>/guide.md`, generated from the live schema.
- ISO 8601 datetimes with offsets, UUID ids, errors as `{"detail": ...}`, 600 requests per minute per key.

```bash
curl -H "Authorization: Bearer $KEY" https://app.example.com/api/v2/tasks/?view=today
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

## Naming quirks

Six years of history leave fingerprints:

- **The calendar app is `scheduler`**, because `calendar` clashed with Python's own module in 2020.
- **Tasks live in `scheduler.Todo`**, so old data, the calendar and Home keep seeing the same todos.
- **Places is the `map` app**, with models `LocationGroup` and `Location`.
- **Photos' `Album` is a library** (a camera folder on disk); a shared album is a `ShareAlbum`.
- **The Photos static folder is `photos/static/photo/`**, singular.
- **Everything is `Comptech`:** the package, `ComptechUser`, the database and `Comptech.sh`.
- **Task priority runs 0 to 20** (None, Low, Medium, High, Urgent in steps of 5).
- **Calendar categories were once numbers** (0–9 and 100); each named category keeps its old number in `legacy_id`.
- **`date_taken` is the camera's wall clock**, stored as if in the server's time zone, because EXIF rarely says where you were.
