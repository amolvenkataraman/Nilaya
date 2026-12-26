<!-- header:start -->
<div align="center">

<img alt="Nilaya: A self-hosted life management and logging platform for a family." src="https://raw.githubusercontent.com/amolvenkataraman/Nilaya/master/.github/assets/banner.svg" width="100%">

![Django: 5.2](https://img.shields.io/badge/Django-5.2-0f6f68?labelColor=15181c&color=0f6f68)
![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-0f6f68?labelColor=15181c&color=0f6f68)
[![licence: AGPL-3.0 or commercial](https://img.shields.io/badge/licence-AGPL--3.0%20or%20commercial-0f6f68?labelColor=15181c&color=0f6f68)](#licence)

[What it is](#what-it-is) · [Apps](#apps) · [What sets it apart](#what-sets-it-apart) · [Try it locally](#try-it-locally) · [Roadmap](#roadmap) · [Contact](#contact)

</div>

<a href="https://haiscale.amolven.com/M2/"><img alt="HAI Scale M2, Mixed, even split. 100% human-written before 2025. Since then, mostly implemented by AI, with a whole lot of human ideas, testing, security checks, and repeated review and prompting. The full history is in “How AI was (and wasn't) used” below. Provided as is, with no warranty." src="https://raw.githubusercontent.com/amolvenkataraman/Nilaya/master/.github/assets/hai.svg" width="100%"></a>
<!-- header:end -->

Calendar, tasks, habits, contacts, photos and places for a family: six apps that work together, on a server you own, built to run lean and to work fully offline.

<p align="center"><img alt="Nilaya home dashboard: today's agenda, tasks, a weekly time chart, habits and quick links" src="docs/screenshots/home-light-desktop.png" width="900"></p>

**Nilaya** (निलय, *ni-LAI-yuh*) is Sanskrit for "home" or "abode".

## What it is

Nilaya started in 2020 as a calendar for my school deadlines and grew each time my family needed something new. It has run in production for my family since 2021, and today holds about 110,000 photos (photo search was also load-tested on 300,000 synthetic entries).

It's built for **a family or a small group**, a few people to a few dozen, on hardware you control. It isn't an enterprise suite.

## Apps

| App | What it does | Similar to |
|---|---|---|
| **Calendar** | Month, week, day and agenda views; shared calendars with roles and invite codes; calendars that import from an iCalendar link, a public Google calendar or a UWaterloo WCMS calendar; private events shown to others as "Busy"; Insights on where your time went | Google Calendar, Motion |
| **Tasks** | Nested projects as list, board, table, calendar or timeline (Gantt); plain-language quick add (`Pay rent tomorrow 5pm *bills !3 every month`); repeats, reminders, sharing | Todoist, Microsoft To Do |
| **Habits** | Yes/no or measurable habits, daily to monthly goals, streaks, a Loop-style score and a year heat map | Loop Habit Tracker |
| **Contacts** | A personal CRM: imports, duplicate merging, interactions, keep-in-touch and birthday reminders | Monica, Clay |
| **Photos** | A timeline of photos and videos with their RAW files, originals and Live Photo clips, camera libraries and shared albums, favourites and captions, smart search (`dog toronto 2019`), object tags, faces, map, stats, storage, screenshot review and hidden photos; HEIC, TIFF and RAW open in any browser | Google Photos, Immich |
| **Places** | Saved places, the photos taken near each, places suggested from photo GPS, GeoJSON, Takeout and KML import and export | Google My Maps |

<sub>Product names are trademarks of their owners. Nilaya isn't affiliated with or endorsed by any of them.</sub>

Across all of them:

- **Home:** today's agenda, open tasks, habits due, notifications, where your week went and quick links.
- **One notification inbox** for every app, also delivered to ntfy, Gotify, email, Discord or any webhook.
- **Two-step sign-in** with an authenticator app and recovery codes.
- **A typed API** (`/api/v3/`) with per-app keys and a guide per app, written for developers and AI agents.
- **Private ICS feeds** for calendar apps on your phone or desktop.
- **Works on a phone** in the browser.

| Calendar | Tasks |
|---|---|
| ![Calendar month view](docs/screenshots/calendar-light-desktop.png) | ![Tasks table view](docs/screenshots/tasks-light-desktop.png) |
| **Photos** | **Photos smart search** |
| ![Photos timeline](docs/screenshots/photos-light-desktop.webp) | ![Photos smart search for "three rivers july 2026"](docs/screenshots/photos-search-light-desktop.webp) |

<sub>Fictional data. [More screenshots](docs/SCREENSHOTS.md) · [every app through the years](docs/SCREENSHOTS-HISTORY.md).</sub>

## What sets it apart

This is about what Nilaya does today: its features, its technical design and how it is to use. The rules it's built by are under [Guiding principles](#guiding-principles).

- **Everything in one place.** Inspired by the way Google's apps work together on their own, Nilaya's six apps are built to be used together, but lean. They come in all shapes and sizes: Habits is one of the smallest and simplest, and Photos is by far the most complex. Each is a full app on its own, and they connect wherever it helps: open a day in the calendar and you see that day's photos and birthdays; open a place and you see every photo taken nearby. You can switch off any app you don't want (`manage.py app disable photos`), and nothing breaks except its connections to the others.
- **Each app aims at the best in its class.** Photos handles as many photos as any other photo app. Calendar and Tasks are built to be used together, as a full productivity and time-management suite rather than just a calendar, with much more to come. Places is for planning trips, like Google My Maps, with location history and location sharing planned. Contacts and Habits are newer and have seen less real-world use; they do what paid or privacy-invading apps do, and grow as needs come up.
- **Lean and low on resources.** See [Lean by design](#lean-by-design).
- **Secure, and able to run 100% offline.** Once it's installed, Nilaya needs no internet connection at all.
- **A calendar built to keep a record.** There are several kinds of calendar, and the default one keeps an archive of its events for your own later use, rather than mirroring its source.
- **A photo library that scales without the hardware.** Past a certain number of photos, Nilaya needs far fewer resources than other photo apps, and features can be switched off to go lower still. Photos and videos go out through nginx on signed, hashed links, so there are no proxy files to make and keep remaking. It handles HEIC, WebP, AVIF, TIFF, 19 RAW formats and videos, keeps a photo's RAW file and original together with it, reads straight from your folders and ingests in bulk, without big spikes in load.
- **Built to be built on.** Apps you write install the same way as the built-in ones (`manage.py app install`), on an MIT-licensed SDK; [examples/bookmarks](examples/bookmarks) is a complete one. See [docs/APPS.md](docs/APPS.md).

## Provenance (or: this is not a weekend AI project)

Parts of this code go back to 2020, written in high school, long before AI coding tools existed. The calendar's first JavaScript came byte for byte from [Docket](https://github.com/amolvenkataraman/Docket), the school scheduler I built during the COVID lockdowns, and Photos goes back to PikPic, my Hack the North 2021 project. Its first commit landed in February 2021, and it has run in production ever since, through four calendar rewrites, an SSD failure and a backup restore. The code has the scars to prove it: names I picked as a teenager, years of migrations around real, messy data, and quirks that only exist because real people used it every day.

That history is the point. Think of it as proof of age on an art piece: here's [the full story](docs/HISTORY.md), with commit hashes, and [every app through the years](docs/SCREENSHOTS-HISTORY.md) in screenshots.

A note on [the full story](docs/HISTORY.md): everything in it is real, from this project's Git history, my journal entries and my own memories, but AI put it together, because most of those notes existed only in point form or as voice dictation and weren't fit to publish as they were. I've read it end to end and can vouch that it's accurate. It will still read as AI-written, because in a lot of ways it is.

## Lean by design

Nilaya is built to be fast and light, with as little bloat as possible, so it runs on far less hardware than most similar apps and platforms. Detailed benchmarks are coming soon.

- **nginx serves the files.** Photos, videos, thumbnails and the web app go straight from disk through nginx; Django only signs the links. Only HEIC, TIFF and RAW-only photos pass through Django, to be converted for browsers that can't show them.
- **Small, proven AI models.** Object tags use D-FINE-N (15 MB). Faces use YuNet (0.2 MB) to find them and AuraFace (260 MB, only if you turn faces on) to recognise them. All run on ONNX Runtime: no PyTorch, no GPU and no separate machine-learning container. Object tagging takes about 0.17 s of one core per photo and about 220 MB of RAM while it runs, in a single background worker.
- **A relatively lean schema.** One Postgres database, with no separate search engine or vector store; photo summaries are precomputed views.
- **A lean trust model, on purpose.** Every app runs in one process and trusts the others, with no microservices, internal tokens or message bus between them (see [Is it for you?](#is-it-for-you-read-this-first)).
- **Sized to the machine.** It runs on anything from a small single-board computer to a big server. The Celery worker uses one process per core less one (1 to 4), there are no websockets, and the web app loads each page's code only when it's opened.
- **Heavy features are optional.** Object tags and faces are a separate install (`server/requirements-ai.txt`), and `[photos] index_on_ingest = false` leaves them for later. Duplicates and blur scores need neither: they run on the main worker.
- **Storage can be tiered.** Put the database and thumbnails on an SSD and the original photos on a large HDD (`[paths] private` and `photos` in `nilaya.toml`).
- **placewise, the offline place-name service, needs about 600 MB of RAM** with every pack installed (version 0.3: half of what 0.1 took), and less with fewer packs.

## Guiding principles

These are the rules Nilaya is built by, now and in future: its ethics and its policies.

- **Family first.** It was shaped around how one family actually lives, not around an organisation chart.
- **Your server, your data.** Place names, place search and object detection run on the server. There's no third-party analytics, crash reporting, CDN or cloud API.
- **No mandatory external services.** Nothing outside your server is needed. Everything that reaches out is optional and added by you: a calendar to import from, a push channel, a Google API key. By default Nilaya connects to the internet for nothing. Past the install itself (Python packages, building the web app, downloading the place-name data and AI models), it never needs to, and that's by design. Set `[site] online = false` in `nilaya.toml` to make the server talk only to your LAN. The one thing a browser fetches from outside is OpenStreetMap's map tiles.
- **Private by default.** Hidden photos stay hidden, even from their owner, unless revealed for a 30-minute session. Other people's private events show as "Busy". Usage analytics keeps only daily counts per person and app, on your server.
- **Open source.** Anyone can read, change and host it (see [Licence](#licence)).
- **Phone apps outside the app stores.** The phone apps will be on F-Droid or sideloaded, never on Google Play or the App Store, so nobody else decides what runs on your phone. They need no Google services, so they work on a de-Googled phone. If you build them, please don't publish them, or a fork, on an official platform store. That's a request, not a licence condition.
- **Built to fail gracefully.** Photos are plain files in folders on your disk. Caches, summary tables and Redis can vanish without losing anything. More in my [build philosophy](https://amolven.com/build-philosophy).

## Is it for you? Read this first

This is an **opinionated** project. It was shaped around how one family actually lives, so some choices will feel odd if you expect something else.

- **It assumes trust.** It's meant for a family, or a group whose members trust each other, on a server run by someone they all know and trust. Whoever runs the server can read its data; that's the model.
- **Photos is for people who care about their files.** It keeps RAW files and originals, separates camera *libraries* from shared *albums*, and shows where your storage goes. Apart from small thumbnails it stores no copies of your photos and never edits them: it was designed around a huge library on a small disk. Photos come in through folders, for example phones syncing to an Ingest folder with Syncthing.
- **AI indexing takes its time, on purpose.** It isn't built to be instant. It assumes photos arrive every so often and that indexing can wait, so it never overheats or overloads the machine, and the server stays free for everything else it runs.
- **Calendars come in several kinds; pick the right one.** The default isn't the same as elsewhere: it's an archive that keeps the events it imports, not a copy that follows its source. Full two-way import and export over iCalendar is in progress, and the default calendar isn't built for that.
- **Features follow need.** New features mostly come from something I need. An app first does what I want, then slowly gains what other people might want.
- **Not planned:** clustering or high availability, translations, and full end-to-end encryption.
- **Other choices you inherit:** one React interface, built for self-hosting, a lean trust model (all apps run in one trusted process), and API keys scoped per app.

## More documentation

- [docs/README.md](docs/README.md): the index, with architecture, data models, screenshots, [history](docs/HISTORY.md) and [screenshots through the years](docs/SCREENSHOTS-HISTORY.md).
- [docs/UPGRADING.md](docs/UPGRADING.md): setting up a server, its files and settings, and upgrading. A server needs Python 3.11+, Postgres 14+, Redis, nginx and exiftool; Node 20.19+ is needed only to build the web app, which can also be built on another machine and copied over (`frontend/dist/`).
- [`deploy/`](deploy): the start script, a config template listing every setting, and an nginx template.
- [docs/APPS.md](docs/APPS.md): switching apps on and off, and writing your own.
- On a running server, the API reference is at `/api/v3/docs` and each app's guide at `/api/v3/<app>/guide.md`.

## Try it locally

A self-contained copy with SQLite, no Redis, no nginx and dummy data ([localdev/README.md](localdev/README.md)). It's for trying Nilaya out on your own computer only: it runs on this machine alone and isn't set up to be a production server.

```bash
localdev/setup.sh [--photos]      # venv, secrets, SQLite DB and dummy data (plus sample photos)
frontend/build.sh                 # builds the React app (Node 20.19+, 22 recommended)
localdev/run.sh                   # http://127.0.0.1:8000  (login: amol / localdev; also alex, sam)
```

## New in 3.0

- **The database schema was rebuilt from the ground up**, and is now stable for future changes: UUID ids, consistent names across apps, text stored as typed, and dates in each person's own time zone.
- **Apps are plug-ins.** Each app describes itself in a manifest (`app.toml`): its pages, API, background jobs, schedule, files and menu entry. Only the apps that are on are loaded, apps talk to each other only through the SDK, and an installed app's web code loads at run time, with no rebuild.
- **One config file**, `nilaya.toml`, and a folder of secret files.
- **The API is `/api/v3/`**, with a typed schema and a guide per app.

## Roadmap

🧪 in testing · 🚧 in progress · 📋 not started

- 🧪 **Phone apps**, on F-Droid or sideloaded, never in the big app stores.
- 🚧 **Universal photo import and export:** move photos between Nilaya and other photo apps, cloud services and servers, once or kept in sync.
- 🧪 **Calendar and contacts sync** with phones and desktop apps over CalDAV and CardDAV.
- 🚧 **Container images** for Docker and Podman as the main way to install, with the raw code kept for developers.
- 📋 **Trust for installed apps:** signing with your own keys (trust on first install, a signed-only mode, a developer mode with every check off), checks at install time, and installs handled by the server itself.
- 📋 **More ways to build:** plugins (small pieces of logic inside one app, through that app's own plugin SDK), integrations (separate programs that sign people in with Nilaya), and bigger apps that can also run on their own.
- 📋 **More kinds of account:** friends with per-app access, temporary access for guests, and service accounts.
- 🚧 **A network guard with two doors:** a private one for the LAN or VPN with everything, and a public one with only guest access, scheduling and federation.
- 📋 **Federation between homes:** servers that their admins pair (only admins can), off by default and built to work over a LAN or a VPN. Calendar and Tasks first, then Photos. Each app shares only what its manifest declares.

## How AI was (and wasn't) used

- **2020 to early 2025:** 100% written by hand, without AI.
- **2025:** early AI coding tools (Cursor, Windsurf and Google Antigravity) helped rebuild what the SSD failure took, then sped up fixes and features.
- **From 2026:** mostly implemented by AI, with a whole lot of human ideas, testing, security checks, and repeated review and prompting.

The promise: every feature that goes into production has been tested by me. It's impossible to read every single line, but everything has been reviewed, with extra care for anything to do with safety or security. Family and friends contributed ideas and the odd fix; the design and the final say are mine.

## Contributing

Contributions of any size are welcome if they follow the [build philosophy](https://amolven.com/build-philosophy). A signed Contributor License Agreement is needed before a PR is merged. Setup, checks and ground rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Nilaya is dual-licensed:

- **[GNU AGPL-3.0 or later](LICENSE):** use, change and self-host it freely. If you distribute it, or run a modified version as a service for others, publish your source under the same licence.
- **A commercial licence**, for use outside the AGPL's terms. Ask at [nilaya@amolven.com](mailto:nilaya@amolven.com).

The app SDK, [`server/nilaya/sdk/`](server/nilaya/sdk) and [`frontend/src/sdk/`](frontend/src/sdk), and the example app, [`examples/bookmarks/`](examples/bookmarks), are under the [MIT licence](server/nilaya/sdk/LICENSE): build on them under any licence you like.

## Contact

Email [nilaya@amolven.com](mailto:nilaya@amolven.com) about anything to do with Nilaya: commercial licences, the Contributor License Agreement, security problems ([SECURITY.md](SECURITY.md)) or anything else. For bugs and feature ideas, [GitHub issues](https://github.com/amolvenkataraman/Nilaya/issues) are better, so others can follow along.
