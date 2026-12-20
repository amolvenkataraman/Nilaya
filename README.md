<!-- header:start -->
<div align="center">

<img alt="Nilaya: A self-hosted life management and logging platform for a family." src="https://raw.githubusercontent.com/amolvenkataraman/Nilaya/master/.github/assets/banner.svg" width="100%">

![Django: 5.2](https://img.shields.io/badge/Django-5.2-0f6f68?labelColor=15181c&color=0f6f68)
![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-0f6f68?labelColor=15181c&color=0f6f68)
[![licence: AGPL-3.0 or commercial](https://img.shields.io/badge/licence-AGPL--3.0%20or%20commercial-0f6f68?labelColor=15181c&color=0f6f68)](#licence)

[What it is](#what-it-is) · [Apps](#apps) · [New in 3.0](#new-in-30) · [Try it locally](#try-it-locally) · [Self-hosting](#self-hosting) · [Documentation](#documentation) · [Contact](#contact)

</div>

<a href="https://haiscale.amolven.com/M1/"><img alt="HAI Scale M1, Mixed, human-leaning. Hand-written from 2020 to early 2025. Since then, AI coding tools have helped restore lost work and build new features, and I reviewed, tested and ran every change in production. The full history is in “How AI was (and wasn't) used” below. Provided as is, with no warranty." src="https://raw.githubusercontent.com/amolvenkataraman/Nilaya/master/.github/assets/hai.svg" width="100%"></a>
<!-- header:end -->

Calendar, tasks, habits, contacts, photos, places and notifications for a family, on a server you own, with ideas borrowed from Google Workspace.

<p align="center"><img alt="Nilaya home dashboard: today's agenda, tasks, a weekly time chart, habits and quick links" src="docs/screenshots/home-light-desktop.png" width="900"></p>

**Nilaya** (निलय, *ni-LAI-yuh*) is Sanskrit for "home" or "abode".

## What it is

Nilaya started in 2020 as a calendar for my school deadlines and grew each time my family needed something new. It has run in production for my family since 2021. Today it's nine apps that know about each other: open a day in the calendar and you see that day's photos and birthdays; open a place and you see every photo taken nearby; reminders from every app arrive in one inbox.

It's built for **a family or a small group**, a few people to a few dozen, on hardware you control. It isn't an enterprise suite.

Production holds about 110,000 photos. Photo search was also load-tested on 300,000 synthetic entries.

### Provenance (or: this is not a weekend AI project)

Parts of this code go back to 2020, written in high school, long before AI coding tools existed. The calendar's first JavaScript came byte for byte from [Docket](https://github.com/amolvenkataraman/Docket), the school scheduler I built during the COVID lockdowns, and Photos goes back to PikPic, my Hack the North 2021 project. Its first commit landed in February 2021, and it has run in production ever since, through four calendar rewrites, an SSD failure and a backup restore. The code has the scars to prove it: names I picked as a teenager, years of migrations around real, messy data, and quirks that only exist because real people used it every day.

That history is the point. Think of it as proof of age on an art piece: here's [the full story](docs/HISTORY.md), with commit hashes, and [every app through the years](docs/SCREENSHOTS-HISTORY.md) in screenshots.

## Apps

| App | What it does |
|---|---|
| **Home** | Today's agenda, open tasks, habits due, notifications, where your week went, quick links |
| **Calendar** | Month, week, day and agenda views; shared calendars with roles and invite codes; subscriptions to any iCalendar link, a public Google calendar or a UWaterloo WCMS calendar; private events shown to others as "Busy"; Insights on where your time went |
| **Tasks** | Nested projects as list, board, table, calendar or Gantt; plain-language quick add (`Pay rent tomorrow 5pm *bills !3 every month`); repeats, reminders, sharing |
| **Habits** | Yes/no or measurable habits, daily to monthly goals, streaks, a Loop-style score and a year heat map |
| **Contacts** | A personal CRM: imports, duplicate merging, interactions, keep-in-touch and birthday reminders |
| **Photos** | A timeline of photos and videos, RAW files and originals, camera libraries and shared albums, smart search (`dog toronto 2019`), object tags, faces, map, stats, storage, screenshot review and hidden photos; HEIC opens in any browser |
| **Places** | Saved places, the photos taken near each, places suggested from photo GPS, GeoJSON, Takeout and KML import and export |
| **Notifications** | One inbox, delivered to ntfy, Gotify, email, Discord or any webhook |
| **Settings** | Profile, preferences, two-step sign-in (an authenticator app and recovery codes), signed-in phones, per-app API keys, private ICS feeds; for admins, usage per person and app |

| Calendar | Tasks |
|---|---|
| ![Calendar month view](docs/screenshots/calendar-light-desktop.png) | ![Tasks table view](docs/screenshots/tasks-light-desktop.png) |
| **Photos** | **Photos smart search** |
| ![Photos timeline](docs/screenshots/photos-light-desktop.webp) | ![Photos smart search for "three rivers july 2026"](docs/screenshots/photos-search-light-desktop.webp) |

<sub>Fictional data. [More screenshots](docs/SCREENSHOTS.md) · [every app through the years](docs/SCREENSHOTS-HISTORY.md).</sub>

Everything works on a phone too, and every app has a typed API (`/api/v3/`) with per-app keys and guides written for developers and AI agents.

**Pick your apps:** run only the apps you want, for example just Calendar or just Photos, with `manage.py app disable photos`. A switched-off app's pages, API, feeds, reminders and background jobs aren't there, and its data stays for when it's back. Apps you write install the same way (`manage.py app install`), on an MIT-licensed SDK; [examples/bookmarks](examples/bookmarks) is a complete one. See [docs/APPS.md](docs/APPS.md).

## New in 3.0

3.0 rebuilds the foundation; the apps look and work as before.

- **Apps are plug-ins.** Each app describes itself in a manifest (`app.toml`): its pages, API, background jobs, schedule, files and menu entry. The platform loads only the apps that are on, apps talk to each other only through the SDK's services and signals, and an installed app's web code loads at run time, with no rebuild of the web app.
- **One config file.** `nilaya.toml` and a folder of secret files replace `settings_local.py`, `site.json` and `apps.json`; [`deploy/nilaya.example.toml`](deploy/nilaya.example.toml) lists every key.
- **A new data model** ([docs/v3/DATA_MODEL.md](docs/v3/DATA_MODEL.md)): UUID ids, consistent names across apps, and times kept exactly. Text is stored as typed (no more `&amp;`), and dates follow each person's time zone.
- **The API is `/api/v3/`**, with a typed schema and a Markdown guide per app.
- **Moving from v2 is one command.** `manage.py port_from_v2` copies a v2 database into a fresh 3.0 one in a single transaction, then checks row counts and values (passwords, two-step keys, API keys, devices, feeds, photo files, hashes and times). Unless every check passes, nothing is kept. Photo links, calendar feeds and API keys keep working. Step by step: [docs/v3/CUTOVER.md](docs/v3/CUTOVER.md).

## What it stands for

- **Family first.** It was shaped around how one family actually lives, not around an organisation chart.
- **Your server, your data.** Place names, place search and object detection run on the server. There's no third-party analytics, crash reporting, CDN or cloud API; the only outbound connections are OpenStreetMap map tiles and the ones you add (a calendar feed, a push channel). Set `[site] online = false` in `nilaya.toml` and the server talks only to your LAN.
- **Private by default.** Hidden photos stay hidden, even from their owner, unless revealed for a 30-minute session. Other people's private events show as "Busy". Usage analytics keeps only daily counts per person and app.
- **No mandatory big-tech services.** No outside accounts or logins are needed. Importing a Google calendar is there to help you move in, with your own API key, switched on by you.
- **Open source.** Anyone can read, change and host it (see [Licence](#licence)).
- **Phone apps outside the app stores.** The phone apps will be on F-Droid or sideloaded, never on Google Play or the App Store, so nobody else decides what runs on your phone. They need no Google services, so they work on a de-Googled phone (maps through MapLibre). If you build them, please don't publish them, or a fork, on an official platform store. That's a request, not a licence condition.
- **Built to fail gracefully.** Photos are plain files in folders on your disk. Caches, summary tables and Redis can vanish without losing anything. More in my [build philosophy](https://amolven.com/build-philosophy).

## Is it for you? Read this first

This is an **opinionated** project. It was shaped around how one family actually lives, so some choices will feel odd if you expect something else.

- **Photos is for people who care about their files.** It keeps RAW files and originals, separates camera *libraries* from shared *albums*, and shows where your storage goes. Apart from small thumbnails it stores no copies of your photos and never edits them (HEIC is converted for the browser on the fly): it was designed around a huge library on a small disk.
- **Calendar sync keeps a record.** It imports ICS and Google calendars and keeps their history, like a personal archive; it doesn't push changes back the way groupware does.
- **Photo ingest is folder-based**, for example phones syncing to an Ingest folder with Syncthing. There's no automatic phone backup yet.
- **Not planned:** clustering or high availability, bundled translations (it's English only; other languages are meant to come as packs you install), and end-to-end encryption of everything. Whoever runs the server can read its data; that's the model.
- **Other choices you inherit:** one React interface, self-hosted only, a lean trust model (all apps run in one trusted process), and API keys scoped per app.

## Lean by design

Nilaya is built to be fast and light, with as little bloat as possible, so it runs on far less hardware than most similar apps and platforms. Detailed benchmarks are coming soon.

- **nginx serves the files.** Photos, videos, thumbnails and the web app go straight from disk through nginx; Django only signs the links. Only HEIC photos pass through Django, to be converted for browsers that can't show them.
- **Small, proven AI models.** Object tags use D-FINE-N (15 MB). Faces use YuNet (0.2 MB) to find them and AuraFace (260 MB, only if you turn faces on) to recognise them. All run on ONNX Runtime: no PyTorch, no GPU and no separate machine-learning container. Object tagging takes about 0.17 s of one core per photo and about 220 MB of RAM while it runs, in a single background worker you can leave to run at night.
- **A relatively lean schema.** One Postgres database, with no separate search engine or vector store; photo summaries are precomputed views.
- **A lean trust model, on purpose.** Every app runs in one process and trusts the others, with no microservices, internal tokens or message bus between them. Nilaya assumes the people on a server trust each other and its admin (see [Is it for you?](#is-it-for-you-read-this-first)), and that assumption keeps it simple and quick.
- **Sized to the machine.** The Celery worker uses one process per core less one (1 to 4), the place-name service reads its data packs from disk as it needs them, there are no websockets, and the web app loads each page's code only when it's opened.

## Hardware

- **Storage can be tiered.** Put the database and thumbnails on an SSD and the original photos on a large HDD (`[paths] private` and `photos` in `nilaya.toml`).
- **Compute is flexible**, from a small single-board computer to a big server. Heavy features are optional: object tags and faces are a separate install (`server/requirements-ai.txt`, ONNX Runtime, no PyTorch), and `[photos] index_on_ingest = false` keeps ingest quick and leaves indexing for later. The offline place-name service reads its data packs from disk as it needs them, so only the parts in use stay in RAM.

## Try it locally

A self-contained copy with SQLite, no Redis, no nginx and dummy data ([localdev/README.md](localdev/README.md)):

```bash
localdev/setup.sh [--photos]      # venv, secrets, SQLite DB and dummy data (plus sample photos)
frontend/build.sh                 # builds the React app (Node 20.19+, 22 recommended)
localdev/run.sh                   # http://127.0.0.1:8000  (login: amol / localdev; also alex, sam)
```

## Self-hosting

Production runs on one Linux server: Python 3.11+, Postgres 14+, Redis, exiftool, Django under Daphne, a Celery worker and beat, a worker for AI indexing, and the placewise place-name service, behind nginx. Site-specific values live in one `nilaya.toml`, secrets in a folder of files next to it.

Node 20.19+ is needed only to build the web app, which you can also build on another machine and copy over (`frontend/dist/`). There's no one-command install yet; container images are on the roadmap.

- [docs/UPGRADING.md](docs/UPGRADING.md): server files and settings, the upgrade routine, and one-time steps by version.
- [docs/v3/CUTOVER.md](docs/v3/CUTOVER.md): moving a v2 server to 3.0.
- [`deploy/`](deploy): the start script, a config template, and an nginx template with the caching, HTTP/2 and signed-URL rules.

## Roadmap

3.0 is the foundation: the platform, the app loader and the new data model. Planned after it, not built yet:

- **Federation between homes:** servers that their admins pair (only admins can), off by default and built to work over a LAN or a VPN. Calendar and Tasks first, then Photos. Each app shares only what its manifest declares.
- **Calendar and contacts sync** with phones and desktop apps over CalDAV and CardDAV.
- **Container images** for Docker and Podman as the main way to install, with the raw code kept for developers.
- **Trust for installed apps:** signing with your own keys (trust on first install, a signed-only mode, a developer mode with every check off), checks at install time, and installs handled by the server itself.
- **More ways to build:** plugins (small pieces of logic inside one app, through that app's own plugin SDK), integrations (separate programs that sign people in with Nilaya), and bigger apps that can also run on their own.
- **More kinds of account:** friends with per-app access, temporary access for guests, and service accounts.
- **A network guard with two doors:** a private one for the LAN or VPN with everything, and a public one with only guest access, scheduling and federation.
- **Photos:** structured search (objects, places, people and dates together), smart albums, motion photos, bursts, star ratings, favourites and captions, and swapping photos with other self-hosted photo apps through add-ons that use an account their admin made.
- **Phone apps** on F-Droid or sideloaded, never in the big app stores.

## Documentation

[docs/README.md](docs/README.md) is the index: architecture, data models, upgrading, screenshots, [history](docs/HISTORY.md) and [screenshots through the years](docs/SCREENSHOTS-HISTORY.md). On a running server, the API reference is at `/api/v3/docs` and each app's guide at `/api/v3/<app>/guide.md`.

## How AI was (and wasn't) used

- **2020 to early 2025:** written by hand, no AI.
- **After the 2025 backup restore:** Cursor, Windsurf and Google Antigravity helped rebuild what the SSD failure took, then sped up fixes and features.
- **From November 2026:** Claude Code, for the security hardening, the V2 API, the new apps, the React interface and 3.0's platform (the app loader, the new data model and the move from v2).

Every change was reviewed, tested and used in production by me. Family and friends contributed ideas and the odd fix; the design, code and review are mine.

## Contributing

Contributions of any size are welcome if they follow the [build philosophy](https://amolven.com/build-philosophy). A signed Contributor License Agreement is needed before a PR is merged. Setup, checks and ground rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Nilaya is dual-licensed:

- **[GNU AGPL-3.0 or later](LICENSE):** use, change and self-host it freely. If you distribute it, or run a modified version as a service for others, publish your source under the same licence.
- **A commercial licence**, for use outside the AGPL's terms. Ask at [nilaya@amolven.com](mailto:nilaya@amolven.com).

The app SDK, [`server/nilaya/sdk/`](server/nilaya/sdk) and [`frontend/src/sdk/`](frontend/src/sdk), and the example app, [`examples/bookmarks/`](examples/bookmarks), are under the [MIT licence](server/nilaya/sdk/LICENSE): build on them under any licence you like.

## Contact

[nilaya@amolven.com](mailto:nilaya@amolven.com) is the contact for everything about Nilaya: commercial licences, the Contributor License Agreement, security reports, press and anything else. Bugs and feature ideas are best as [GitHub issues](https://github.com/amolvenkataraman/Nilaya/issues), so others can follow them; security problems go only to the email address ([SECURITY.md](SECURITY.md)).
