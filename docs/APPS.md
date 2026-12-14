# Picking your apps

Nilaya is a platform and several apps on one server. The platform is always there: sign-in, your profile, API
keys, devices, the admin, **Home** and **Notifications**. The apps are Calendar, Tasks, Habits, Contacts, Photos
and Places, and each can be switched off. An app that is off is gone from the outside: its pages, API, feeds,
files, admin pages, API-key scopes, menu entries, reminders and background jobs aren't there, and it costs nothing
to run. Its data stays in the database, untouched, so switching it back on brings everything back.

Apps also work together: tasks on the calendar, photos near your places, birthdays from Contacts. Each of these
**integrations** runs only while every app it needs is on, and each can be switched off by itself too.

## The commands

```sh
manage.py app                                  # what's on and off: apps, integrations, shared services
manage.py app disable photos                   # switch an app off (not home or notifications: they're the platform's)
manage.py app disable calendar.photos          # or one integration
manage.py app enable photos calendar.photos    # back on
manage.py app nginx                            # nginx rules for the apps that are off
manage.py app check                            # check every app manifest; exits 1 on a problem
```

The switches live in `nilaya.toml` (deploy/nilaya.example.toml), in its `[apps]` section. It lists only what's off:

```toml
[apps]
off = ["photos", "calendar.contacts"]
```

No `[apps]`, or an empty list, means everything is on. `enable` and `disable` change only that `off = [...]` line
(adding it, or the section, when it isn't there); every other line of the file, comments included, stays as it was.
You can edit the line by hand just as well. Names no app has (say, from a newer branch), the platform's parts and
shared services are ignored with a warning, and `manage.py app` says so. **A change takes effect when Nilaya
restarts**: Daphne, the Celery worker and Celery beat (deploy/nilaya.sh). The switches are read once at start-up, so
a request never checks them again: with everything on, Nilaya runs exactly as before.

Before 3.0 the switches were `apps.json` in the secrets folder. While that file exists and nilaya.toml has no
`[apps]`, Nilaya refuses to start: move its list into `[apps] off`, then delete `apps.json`.

## What "off" means

| Entry point | When the app is off |
|---|---|
| Pages (`/photos`, `/shared/…`) | 404 from the server; the React app has no route or chunk for it |
| API (`/api/v3/photos/…`), its guide (`/api/v3/photos/guide.md`), OpenAPI schema and docs | Not mounted: 404 |
| API keys | Its scopes can't be given to a key, aren't listed, and an existing key's scope grants nothing (the API isn't there). Editing a key keeps its scope for when the app is back |
| ICS feeds (`/feeds/…`) | Feeds of an off app 404 and aren't listed; with neither Calendar nor Tasks on, `/feeds/` isn't mounted |
| Django admin | The app's models are left out of the admin (404) |
| Other server URLs (`/photo_view/…`) and local file serving (`/private/…`, `/photo_cdn/…` with `[photos] serve_files`) | Not mounted: 404 |
| Uploads the dev server serves (`/media/…` with `[site] debug`) | The app's (`/media/photos/`) 404: the same paths as the nginx rules below |
| Files nginx serves directly (`/photo_cdn/`, `/private/…/photo_cache/`, `/media/photos/`) | Add the rules `manage.py app nginx` prints to the `server` block, then `sudo nginx -t && sudo systemctl reload nginx` |
| Celery beat | The app's entries aren't scheduled; their rows in the beat database are removed at beat start (and written again when the app is back) |
| Celery worker | The app's task modules aren't imported, so its tasks aren't registered: a message naming one is rejected |
| Notifications, reminders | Reminders from an off app (or about one) aren't sent |
| Search (the command palette), Home, menus, shortcuts, settings | Its entries, cards, links and settings aren't shown and their data isn't requested |
| placewise and place search | On while Places or Photos is on (see Shared services). With both off, place search (`/api/v3/places/geocode`, `here`, `outline`, `sources`) isn't mounted and Nilaya never contacts placewise, so it needn't run |

