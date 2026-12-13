# Picking your apps

Nilaya is several apps on one server: Home, Calendar, Tasks, Habits, Contacts, Photos, Places and Notifications.
Each can be switched off except Home and Notifications, which are part of the core and always on. An app that is off
is gone from the outside: its pages, API, feeds, files, admin pages, API-key scopes, menu entries, reminders and
background jobs aren't there, and it costs nothing to run. Its data stays in
the database, untouched, so switching it back on brings everything back.

Apps also work together: tasks on the calendar, photos near your places, birthdays from Contacts. Each of these
**integrations** runs only while every app it needs is on, and each can be switched off by itself too.

## The commands

```sh
manage.py apps                                 # what's on and off, apps and integrations
manage.py apps disable photos                  # switch an app off (not home or notifications: they're core)
manage.py apps disable calendar.photos         # or one integration
manage.py apps enable photos calendar.photos   # back on
manage.py apps nginx                           # nginx rules for the apps that are off
```

The switches live in `apps.json` next to `site.json` (in `Comptech/` on the server, `localdev/data/secrets/` for
local testing). It isn't in git. It lists only what's off:

```json
{"off": ["photos", "calendar.contacts"]}
```

No file means everything is on. Names the registry doesn't know (say, from a newer branch), core apps and shared
services are ignored, and `manage.py apps` says so. **A change takes effect when Nilaya restarts**: Daphne, the Celery worker and Celery beat
(`Comptech.sh`). The switches are read once at start-up, so a request never checks them again: with everything on,
Nilaya runs exactly as before.

## What "off" means

| Entry point | When the app is off |
|---|---|
| Pages (`/photos`, `/shared/…`) | 404 from the server; the React app has no route or chunk for it |
| V2 API (`/api/v2/photos/…`), its guide (`/photos/guide.md`), OpenAPI schema and docs | Not mounted: 404 |
| API keys | Its scopes can't be given to a key, aren't listed, and an existing key's scope grants nothing (the API isn't there). Editing a key keeps its scope for when the app is back |
| ICS feeds (`/feeds/…`) | Feeds of an off app 404 and aren't listed; with neither Calendar nor Tasks on, `/feeds/` isn't mounted |
| Django admin | The app's models are left out of the admin (404) |
| Other server URLs (`/photo_view/…`) and local file serving (`/private/…`, `/photo_cdn/…` with `SERVE_FILES_WITH_DJANGO`) | Not mounted: 404 |
| Uploads the dev server serves (`/media/…` with `DEBUG`) | The app's (`/media/photos/`) 404: the same paths as the nginx rules below |
| Files nginx serves directly (`/photo_cdn/`, `/private/…/photo_cache/`, `/media/photos/`) | Add the rules `manage.py apps nginx` prints to the `server` block, then `sudo nginx -t && sudo systemctl reload nginx` |
| Celery beat | The app's entries aren't scheduled; their rows in the beat database are removed at beat start (and written again when the app is back) |
| Celery worker | The app's task modules aren't imported, so its tasks aren't registered: a message naming one is rejected |
| Notifications, reminders | Reminders from an off app (or about one) aren't sent |
| Search (the command palette), Home, menus, shortcuts, settings | Its entries, cards, links and settings aren't shown and their data isn't requested |
| Websockets | None: the server speaks HTTP only (`Comptech/asgi.py`) |
| placewise (window 4 of `Comptech.sh`) and place search | On while Places or Photos is on (see Shared services). With both off, place search (`/api/v2/places/geocode`, `here`, `outline`, `sources`) isn't mounted and Nilaya never contacts placewise, so you can leave that window out |

Signed photo URLs, share links and the photo hashes aren't changed by any of this.

### The data stays

Every app stays in `INSTALLED_APPS`, so its tables, migrations and admin registrations stay too. Several tables
reference each other across apps (an event's place and attendees, a task's project), so dropping an app's models
would break the others, and migrations would fork per server. Keeping them costs a few empty tables and nothing at
run time (models aren't queried unless the app's code runs). Switching an app back on is instant and loses nothing.

`scheduler.Todo` is the Tasks app's table even though it lives in the Calendar's Django app: it belongs to Tasks,
and works with Calendar off.

## The integrations

