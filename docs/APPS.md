# Picking your apps

Nilaya is a platform and several apps on one server. The platform is always there: sign-in, your profile, API
keys, devices, the admin, **Home** and **Notifications**. The apps are Calendar, Tasks, Habits, Contacts, Photos
and Places, and each can be switched off. An app that is off is gone from the outside: its pages, API, feeds,
files, admin pages, API-key scopes, menu entries, reminders and background jobs aren't there, and it costs nothing
to run. Its data stays in the database, untouched, so switching it back on brings everything back.

Apps also work together: tasks on the calendar, photos near your places, birthdays from Contacts. Each of these
**integrations** runs only while every app it needs is on, and each can be switched off by itself too.

Other apps can be **installed** too (`manage.py app install`, below): they live in the server's data folder, outside
the checkout, and are switched on and off like the built-in ones.

## The commands

```sh
manage.py app                                  # what's on and off: apps, integrations, shared services
manage.py app disable photos                   # switch an app off (not home or notifications: they're the platform's)
manage.py app disable calendar.photos          # or one integration
manage.py app enable photos calendar.photos    # back on
manage.py app nginx                            # nginx rules for the apps that are off
manage.py app check                            # check every manifest and installed apps' files; exit 1 on a problem
manage.py app install examples/bookmarks       # install an app: a folder, or a .zip of one (below)
manage.py app remove bookmarks                 # remove an installed app, keeping its tables; --purge drops them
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
| Other server URLs (`/photo_view/…`, `/photo_clip/…`) and local file serving (`/private/…`, `/photo_cdn/…` with `[photos] serve_files`) | Not mounted: 404 |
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

Every app comes in through the same door: its manifest, `server/apps/<id>/app.toml` for a built-in app,
`<data>/apps/<id>/app.toml` for an installed one. `nilaya/loader.py` finds and checks them at start-up; nothing else
lists the apps. Calendar's, shortened:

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
api = { "/calendar/public/" = "apps.calendar.api_public.router", "/calendar/" = "apps.calendar.api.router" }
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
or run only while it's on. An installed app's `[web]` also names its built code, `module` (and optionally `style`,
its stylesheet): see [The web side of an app](#the-web-side-of-an-app).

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
`nilaya/spa.py` puts what's on into the page as a JSON block, `<script id="nilaya-apps" type="application/json">`:
each app and platform part that's on with its name, page routes and menu entry (its `[web]`), then the integrations
and shared services that are on. It's data, never run, so the strict Content-Security-Policy stays as it is. The
React app reads it once (`lib/apps.ts`; the Vite dev server's page has none: everything is on) and builds its routes,
menu, palette, Home, shortcuts and reminder settings from the apps that are on (below); the code of an app that's off
is never downloaded.

`make api-types` also writes `frontend/src/lib/app-manifest.json` (`manage.py app manifest`): each app's name,
routes and menu entry, the integrations and shared services, as the React app's tests check them.

## The web side of an app

Each built-in app's pages live in `frontend/src/apps/<id>/`, with an `app.ts` that hands the shell what it adds,
`defineApp({ ... })` from the SDK (`@nilaya/sdk`, `frontend/src/sdk/app.ts`):

```ts
export default defineApp({
  id: 'tasks',
  routes: [{ path: '/tasks', page: () => import('./TasksPage'), prefetch: (qc) => qc.prefetchQuery(overviewQuery(qc)) }],
  create: [{ id: 'task', label: 'New task', short: 'Task', icon: 'plus', key: 'q', dialog: () => import('./QuickAddDialog') }],  // or to: a page
  palette: { actions: [...], search: () => import('./paletteSearch') },   // a hook: its views, projects, task search
  home: [{ id: 'tasks', label: 'tasks', when: 'home.tasks', card: () => import('./TasksCard') }],
  links: [{ label: 'New task', sub: 'Quick add', create: 'task' }],        // Home's quick links
  shortcuts: [['Tasks', [['j / k', 'Next / previous'], ...]]],            // Settings › Keyboard shortcuts
  settings: [{ id: 'set-tasks', title: 'Tasks', icon: 'tasks', section: () => import('./Settings') }],  // none yet
  reminders: { section: 'auto', settings: 'tasks/settings', rows: [{ kind: 'minutes', field: 'reminder_minutes', ... }] },
  feeds: [{ kind: 'tasks', label: 'Tasks with due dates', name: 'Tasks', icon: 'tasks' }],
  exports: () => import('./exports'),                                     // what other apps may use
})
```

Its menu entry (label, icon, colour, launcher group, g-key) is the manifest's `[web] nav`, not repeated here. The
shell (`frontend/src/shell/registry.ts`) keeps the definitions of the apps that are on, in menu order, and builds
the routes, palette, Home, Settings sections, shortcuts, the Reminders page and the feed kinds from them. Everything
is data or a loader (`() => import(...)`), so an app's pages stay in their own chunks.

An app imports only its own folder, `@nilaya/sdk` (`/ui`, `/charts`, `/map`) and npm packages, never another app
(`frontend/src/layering.test.ts` checks it). It uses another app's pieces through that app's `exports`:
`useExport('tasks', 'TaskDrawer')` returns the drawer, or **undefined while Tasks is off**, so the feature just isn't
there. What each built-in app exports is a typed contract, `AppExports` in `frontend/src/sdk/exports.ts`.

### Installed apps' web code

A built-in app is part of the bundle (`frontend/src/apps/builtin.ts`). An installed app isn't: it ships its web half
already built, as one ES module (and optionally one stylesheet) in its `web/` folder, named in its manifest:

```toml
[web]
routes = ["bookmarks"]
nav = { label = "Bookmarks", icon = "link", group = "Media", key = "k", hue = "#4f46e5", order = 75 }
module = "web/index.js"           # its defineApp({ ... }) as the default export
style = "web/index.css"           # optional; needs module
```

The loader checks both are files in `web/` (`.js`/`.mjs`, `.css`); a built-in app can't have them. Nilaya serves the
folder at `/static/apps/<id>/` (above), and `nilaya/spa.py` adds each URL to the app's entry in the page's list of
what's on. Signed in, the shell (`frontend/src/shell/installed.ts`, from `main.tsx`) imports the module of each
installed app that's on, and its stylesheet, **before it builds the router**, checks the default export (an object
whose `id` is the app's, its lists arrays, its routes signed-in pages under the manifest's `routes`) and hands it to
the registry (`addApps`). From then on it's like a built-in app: menu entry, routes, palette actions and search, Home
cards, Settings sections, create entries, shortcuts. Signed out, nothing is loaded: an installed app has no public
pages.

**A module that doesn't load doesn't break the shell.** A missing file, an error while it runs, an import the page
doesn't offer, a stylesheet that doesn't load, or a default export that isn't the app's definition: that app is left
out of this page (no menu entry, no routes, nothing in the palette, `enabled('<id>')` false) with a console error
naming it, and everything else works. Fix it and reload.

**Shared modules.** The module imports React and the SDK by bare name, as a built-in app does, and gets **the page's
own copies**: one React, one router, one query cache, one SDK, so its pages render inside the shell's tree and its
queries share the cache. The production build (`frontend/vite.config.ts`, `sharedModules`) emits one small chunk per
shared name that re-exports it, and writes `importmap.json` next to `index.html`; `nilaya/spa.py` puts that map into
the page as `<script type="importmap">`, first in `<head>`, only when someone is signed in and an installed app with a
module is on. The names, and what each offers:

| Import | Offers |
|---|---|
| `react`, `react/jsx-runtime`, `react-dom` | everything |
| `react-router` | `Link`, `Navigate`, `Outlet`, `Route`, `Routes`, `useLocation`, `useNavigate`, `useParams`, `useSearchParams` |
| `@tanstack/react-query` | `infiniteQueryOptions`, `keepPreviousData`, `queryOptions`, `useInfiniteQuery`, `useMutation`, `useQueries`, `useQuery`, `useQueryClient` |
| `@nilaya/sdk`, `/ui`, `/charts`, `/map` | everything |

Anything else (another npm package) the app bundles into its own module. The router's and React Query's lists are
the page-level API the built-in apps use: offering all of either would put code nobody runs into every page's first
download. The chunks only re-export modules the page already has, so a page without installed apps downloads what
it did before (the entry's files are the same; the sign-in page gets one 0.1 KB file more).

**Content-Security-Policy.** Scripts stay same-origin only, with no `'unsafe-inline'`. An import map is an inline
script, so when the page has one, `spa.py` adds exactly its sha256 to `script-src`
(`script-src 'self' 'sha256-…'`); every other directive stays as it is. The map is the build's file, written
compactly with `<` escaped, and hashed byte for byte as sent (`nilaya/tests/test_nilaya.py`, `ImportMapTests`).

**Styling.** The shell's stylesheet is Tailwind, generated from `frontend/src`: a utility class that only an installed
app uses isn't in it. So an installed app styles itself with:

- the SDK's components (`@nilaya/sdk/ui`: AppPage, PageHead, QueryView, ItemRow, Dialog, Field, Input, Button,
  Switch, SettingsSection, DashCard, …) and its class helpers (`pageClass`, `cardClass`, `chipClass`,
  `buttonClass`, `sideItemClass`, `SIDE_*`), whose classes the shell's own pages use, so they're always there;
- for anything else, its own stylesheet (`[web] style`), using only the theme's variables (`--app-fg`, `--app-muted`,
  `--app-surface`, `--app-border`, `--app-accent`, `--app-radius-sm`, …: `frontend/src/styles/theme.css`) so light
  and dark follow Nilaya's, with every class prefixed by the app's id (`.bookmarks-title`) and nothing that styles the
  shell's elements.

A Tailwind class in an installed app's code may happen to work (a built-in page uses it) but isn't guaranteed to.

**Dev server.** The Vite dev server's page has no list of what's on and no import map, so **installed apps aren't
loaded there** (everything built-in is on). Try an installed app against a production build (`npm run build`, or
frontend/build.sh) served by Django: the Django dev server serves the app's `web/` folder straight from
`<data>/apps/<id>/web/`, no collectstatic needed. A build from before 3.0's import map has no `importmap.json`:
the page then has no map, and an installed app's module fails to load (and is left out, as above).

**Building one.** [examples/bookmarks/web/](../examples/bookmarks/web/README.md) is the worked example (MIT): its
own small package, TypeScript, Vite in library mode, the shared names external, types from Nilaya's
`frontend/src/sdk`. It's also the first chapter of the app guide: how to build, install and remove it.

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
2. Add its id to `APP_IDS` in `frontend/src/lib/apps.ts`, its pages and `app.ts` under `frontend/src/apps/<id>/`
   (above), and a line in `frontend/src/apps/builtin.ts`. Its routes, menu entry and the rest follow from those.
3. Anything that uses another app's data is an integration: add it to the manifest of the app named before the dot,
   with `requires`, list the other app in `enhances`, add its id to `INTEGRATION_IDS`, and wrap the feature in
   `registry.on(...)` / `enabled(...)` (or `services.get(...)`, None while it's off; in the web app,
   `useExport(...)`, undefined while it's off, with the piece added to `AppExports`). Put code that needs the other
   app's models in an integration module (a router listed under the integration's `api`, or a module loaded with
   `ctx.when`), so the app alone never imports the other.
4. `nilaya/tests/test_apps.py` then tests it like the others: off, alone, and its integrations off.

## Installing an app

Apps that aren't part of Nilaya are installed into the server's **data folder**, `[paths] data` in nilaya.toml
(default: `data`, next to nilaya.toml; the local test instance's is `localdev/data/`). Nothing of them goes into the
checkout, so updating Nilaya never touches them. **Examples/bookmarks** is one (MIT-licensed): a table of links with
notes and tags, and its API, `/api/v3/bookmarks/`.

```sh
manage.py app install examples/bookmarks       # or bookmarks-1.0.zip: a zip of the app's one folder
manage.py app                                  # bookmarks is listed as installed, with its folder
manage.py app remove bookmarks                 # its folder goes; its tables (and data) stay
manage.py app remove bookmarks --purge         # its tables go first (its migrations undone): its data is gone
```

Only an admin can do this: these are commands on the server, and nothing over the web installs anything in 3.0.
**A change takes effect when Nilaya restarts** (Daphne, the Celery worker and beat), as with `enable` and `disable`.

`install`:

1. reads the app's `app.toml` and checks it as start-up will: the manifest itself, the platform's version in its
   `nilaya` range, an id that isn't the platform's or a built-in app's and isn't installed already, nothing another
   app already claims (API prefix, scope, page route), the apps it `requires` present. Anything wrong, and nothing
   is installed;
2. from a zip, first refuses anything unsafe: absolute paths, `..`, symbolic links, files outside the one top folder,
   or more than 200 MiB unpacked. A folder may not contain links either. `__pycache__` folders aren't copied;
3. copies it to `<data>/apps/<id>/` and records the sha256 of each of its files in `<data>/apps.lock` (JSON:
   `{"bookmarks": {"version": "1.0.0", "files": {"api.py": "…", …}}}`);
4. runs its migrations (`migrate <id>`), so its tables are there when Nilaya restarts with it.

`remove` refuses a built-in app (switch it off instead). Without `--purge` it deletes the folder and the apps.lock
entry and keeps the app's tables, so installing it again later brings its data back. With `--purge` it undoes the
app's migrations first (its tables gone, with its content types and permissions), then deletes the rest. It also
deletes the app's web files that collectstatic copied. A name in `[apps] off` for an app that's gone is ignored.

### At start-up

The loader reads `<data>/apps/*/app.toml` after the built-in manifests and treats each installed app like a built-in
one: `INSTALLED_APPS`, routers, URLs, Celery task modules, scopes, menu entry, switches. Before reading its manifest,
it compares the app's files with apps.lock: **an installed app whose files don't match is skipped**, with the reason
(`manage.py app` and `app check` show it): a recorded file changed or missing, or a new `.py`, `.pyc`, `.so`, `.toml`
or `.json` file that wasn't there when it was installed (what Python would import or the loader read). A folder that
isn't in apps.lock at all (copied there by hand) is skipped too, and an installed app with the id of a built-in one is
ignored. `app check` also lists apps.lock entries whose folder is gone.

**That checksum check is the only safeguard in 3.0.** An installed app's code runs inside Nilaya with the server's
rights, like the built-in apps: it isn't sandboxed, signed or reviewed. Install only apps you trust, and to update
one, remove it and install the new version (its tables stay; its new migrations run).

`make test` doesn't load installed apps (it's the same on every checkout). Run an installed app's own tests by naming
them, which loads them: `manage.py test nilaya_apps.bookmarks.tests`.

### What an installed app is

The same as a built-in app (manifest, `register(ctx)`, Django app, migrations), with these differences:

- Its package is `nilaya_apps.<id>` (the folder `<data>/apps/<id>/`, which Nilaya makes importable under that
  name), and everything its manifest names (`register`, `api`, `urls`, `local_files`, `tasks`, its integrations')
  is inside it. Its Django app label is its id; it can't list `django` labels of its own, nor `beat` entries (the
  beat schedule is in settings.py in 3.0).
- **It imports only `nilaya.sdk`** from Nilaya, besides Django, django-ninja and its own package: never `apps.*` (a
  built-in app) or Nilaya's other modules, which may change. The SDK (`nilaya/sdk/__init__.py`) is the surface Nilaya
  keeps stable for apps:
  - `nilaya.sdk.models`: `uuid_pk()`, `Owned` (an abstract model with a time-ordered UUID `id` and an `owner`, the
    user it belongs to), `Member`;
  - `nilaya.sdk.ids`: `uuid7()`; `nilaya.sdk.text`: `plain()` (typed text as stored), `html_to_text()`;
  - `nilaya.sdk.signals`, `nilaya.sdk.context` (register), `nilaya.sdk.services` (`services.get(...)`).

  Its API needs nothing for sign-in: Nilaya's API checks the session or API key (with the app's scope, from its
  manifest's `scopes`) before a view runs, and `request.user` is who's asking. Its migrations refer to
  `nilaya.sdk.ids.uuid7` and `settings.AUTH_USER_MODEL`, as `makemigrations` writes them.
- Its web half is a built ES module in its `web/` folder, named in the manifest (`[web] module = "web/index.js"`;
  the loader checks the file is there). Nilaya serves the `web/` folder at `/static/apps/<id>/`: the dev server
  from the app's folder, a production server after `manage.py collectstatic` (which copies it to
  `<static>/apps/<id>/`; deploy/nginx.conf serves `/static/apps/` without long caching, since the names aren't
  hashed). The shell loads that module when someone signs in (see
  [Installed apps' web code](#installed-apps-web-code)). `frontend/src/lib/app-manifest.json` lists only the
  built-in apps: installed ones differ from server to server.