Signed photo URLs, share links and the photo hashes aren't changed by any of this.

### The data stays

Every app stays in `INSTALLED_APPS` whether it's on or off, so its tables, migrations and admin registrations stay
too, and migrations are the same on every server. Keeping them costs a few empty tables and nothing at run time
(models aren't queried unless the app's code runs). Switching an app back on is instant and loses nothing.

## The integrations

| Integration | Needs | Off (or a needed app off) |
|---|---|---|
| `calendar.tasks` | Calendar, Tasks | No tasks on the calendar, agenda or Home's agenda; no "Make a task" from an event (404); deadlines aren't copied to Tasks; Insights has no tasks |
| `calendar.photos` | Calendar, Photos | No photo counts on calendar days, no "Photos from this event"; Insights has no photos |
| `calendar.contacts` | Calendar, Contacts | No birthdays on the calendar; attendees are typed (a contact as attendee is refused) |
| `calendar.places` | Calendar, Places | No saved place on events (set ones are kept, not shown) |
| `places.photos` | Places, Photos | No photos near places, visits, suggested places, photo heat map |
| `photos.contacts` | Photos, Contacts | People in Photos go by their own names (links to contacts are kept, not shown); no linking to a contact (404), no photos on a contact's page |
| `calendar.reminders` | Calendar | No event or deadline reminders or morning agenda |
| `tasks.reminders` | Tasks | No task reminders |
| `habits.reminders` | Habits | No habit reminders or evening nudge |
| `contacts.reminders` | Contacts | No birthday or keep-in-touch reminders |
| `home.calendar`, `home.tasks`, `home.habits`, `home.notifications` | That app | Home leaves out that card |

(Reminders also need Notifications, and Home's cards Home: both are the platform's, always there.)

Nothing errors when one is off: the feature just isn't there. On the server, code asks `registry.on("calendar.photos")`
(`nilaya/registry.py`); in the React app, `enabled('calendar.photos')` (`frontend/src/lib/apps.ts`). That one
check covers both the integration and the apps it needs.

## Shared services

A **shared service** is something several apps use, on while at least one of them is on. It has no switch of its
own; `nilaya/platform.toml` lists the apps it is `used_by`.

| Service | Used by | With all of them off |
|---|---|---|
| `placewise` | Places, Photos | No place search, place facts, outlines or data sources (`nilaya/geo/api.py`, under `/api/v3/places/`); `geo.service` refuses every call, so placewise is never contacted; Settings › Maintenance doesn't show it |

With Places off and Photos on, place search still works (the photo map's search, naming photos' places, place words
in photo search), and only through a signed-in session: API keys reach `/places/` with a `places` scope, which
doesn't exist while Places is off. Code asks `registry.on("placewise")` / `enabled('placewise')`.

## App manifests

Every app comes in through the same door: its manifest, `server/apps/<id>/app.toml`. `nilaya/loader.py` finds and
checks them at start-up; nothing else lists the apps. Calendar's, shortened:

```toml
id = "calendar"                   # the same as its folder
name = "Calendar"
version = "3.0.0"
nilaya = ">=3.0, <4"              # the platform versions it works with (comparisons, all of which must hold)
requires = []                     # apps that must be there, and on, for it to load and run
enhances = ["tasks", "photos", "contacts", "places"]  # the other apps its integrations need
federates = ["calendar", "event"] # declared, not used yet

[server]
package = "apps.calendar"         # its Django app: INSTALLED_APPS gets it
register = "apps.calendar.app:register"  # what it plugs in once Django is ready (below)
api = { "/calendar/public/" = "apps.calendar.api_public.router", "/calendar/" = "apps.calendar.api_v2.router" }
tasks = ["apps.calendar.tasks"]   # Celery task modules
beat = ["calendar-autosync"]      # its entries in settings.CELERY_BEAT_SCHEDULE
scopes = { calendar = "Calendar" }
feeds = ["calendar"]

[web]
routes = ["calendar"]             # the first segment of its page paths
nav = { label = "Calendar", icon = "calendar", group = "Planning", key = "c", hue = "#0891b2", order = 20 }

[integrations."calendar.photos"]  # named <this app's id>.<name>
name = "Photo counts on calendar days, photos from an event, photos taken in Insights"
requires = ["calendar", "photos"] # this app first; the platform's parts needn't be listed
```