| Integration | Needs | Off (or a needed app off) |
|---|---|---|
| `calendar.tasks` | Calendar, Tasks | No tasks on the calendar, agenda or Home's agenda; no "Make a task" from an event (404); deadlines aren't copied to Tasks; Insights has no tasks |
| `calendar.photos` | Calendar, Photos | No photo counts on calendar days, no "Photos from this event"; Insights has no photos |
| `calendar.contacts` | Calendar, Contacts | No birthdays on the calendar; attendees are typed (a contact as attendee is refused) |
| `calendar.places` | Calendar, Places | No saved place on events (set ones are kept, not shown) |
| `places.photos` | Places, Photos | No photos near places, visits, suggested places, photo heat map |
| `photos.contacts` | Photos, Contacts | People in Photos go by their own names (links to contacts are kept, not shown); no linking to a contact (404), no photos on a contact's page |
| `calendar.reminders` | Calendar, Notifications | No event or deadline reminders or morning agenda |
| `tasks.reminders` | Tasks, Notifications | No task reminders |
| `habits.reminders` | Habits, Notifications | No habit reminders or evening nudge |
| `contacts.reminders` | Contacts, Notifications | No birthday or keep-in-touch reminders |
| `home.calendar`, `home.tasks`, `home.habits`, `home.notifications` | Home and that app | Home leaves out that card |

Nothing errors when one is off: the feature just isn't there. On the server, code asks `registry.on("calendar.photos")`
(`Comptech/registry.py`); in the React app, `enabled('calendar.photos')` (`frontend/src/lib/apps.ts`). That one
check covers both the integration and the apps it needs.

Home, Notifications, Settings, your profile, API keys, devices and the admin are always there.

## Shared services

A **shared service** is something several apps use, on while at least one of them is on. It has no switch of its
own; the registry's `"shared"` lists the apps it is `used_by`.

| Service | Used by | With all of them off |
|---|---|---|
| `placewise` | Places, Photos | No place search, place facts, outlines or data sources (`geo/api.py`, under `/api/v2/places/`); `geo.service` refuses every call, so placewise is never contacted; Settings › Maintenance doesn't show it |

With Places off and Photos on, place search still works (the photo map's search, naming photos' places, place words
in photo search), and only through a signed-in session: API keys reach `/places/` with a `places` scope, which
doesn't exist while Places is off. Code asks `registry.on("placewise")` / `enabled('placewise')`.

## How it works

- `Comptech/app_registry.json` describes the core and each app: its Django app labels (for the admin), API routers,
  other URLs, Celery task modules and beat entries, API-key scopes, feed kinds, page routes and nginx paths.
  `"core": true` marks an app that can't be switched off. Each integration lists the apps it `requires` and anything
  it adds (a router, a task module, beat entries); each shared service the apps it is `used_by` and what it adds.
- `Comptech/registry.py` reads it and `apps.json` at start-up and works out everything else once: the URL list
  (`Comptech/urls.py`), the API (`Comptech/api_v2.py`), the beat schedule (`settings.py`, `Comptech/beat.py`), the
  worker's task modules (`Comptech/celery.py`), the scopes (`apikeys/`), feed kinds (`feeds/`), the page routes and
  the upload paths the dev server refuses (the nginx paths of apps that are off).
- `Comptech/spa.py` puts what's off into the page, `<meta name="nilaya-off" content="photos calendar.photos">`
  (no tag when everything is on). The React app reads it once (`lib/apps.ts`) and leaves out routes, menu
  entries and features; Vite never downloads the chunks of an app that has no route.

## Adding an app or a branch

1. Add it to `Comptech/app_registry.json` under `apps`, with whatever it has: `"django"` (labels, or
   `"label.Model"` for one model), `"api"` (prefix to dotted router), `"urls"`, `"local_files"`, `"nginx"` (regexes
   of paths nginx serves for it), `"tasks"` (task modules), `"beat"` (entry names; each entry in
   `CELERY_BEAT_SCHEDULE` must belong to someone, or start-up fails), `"scopes"`, `"feeds"`, `"routes"` (the first
   segment of its page paths).
   If it uses a shared service, add it to that service's `used_by`.
2. Add its id to `APP_IDS` in `frontend/src/lib/apps.ts`, its entry to `ALL_APPS` in `components/nav.ts`, and tag its
   routes in `main.tsx` with `app: '<id>'`.
3. Anything that uses another app's data is an integration: add it under `integrations` with `requires`, add its id
   to `INTEGRATION_IDS`, and wrap the feature in `registry.on(...)` / `enabled(...)`. Put endpoints that need the
   other app in their own router listed under the integration's `"api"`, so the app alone never imports the other.
4. `Comptech/tests_apps.py` then tests it like the others: off, alone, and its integrations off.