`[server]` may also have `django` (its Django app labels, or `label.Model` for one model, when they aren't just the
package's last part), `urls` and `local_files` (Django path to dotted view, outside the API) and `nginx` (regexes of
the paths nginx serves for it without Django). An integration may have `api`, `urls`, `tasks` and `beat`, mounted
or run only while it's on.

`nilaya/platform.toml` describes the platform with the same keys: its `version`, the core (`[core]`), the parts
that are always on (`[parts.home]`, `[parts.notifications]`), the shared services (`[shared.placewise]`, with
`used_by`) and Home's integrations. App ids can't be the platform's names.

The loader checks each manifest: known keys of the right types, the required ones there (`id`, `name`, `version`,
`nilaya`, `server.package`), the id the folder's name, the platform's version in its `nilaya` range, integrations
named after the app, `enhances` matching what its integrations require. It loads the apps in folder-name order,
each after the apps it `requires`, and refuses an app that claims an API prefix, API-key scope, beat entry, page
route or Django app label another already has (a shared service may mount its router under the prefix of an app
that uses it, as placewise does under `/places/`).

**A broken manifest doesn't stop Nilaya**: that app is skipped (not installed, not mounted, off), the reason is
logged at start-up, and `manage.py app` and `manage.py app check` show it. So is an app that requires a skipped or
missing app, and an app whose `register` fails (below). A broken `platform.toml` does stop Nilaya from starting.

From the manifests, `nilaya/registry.py` works out everything else once, at start-up: `INSTALLED_APPS`
(`settings.py`), the URL list (`nilaya/urls.py`), the API (`nilaya/api.py`), the beat schedule (`settings.py`,
`nilaya/beat.py`), the worker's task modules (`nilaya/celery.py`), the scopes (`apikeys/`), feed kinds (`feeds/`),
the page routes and the upload paths the dev server refuses (the nginx paths of apps that are off).
`nilaya/spa.py` puts what's off into the page, `<meta name="nilaya-off" content="photos calendar.photos">` (no tag
when everything is on). The React app reads it once (`lib/apps.ts`) and leaves out routes, menu entries and
features; Vite never downloads the chunks of an app that has no route.

`make api-types` also writes `frontend/src/lib/app-manifest.json` (`manage.py app manifest`): each app's name,
routes and menu entry, the integrations and shared services, as the React app's tests check them.

## register(ctx): what an app plugs in

The manifest holds what the server needs before Django is ready (the routers, task modules, beat entries, scopes,
routes, menu entries, integrations). What runs, an app wires in its `register(ctx)`, which the manifest names
(`register = "apps.calendar.app:register"`, in `apps/<id>/app.py`). Once Django is ready, the platform
(`nilaya/apps.py`, `nilaya/sdk/context.py`) calls the register of every app that's on, in load order. An app that's
off offers nothing (no feed, service, job, guide or receiver), except its `always=True` receivers: those keep its
own rows right while its tables are still there. Calendar's:

```python
def register(ctx):
    ctx.feed("calendar", feed.build)                # its private ICS feed: build(feed, request) -> the ICS text
    ctx.service("calendar", CalendarService())      # what other apps may call
    ctx.on(signals.place_deleted, receivers.place_deleted, always=True)  # a receiver; always: even while it's off
    ctx.on(signals.contacts_merged, receivers.contacts_merged, always=True)
    ctx.guide(INTRO)                                # the intro of /api/v3/calendar/guide.md
    ctx.when("calendar.tasks", "apps.calendar.with_tasks")  # that module's register(ctx), while the integration is on
```

and `ctx.jobs([...])` for maintenance jobs (Settings › Maintenance: Photos' are `apps/photos/maintenance.py`). The
platform keeps the rest once: `nilaya/feeds` the feed tokens, routing and headers, `nilaya/maintenance` the job
runs, `nilaya/api_guides.py` the guides around each intro. A feed kind must be in the manifest's `feeds`; a service
is named after the app or one of its integrations.

**A register that fails** (raises, or registers a feed, job or service another app has) is logged, and its app is
skipped as if its manifest were broken: off, with the apps and integrations that need it, the reason shown by
`manage.py app` (and `manage.py app check`, which runs every register with everything on).

### Apps and each other

An app imports only its own package and the platform (`nilaya.*`, above all `nilaya.sdk`), never another app.
It reaches another app in one of three ways:

- **Its rows**: by UUID (`place_ref`, `contact_ref`), cleared or moved when they go by listening to the owner's
  signal (`nilaya.sdk.signals`: `place_deleted`, `contact_deleted`, `contacts_merged`) with
  `ctx.on(..., always=True)`, so a reference follows its row even while the app holding it is switched off.
- **A service**: `services.get("photos")` (`nilaya/sdk/services.py`) returns what Photos registered with
  `ctx.service`, or **None while Photos is off** (or skipped, or not installed). Every caller handles None, which is
  what lets any app be switched off. Today: `calendar` (an event as a person sees it, for a task made from it),
  `contacts` (contacts' names by id, "met on this day"), `photos` (the photos a person can see, how many were taken
  in a period) and `places` (places' names and points, whether a person can see one).
- **An integration module**: code that needs the other app's models lives in a module of its own that only loads
  while the integration is on, so it **may import the apps its integration requires**, and nothing else may. Two
  kinds: a router or view listed under the integration's `api` or `urls` in the manifest
  (`apps/places/api_photos.py` for `places.photos`), and a module loaded with `ctx.when` whose `register(ctx)` adds
  what the integration offers: `apps/calendar/with_tasks.py` registers the `calendar.tasks` service (tasks on the
  agenda, in Insights and the morning agenda, deadlines copied into Tasks), which Calendar's code asks for with
  `services.get("calendar.tasks")`, None while the integration is off.

The platform (`nilaya/`) imports no app either: it reads what the apps registered. The exceptions are the v2 copy
(`nilaya/port/`, which writes the apps' models) and the demo data (`seed_local`). Tests and migrations aren't held
to these rules. `nilaya/tests/test_boundaries.py` checks them all (every import, inside functions and relative ones
too) and that each app, switched off, leaves the others to register and run.

## Adding an app or an integration

1. Write `server/apps/<id>/app.toml` (above) and its `app.py` with `register(ctx)`, then `manage.py app check` and
   `make api-types`.
2. Add its id to `APP_IDS` in `frontend/src/lib/apps.ts`, its entry to `ALL_APPS` in `components/nav.ts` (as its
   `[web] nav` says), and tag its routes in `main.tsx` with `app: '<id>'`.
3. Anything that uses another app's data is an integration: add it to the manifest of the app named before the dot,
   with `requires`, list the other app in `enhances`, add its id to `INTEGRATION_IDS`, and wrap the feature in
   `registry.on(...)` / `enabled(...)` (or `services.get(...)`, None while it's off). Put code that needs the other
   app's models in an integration module (a router listed under the integration's `api`, or a module loaded with
   `ctx.when`), so the app alone never imports the other.
4. `nilaya/tests/test_apps.py` then tests it like the others: off, alone, and its integrations off.

Apps installed into a server's data folder (`<data>/apps/<id>/app.toml`) come in through the same loader later
(phase D2: `loader.APP_DIRS`).
