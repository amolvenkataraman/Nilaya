# My Very Own Tech Giant: A History of Nilaya

*From a high-school homework planner to a family's self-hosted life management and logging platform, 2020 to 2026.*

> **How this was written.** Everything here is real: it comes from this project's Git history, my journal entries and my own memories. AI put it together, because most of those notes existed only in point form or as voice dictation and weren't fit to publish as they were. I've read it end to end and can vouch that it's accurate. It will still read as AI-written, because in a lot of ways it is.

Every big tech company has an origin story with a garage in it. Mine has a school timetable, a hackathon weekend, a dead SSD and a few hundred commits, many of them called "Did stuff". This is that story: what was built, when, what survived, what got rewritten three times, and what quietly died.

**Reading notes**

- **Dates** are git author dates. For the precursor projects without git history, I use file dates and mark them *inferred*. How photos got onto the server (scripts, rsync, Syncthing) never went through git: those dates are from memory and only as exact as a season.
- **Hashes** are short hashes in this repository: `git show <hash>` takes you to the moment.
- **Names.** The project was **Comptech** until November 2026, when the visible product became **Nilaya** (Sanskrit for "home, abode"). The code kept the old name until 3.0 renamed it, and this history uses it when it talks about the old days.
- **Authorship.** Everything up to the 2025 backup restore I wrote by hand, starting in high school, with no AI tools. After the restore, AI editors helped (Cursor, Windsurf and Google Antigravity). From November 2026 the work was done with Claude Code, and I reviewed, tested and ran every change. Each chapter says which era it is.

Every major version, rendered from its own commit: **[Screenshots through the years](SCREENSHOTS-HISTORY.md)**.

## Contents

1. [Timeline](#timeline)
2. [Before 2020: the folder came first](#before-2020-the-folder-came-first)
3. [2020 to 2021: the precursors](#2020-to-2021-the-precursors)
4. [2021: Comptech is born](#2021-comptech-is-born)
5. [2021 to 2022: the great revamps](#2021-to-2022-the-great-revamps)
6. [2023 to mid-2024: the quiet years](#2023-to-mid-2024-the-quiet-years)
7. [Late 2024 to early 2025: lost and found](#late-2024-to-early-2025-lost-and-found)
8. [2025: foreman for LLMs](#2025-foreman-for-llms)
9. [2026: the renaissance](#2026-the-renaissance)
10. [November 2026: the Claude Code overhaul](#november-2026-the-claude-code-overhaul)
11. [After going public](#after-going-public-november-to-december-2026)
12. [What's next](#whats-next)
13. [The apps that didn't make it](#the-apps-that-didnt-make-it)
14. [Numbers](#numbers)
15. [Commit-message hall of fame](#commit-message-hall-of-fame)

## Timeline

| Date | Milestone |
|---|---|
| Early 2010s | My dad's Python 2 scripts copy photos off the family's devices: the real ancestor of Photos |
| 2018 → 19 | The scripts move to Python 3 and get the `person/camera/year/month` folder layout every library still uses |
| 2020-05-12 | **[Docket](https://github.com/amolvenkataraman/Docket)**, my school scheduler for the COVID lockdowns: one calendar for deadlines split across Google Classroom and Brightspace. Deployed a week later |
| 2020-08 → 11 | Docket gains invites, school-wide events, timetables, an indoor school map, then chat, video calls and a home page (REV 1.1) |
| 2021-02-19 | **Comptech's first commit** (`69a0018`): a login page with a background image |
| 2021-03-02 | Calendar arrives with Docket's `calendar.js`, byte for byte (`16d8aeb`); school features removed the same day (`286f4e1`) |
| 2021-03 → 05 | Chat over WebSockets, Game Vault (Flappy Block, Scrabble), a countdown page, friend requests, an OpenID Connect provider |
| 2021-06-06 | First pull request: Google Calendar sync (`1c62746`), reviewed on my own Gitea server |
| 2021-07-30 | "Completely Revamp the entire codebase Part 1" (`8b709ef`). There is no Part 2 |
| 2021-09-18 | **PikPic**, a Hack the North 2021 project and the original Photos: search a folder by objects (YOLOv3), text (OCR) and faces |
| 2021-11-13 | Calendar revamp (`9ff9714`): subscriber roles, ICS calendars and the first `Todo`, the data model still in use |
| Early 2022 | The server moves off my Windows desktop onto a headless Linux machine, where it has run ever since |
| 2022-05-01 | "Making the Program of Theseus!" (`41e6f89`): the calendar's JSON API moves into `scheduler/api.py` |
| 2022-06 | Prom photos with no GPS: a script places them inside the venue, the seed of the location tool |
| Early 2023 | Photos start arriving by **rsync** |
| 2023-02-28 | **Photos revamp** (`bdda2e0`): timeline, photo heat map, Celery, calendar auto-sync, availability and public calendars. Game Vault and the OIDC provider are removed |
| Mid-2023 | Phones sync with **Syncthing**: an Ingest folder per library and 30 days of photos left on the phone |
| 2023-07-21 | Photo GeoGuessr, a notifications app stub, `base_v2.html` (`acafe96`) |
| 2024-03-28 | Todo statuses, a first `Habit` model, course-schedule import (`880d66f`) |
| 2024-05-31 | Last commit before the gap (`84ce14a`). Work through late 2024, including a handwritten V2 API, stayed on the server |
| 2025-01 | **The server's SSD fails**; the late-2024 work is lost |
| 2025-02-12 | "RECOVER BACKUP FROM DATA LOSS" (`eae3ab5`) from an April 2024 backup. Chat and the social media scaffold are switched off. From here on, AI editors help |
| 2025-03-11 | "I am a foreman for LLMs - Speedran the Map app" (`9f2f889`); photos show their city |
| 2025-05-09 | Photo heat map on a materialized view (`d835929`) |
| 2026-02-04 → 05 | Shared albums (`f5c3341`), scheduled ingest and `Comptech.sh` (`0e8df87`), **YOLO object search** (`9f3873d`), five years after PikPic |
| 2026-04-06 | First commits by an AI author: Claude on the web, GitHub PRs #1 and #2 (OpenStreetMap compliance) |
| 2026-05 → 09 | Photos: indexing on ingest, video object detection, better city names, stats, storage, RAW files, a justified grid, superlatives, nested albums |
| 2026-11-04 | **Claude Code overhaul, phase 1** (PR #10): security hardening from an audit, a local dev setup, no CDNs. Chat is removed |
| 2026-11-04 → 05 | Shared theme and dark mode, notifications with delivery channels, the **V2 API** on Django Ninja with per-app keys and agent guides, **Tasks**, **Habits**, **Contacts**, Places, hidden photos, ICS feeds, usage analytics, and a React interface at `/app/` |
| 2026-11-05 | PR #11 merged (`ae25cd0`): the React interface reaches parity; a 300,000-photo load test drives indexes, caching and a connection pool (timeline page 162 → 23 ms) |
| 2026-11-07 | **The React app becomes the only interface**, at `/` (`8991441`); the classic UI is deleted (`6187def`). Photos smart search (`9085a26`). AGPL-3.0 licence (`875be96`). The product is renamed **Nilaya** and the repository is prepared for publication |
| 2026-11-20 | **placewise** (`a136d73`): place names and place search offline, as a local service |
| 2026-11-24 | Django 5.2 LTS (`823faa3`); dual licence and a Contributor License Agreement (`10b7aa0`) |
| 2026-11-24 → 12-03 | Security rounds: sign-in limits per address that can't lock the owner out, HTTPS-only cookies, admin sign-in through the app |
| 2026-12-03 | HEIF photos from iPhones and Sony and Canon cameras (`a8acd42`) |
| 2026-12-09 | Object tags from D-FINE-N on ONNX Runtime replace ultralytics YOLO (`0210d53`); **pick your apps** (`6fc5a36`); usernames ready to be `username@domain` addresses (`4909657`) |
| 2026-12-09 → 14 | **Faces** grouped into people and linked to contacts; **Screenshots** as their own part of Photos |
| 2026-12 | **Nilaya 3.0**: the database schema rebuilt, apps as plug-ins, one config file and the `/api/v3/` API |
| Next | Container images, before 2027; then two-way phone sync, federation and more ways to build on the platform |

```mermaid
gantt
    title Comptech / Nilaya lifeline
    dateFormat YYYY-MM-DD
    axisFormat %Y
    section Precursors
    Docket school scheduler        :2020-05-12, 2021-10-24
    PikPic, original Photos :milestone, 2021-09-18, 1d
    section Eras
    Beginnings (handwritten)       :2021-02-19, 2021-07-29
    Great revamps                  :2021-07-30, 2022-05-01
    Quiet years                    :2023-02-28, 2024-05-31
    Lost work (2024 H2)            :crit, 2024-06-01, 2025-01-31
    Recovery and first AI help     :2025-02-02, 2025-05-09
    2026 renaissance               :2026-02-04, 2026-11-02
    Claude Code overhaul           :2026-11-04, 2026-11-07
    Public                         :2026-11-08, 2026-12-14
    section Apps
    Calendar                       :2021-03-02, 2026-12-14
    Chat (active)                  :2021-03-06, 2025-02-12
    Photos                         :2021-04-03, 2026-12-14
    Game Vault                     :2021-04-03, 2023-02-28
    Social media                   :2021-09-04, 2025-03-11
    Notifications                  :2023-07-21, 2026-12-14
    Places (map)                   :2025-03-07, 2026-12-14
    Tasks Habits Contacts          :2026-11-04, 2026-12-14
```

## Before 2020: the folder came first

People who try Nilaya Photos ask where the upload button is. For most of its life there wasn't one, and the reason is older than any code in this repository.

My dad is a command-line wizard: he grew up with computers long before phones, and does almost everything on one. In the **early 2010s** he had Python 2 scripts that copied photos off the family's devices onto a computer. Those scripts are the real ancestor of Nilaya Photos. I ported them to Python 3, and around **late 2018 or early 2019** gave them the folder layout they still use: `person/camera/year/month`. Every phone in the house was backed up that way: look for new photos, copy them over, file them by year and month.

So the layout is older than the app, and the scripts are older than the layout. The app was never in charge of the folders. They were there first, and the app learned to read them. When Comptech's first server ran on my own Windows desktop, quietly in the background while I used it for everything else, adding photos meant dragging them into the right folder in File Explorer. That was the whole upload feature, and it worked.

The same scripts grew, separately, into **[Gadgetry](https://github.com/amolvenkataraman/gadgetry)**: first a desktop app, and now a daemon that runs on a small board. Plug a phone in by USB-C, wait for the green light, unplug, and everything on it is backed up. That's how my parents' phones get done, and its folders are ingested like any other.

## 2020 to 2021: the precursors

Two earlier projects hold most of Comptech's DNA: Docket for the calendar's structure and its actual JavaScript, and PikPic for an idea that took five years to come back.

### Docket, the school scheduler (May 2020 to October 2021)

Docket was my answer to the COVID lockdowns. School had moved online onto two platforms, Google Classroom and Brightspace, with no connection between them. Docket put both in one place: a single calendar where students could find their deadlines, assignments and exam dates.

It was a Django app for running a school's day-to-day: classes, teachers and students, assignments with deadlines and priorities, events, and a rotating day/period timetable, all centred on a month calendar. Its first commit, "Initial", is from **2020-05-12**, followed the same day by "Created calendar". The git log reads like a diary of a teenager shipping software:

- **2020-05-19**, "Finally ready to deploy", to Heroku. A commit the same day is called "Added Ads".
- **August 2020**, "REV 0.9 Almost ready for distribution", then an upgraded invite system, organisation-wide events and timetables.
- **2020-08-31 to 09-04**, a **Map** app: an indoor map of the school, with floors, floor plans, rooms and entrances, drawn with Leaflet and editable by admins.
- **2020-11-04**, "REV 1.1 Added Chat, Videocall and Homepage app", plus a `stats` app that recorded each device's browser, OS, screen size, CPU cores and memory.
- **June 2021**, a demo copy got "REV 2.0", a run of suggestion-driven changes ("SUGGESTION 3: Colour Coding") and some of my all-time best commit messages: "Pray it work", and the sequence "E", "EE", "EEE", "EEEE".
- **2021-10-24**, "Shut Down".

**What carried into Comptech:**

- **The calendar itself.** Comptech's first `calendar.js` (`16d8aeb`) is byte-for-byte identical to Docket's at REV 1.1, and Comptech's 2021 home page listed the app as "Calendar (formerly Docket)". The first scheduler even shipped with Docket's school models (`Class`, `Assignment`, `Invite`, `Period`, `Day`) until `286f4e1`, the same day, removed them and made the calendar personal. Docket's invite codes survive: Calendar still shares calendars with them.
- **Dated items beside events.** Docket drew assignments on the calendar; Comptech kept the idea, first as tasks and assignments on the grid (`fd19737`), then as the calendar's own `Todo` model (`9ff9714`). They lived inside the calendar until Tasks became an app of its own in November 2026.
- **Chat, map and stats.** Comptech started its own chat in March 2021 and got a map app in 2025. Its first commit vendored the same Leaflet, Handlebars and UA-parser trio Docket used. The 2026 usage analytics are Docket's `stats` grown up, and much more private.
- **Docket's login** was also where I very likely tested "Log in with Comptech": a copy of Docket was wired to an OpenID Connect provider at exactly the endpoint Comptech started serving in May 2021.

### PikPic, the original Photos (Hack the North 2021)

PikPic has no git history, only file dates: **2021-09-18** and **2021-09-19**, the Hack the North 2021 weekend. It's a Flask app, "a fast and efficient way to view, and search the photos on your computer". You opened a folder and got a wall of thumbnails, and once the folder was indexed, a sidebar with Object, Text and Face Search. For each image, its indexer:

- detected **objects** with YOLOv3 (OpenCV's DNN module and the COCO labels);
- read **text** with Tesseract OCR;
- recognised **faces** with FaceNet embeddings against a folder of known faces.

Side experiments in the same folder tried selfie segmentation, an image captioner and a "find similar photos" script.

PikPic set the idea of *searching your photos by what's in them*. Comptech's own photo pages were still a plain grid of thumbnails for years. Object search arrived in Comptech on **2026-02-05** (`9f3873d`), smart search that reads free text into places, objects, cameras and dates on 2026-11-07 (`9085a26`), and faces grouped into people in December 2026. Of PikPic's three searches, only text hasn't made the jump.

## 2021: Comptech is born

**February to July 2021 · 33 commits · all handwritten**

The README written on 2021-06-06 states the mission in four words: **"My very own tech giant."** It also set rules that have survived every rewrite: never load CSS or JS from a CDN, and never call another company's servers without my consent.

### The first weeks

- **2021-02-19, `69a0018`**, "Created basic site, and login page with background". A custom `ComptechUser` model, login and register pages, and a `bg_images` app whose only job was big landscape photos behind the login form. A fresh install crashed until you uploaded one.
- **2021-02-22, `061afa9`**, "Added SSL encryption"; **2021-02-24**, a mobile-friendly login and the start of profiles.
- **2021-03-02, `16d8aeb`**, "Added calendar, Started on mainsite, added Navbar". The scheduler arrives with Docket's models and JavaScript, plus a home page, an apps page and error pages. Later that day, `286f4e1` strips out the school.

### Chat, games and everything else

- **2021-03-06 to 03-23**, a chat app on Django Channels, working over WebSockets by "Made Chat Functional" (`429e0b4`). The same work added a per-account `dark_mode` field that lived until November 2026.
- **2021-04-03, `d6a1ea1`, "Did all kinds of stuff, cant explain here :D".** In one commit: an empty `photos` app, a `gamevault` app with **Flappy Block** and a YMCA game, a `microapps/birthday` app (gone a week later), scroll animations, and 1,336 lines of calendar template changes.
- **2021-05-01, `08a7bf5`, "I wrote some code".** It was a multiplayer **Scrabble** game over WebSockets, a **countdown** page and friend requests.
- **2021-05-05 and 05-09**, "Finalized Calendar", then "Completely Finished Calendar" (`fd19737`). It was not finished: it was revamped at least four more times. The same commit made Comptech an **OpenID Connect provider**.
- **2021-05-31, `d82ff1f`**, "Did stuff": the first real `Photo` model and photo pages, and a `ding.wav` for chat.

### Getting organised

June 2021 is when Comptech started acting like a real project: the first README (`278453c`), calendar types, a first sync model, and on **2021-06-06 the first merged pull request**, "Added Google Calendar sync capability" (`1c62746`), reviewed on my own Gitea server. Then admin import and export, the first `requirements.txt`, and the only commit in the whole history by another human: my brother Bala, "Fixed typo in README" (`d52a071`). "Removed SSL Certificates" from the repository and "Upgraded security" followed on 2021-06-20: a good instinct, even if secrets kept turning up in the code until 2026. July brought PR #2 (`Upgrade_Calendar`), a commit called "UWU", and "Calendar Upgrade #65536", which also swapped an 18,083-line `moment.js` for the minified build.

By mid-July 2021, Comptech had accounts, a calendar with Google sync, a countdown, a working chat, two games, the start of Photos and a home page tying it together.

## 2021 to 2022: the great revamps

**July 2021 to May 2022 · 9 commits · handwritten**

Fewer commits, much bigger ones. This is where I learned that code you wrote six months ago is code somebody else wrote.

- **2021-07-30, `8b709ef`, "Completely Revamp the entire codebase Part 1".** A rework of the calendar models and views. There is no Part 2.
- **2021-09-04, `6218399`, "Ready for CareerConnect".** Calendar polish, and a `socialmedia` app scaffold that never grew.
- **2021-11-13, `9ff9714`, "Complete Calendar Revamp, Other Updates."** The data model that still underlies Calendar: calendar types (local, ICS, Google), a `Subscriber` table with **roles** (Owner, Admin, Subscriber), and the first **`Todo`**.
- **2021-12-28, `675c59d`**, the calendar's JavaScript moves out of the template into `script.js` (1,457 lines), with dark and light calendar styles and a dedicated `sync.py`.
- **2022-02-06, `cc01ac7`, "Calendar V 5.0.2".** Yes, the calendar had version numbers. Photos got its first `Album`.
- **Early 2022**, the server left my Windows desktop for a **headless Linux machine**, which has run it ever since. For about a year, photos took a clumsy route there: onto my computer first, then across with an SCP or FTP tool.
- **2022-04-08**, chat commands, a bigger profile page and a social media data model.
- **2022-05-01, `41e6f89`, "Making the Program of Theseus!"** My favourite commit title in the repository. The calendar's views lost about 450 lines and its JSON endpoints were rebuilt in a new `scheduler/api.py`. Replace every plank and ask whether it's the same ship: four years later the November 2026 overhaul did that to the whole platform.
- **June 2022, prom night, with no GPS.** For a couple of days around it my phone had GPS off, and the photos friends shared came over Discord and WhatsApp, which strip the location, so a whole night was missing from the map. A script put them back, spread with a little noise inside the venue's bounding box, because a pile of photos on one point didn't display properly (and nobody needs to know which corner of the ballroom a photo was taken in). It's what started the first editing feature, a year later.

## 2023 to mid-2024: the quiet years

**February 2023 to May 2024 · 9 commits · handwritten**

Busy years, judging by the gaps. Commits got rare, but each one carried a season of work.

### 2023: Photos grows up

- **Early 2023, rsync.** A professor mentioned it in class while covering something related; I started using it and never looked back. Cameras go in by SD card: plug it in, rsync it to the server. It skips what's already there and is idempotent, so running it twice does no harm, and as long as the arguments are in the right order it never breaks anything. Even photos friends share go this way: download them, keep the ones I want, rsync those into Ingest. A web upload would have been slower than that for the one person using it, so for years it didn't get built.
- **2023-02-28, `4e9d6da`**, "Removed Unwanted Files": Game Vault and the OIDC provider go.
- **2023-02-28, `bdda2e0`, "Complete revamp of Photos app, delete unused code."** The most important commit of the decade for Photos, and a big one for Calendar:
  - a photo timeline, day pages and a **photo map with a heat map**;
  - indexing scripts that read dates and EXIF and made thumbnails;
  - **Celery** for background work and calendar **auto-sync**;
  - an **availability** page and a **public** calendar page;
  - University of Waterloo event sync, as calendar type 50.

  It reads the same folders my scripts had been filling for years, and like PikPic it only views.
- **2023-04-09**, the login background app from the first commit retires after two years.
- **Mid-2023, Syncthing.** A friend told me about it, and the phones moved over. Since then that's simply how phone photos reach the server, and the rest grew around it: an Ingest folder per library, deletes that flow back, and 30 days of photos left on the phone. Thirty days was all I needed: anything I wanted to send or post, I sent within a month, and anything older I looked at on a computer. One phone got water-damaged while Syncthing was uploading a photo taken minutes before; as far as the logs show, it finished the upload underwater.
- **2023-07-21, `acafe96`, "Did stuff".** An understatement again: a **photo GeoGuessr** game (guess where your own photo was taken), a new calendar page, a new base template, a `Makefile`, and the first, empty, **notifications** app.

  The game came out of my prom (June 2022, above): typing coordinates into a terminal is miserable when you could point at a map, so I wanted a proper tool. On the way there came this game, because I might as well, and then the location tool: the first thing in the web app that could *change* a photo.

### 2024: todos, habits and courses

- **2024-03-28, `880d66f`, "Did some things".** Todos got statuses and completion tracking, a first **`Habit`** model appeared in the scheduler, course schedules could be imported, a notification model arrived, and Photos gained a viewer page and a second GeoGuessr mode.
- **2024-04 to 05**, university course info, photo security improvements, and the indexer moved inside the app.
- **2024-05-31, `84ce14a`**, "Update gitignore and readme". **The last commit before the gap.**

### Why Photos stayed view-only for so long

**The Django shell was the edit button.** If you wonder why something isn't in the web app, there's about an 80% chance it's because I did it in the Django shell, one of the reasons I picked Django in the first place. Deleting photos meant looking up their IDs and deleting them there; there was no delete button on the web until very recently. Wrong dates took a couple dozen shell scripts, some pulling times and places out of GPX tracks. The web app was for looking; the shell was for changing things.

**An upload button would have let people in.** For years there was no role-based access: anyone with an account could open every app, and I'd made accounts for friends so they could share calendars with me. With Photos view-only, the worst a friend could do was look. An upload button would have quietly offered them free storage on my disks, and anyone handed that with no rules attached would probably use it. Uploads are also a way in for malicious files: my own scripts only took the right kinds of files, and a public upload would have needed all of that and more. For a while there was a special folder anyone could drop files into, which I then moved into Ingest by hand; it came out for security reasons.

**Features followed the family.** After the location tool, features came one at a time, mostly when someone in the family needed one. My parents wanted to look at a trip as a whole and share it with relatives, which is where shared albums came from. They use the web version: like me, they're computer people first.

## Late 2024 to early 2025: lost and found

There are no commits between **2024-05-31** and **2025-02-02**. The silence isn't idleness.

During the second half of 2024 I kept building on the server, including a **handwritten V2 API**. Most of it never reached the repository. In **January 2025** the server's SSD failed, and the work from the second half of 2024 went with it.

What came back was a **backup from April 2024**. The README, edited during the recovery, says so plainly:

> My very own tech giant. (Recovered backup from April 2024 modified for running with the current server setup)

and a line later:

> WARNING: This is a half-decade old codebase carrying all the technical debt that high school me created.

The recovery:

- **2025-02-02**, a revert to get the repository back to a known state.
- **2025-02-12, `eae3ab5`, "RECOVER BACKUP FROM DATA LOSS".** Settings adjusted for the new server; **chat switched off** (its separate database and Redis channel layer commented out), and the social media app with it; an nginx config with signed media links; new photo fields for EXIF and AI index data.
- **2025-02-13, `70fdf6c`**, "Finalize restoration from backup": photo delete, video thumbnails, and a script to re-import an existing library.
- **2025-02-24**, GPX-based location finding, and a script that guesses a photo's location from its neighbours.

A small detail may be the ghost of the lost API: on 2025-03-11, `ae534b5` ("Added new API files") created two empty files, `photos/api_v2.py` and `scheduler/api_v2.py`. They stayed empty until a typed V2 API shipped in November 2026.

> **Lesson recorded for posterity:** the git remote held history up to May 2024, the server held everything after, and the SSD held the server. Every upgrade routine since starts with `pg_dump`.

## 2025: foreman for LLMs

**February to May 2025 · 19 commits · the AI-assisted era begins**

After the restore, the code was behind what I had built and lost, and AI editors (Cursor, Windsurf and Google Antigravity) helped bring it back up to that spec. The pace changed at once: **14 commits in March 2025**, more than 2022, 2023 and 2024 combined.

- **2025-03-07**, "Added basic Map app" (17 lines), and a fix for all-day ICS events.
- **2025-03-11, `9f2f889`, "I am a foreman for LLMs - Speedran the Map app".** Four days after the scaffold: 1,143 new lines, a map page with location categories. The title is my job description for this era: I directed, the models typed.
- **2025-03-11**, the social media scaffold is removed after three and a half years; "Photos UI changes feat. Cursor", the first AI tool named in a commit; offline reverse geocoding so photos show their city; and "Added Neonatim integration" (Nominatim, misspelt: a reliable sign of a human writing commit messages at speed).
- **2025-03-26**, video metadata through exiftool.
- **2025-05-09, `d835929`**, "Sped up photos heatmap with a materialized view": a Postgres view pre-aggregates photo locations so the heat map loads fast.

Then nine months of quiet.

## 2026: the renaissance

**February to early November 2026 · 54 commits · AI-assisted**

2026 is when the project woke up properly. Commits arrived in themed bursts, and mid-year a new author appeared in `git log`: **Claude**, opening pull requests from Claude on the web.

### February and March: albums, Celery and seeing objects

- **2026-02-04**, **shared albums** (`f5c3341`), shared with other people or made public; the 2024 `Habit` model is removed, to come back in November as an app of its own. **Scheduled ingest** with Celery beat, and `Comptech.sh`, the tmux launcher that still runs the server (`0e8df87`).
- **2026-02-05, `9f3873d`, "YOLO-based image object search".** PikPic's dream, five years later: the library becomes searchable by object.
- **2026-03-12**, a Calendar day: the day and week views refactored (800 lines) and **Google Calendar-style keyboard shortcuts**.

### April: Claude arrives

- **2026-04-06**, PRs #1 and #2, by Claude: map searches through a server-side **Nominatim proxy** with a proper User-Agent, OpenStreetMap attribution on the tiles, and a referrer fix for blocked tiles. The first commits by an AI author, and the first not written by me since my brother's typo fix in 2021.
- **2026-04-19**, PR #3: the `docs/` folder, with data models and ETL pipelines for Calendar and Photos. The first real technical documentation in five years.

### May: the photo engine

**25 commits, the busiest month until November.**

- **2026-05-11**, PRs #4 to #7: AI indexing runs after each ingest; **videos get object detection**, sampling frames at a rate scaled to their length; a BGR/RGB mix-up that produced zero detections is fixed; and **city detection** moves from "nearest place" to a population-and-distance score, so a photo taken downtown shows the city's name, not a neighbourhood's.
- **2026-05-28**, a refactoring day: a calendar time zone bug, the Map app moved into proper static files, and a Photos UI refactor.
- **2026-05-29**, a feature day: **Stats** and **Storage** pages, **RAW files** matched with their JPEGs, a **Search** page and a **justified photo grid**.

### June to September: polish and superlatives

- **2026-06-03**, PR #8: a "Codebase Inventory & Rewrite Brief", a full feature inventory meant as the spec for a from-scratch rewrite. There was never a rewrite: what the brief taught went into upgrading this codebase instead.
- **2026-06-28**, **blur scores** and perceptual hashes for quality and duplicate detection, and an `index_photos` command.
- **2026-07-14**, PR #9: the original per-photo "dot" heat map returns beside the blob heat map, with a single-day filter.
- **2026-07-31**, the **Superlatives** page: biggest, furthest, busiest days and more.
- **2026-08-07**, "Add (back) media upload page", the "(back)" a quiet nod to something lost in 2025.
- **2026-09-14**, a new ingest process, **nested albums** and "importables".
- **2026-11-02, `f5fabc5`**, "Stuff": in fact a 261-line video compressor. The last commit before Claude Code.

## November 2026: the Claude Code overhaul

**About 130 commits on 4 and 5 November, nearly 40 more on 7 November · Claude Code, reviewed and run by me**

Three moves: an audit-driven hardening pass, a platform-wide upgrade on top of it, and then one interface and preparation for going public. The commit timestamps record when finished work was committed in reviewable slices, not every hour it took.

### Phase 1: security hardening and local dev (PR #10)

Five years on a private family server had left assumptions that only hold when everyone on the network is family. An audit listed them, and Phase 1 fixed them before anything else changed (merged as `81b9982`):

- **Security from the audit** (`732eeda`): calendar write checks, album and photo scoping, safe redirects, re-encoded profile pictures, parameterised SQL, escaped user text, API keys moved out of the code, framing protection, and Celery limited to JSON.
- **A local test environment** (`c158efa`): SQLite, no Redis or nginx, tasks run inline, dummy data, and a smoke test that signs in and checks every page.
- Calendar queries, subscribing, invites and the public page fixed; no state changes on GET; profiles behind sign-in; `ALLOWED_HOSTS` no longer `'*'`.
- **The chat app is removed** (`5339220`), 21 months after it was switched off.
- **No CDNs, no vendored blobs** (`dc96ccf`, `7054aaa`): 52 third-party files (44,693 lines) leave git and are fetched at deploy time, pinned by SHA-256. The 2021 rule against CDN links is enforced at last.

### The platform upgrade (`improve/phase-1`)

- **A design system and dark mode**: redesigned sign-in pages, a shared theme on Bootstrap 5.3, every classic app restyled (Calendar alone 2,091 lines in), and dark mode chosen per device instead of per account.
- **Notifications** (`0adb644`, `9ed6d13`, `5d79c6d`): an inbox, a bell with unread badges, delivery to **ntfy, Gotify, email, Discord or any webhook** (LAN-only while `ONLINE_MODE` is off), and automatic reminders for events, deadlines and todos, plus a morning agenda.
- **The V2 API, take two** (`0adb644`, `eaa6ce9`, `4e2d2b1`): `/api/v2/` on **Django Ninja**, **per-app API keys** (hashed, shown once, read and write scopes per app, expiry) and **Markdown guides for AI agents** generated from the live schema. Almost two years after the handwritten V2 API died with the SSD, a typed one shipped.
- **Tasks** (`c01d3db`, `20f3e6d`): five years after the calendar's `Todo`, an app of its own, built on the same table so Calendar and Home kept working. Projects, kanban buckets with WIP limits, labels, reminders, relations, recurring tasks, sharing, and **natural-language quick add** (`Pay rent tomorrow 5pm *bills +Home !3 every month`). A follow-up ruled that **"tonight" means 8 pm**.
- **Habits** (`1fd7815`): yes/no and measurable habits, goals per day, week or month, schedules, streaks that respect skips and pauses, a Loop-style score and a year heat map.
- **Contacts** (`7035fce`, 4,988 lines): a personal CRM with vCard, Google, Outlook, LinkedIn and CSV import (with preview, dedupe and merge), 30 profile networks, interactions, relationships, and keep-in-touch and birthday reminders.
- **Places** (`72cccbe`): a detail panel, photos taken nearby with visit history, **places suggested from photo GPS**, want-to-go and visited lists, and GeoJSON, Takeout and KML import and export.
- **Calendar**: an **Insight** tab (where your time went), an **Upcoming** agenda and "Add to tasks"; **private ICS feeds** so phone calendar apps can subscribe.
- **Photos**: **hidden photos**, an owner-only flag revealed only through a 30-minute session that never works over API keys, and a **Google Photos-style redesign** with sticky days, a date scrubber, a selection bar and an info panel.
- **Analytics**: privacy-respecting usage counts, simplified within hours to per-person, per-app, per-day counters: no URLs, IPs or browser details. The opposite of Docket's 2020 device table.
- **A React interface** at `/app/`: React 19, React Router, TanStack Query, TypeScript and Vite, built only on the V2 API, with no UI kit, no CDN and a strict Content-Security-Policy.

It is the only era in which the codebase got both much bigger and much cleaner (see [Numbers](#numbers)).

### The morning after: parity, speed and hardening (5 November)

**"It has to copy over all functionality AT LEAST."** I opened the new interface, tried to make an album, and couldn't. Every classic route was then audited against the V2 API and the gaps closed: shared albums with covers and roles, library sources and ingest, profile pictures, availability, the photo stats and storage pages, a viewer that zooms to full resolution on the *same* original file, GeoGuessr and the location tool, and every calendar sync option. `webcal://` links, which had never worked, started working.

**Speed, measured.** An audit seeded 300,000 fake photos and timed everything:

- a missing `date_taken` index meant every timeline page sorted the whole library; adding it took a page **from 162 ms to 23 ms** (`06ddcd4`);
- a connection pool, a Redis cache for photo aggregates that clears when a photo changes, and calendar sync that writes only what changed (`f465916`);
- pages showing in about 100 ms instead of 380, and first loads batched into single requests;
- content-hashed static files, because nginx had told browsers to cache them forever.

One idea was firmly rejected: generating smaller preview copies of photos. With 800 GB of originals and no spare disk, the rule became "load the same image, just display it differently".

**Bugs found by looking.** A photo with the right latitude and a longitude of exactly 0.0 appeared in southern France; exactly 0 now counts as broken GPS. Viewers turned out to be able to delete photos. A fresh review found private events leaking into ICS feeds, series losing their exceptions when moved across a daylight-saving change, and a feed with one duplicated UID silently importing nothing. A final pass closed request forgery through feed links and cross-app API key scopes. The suite reached 143 tests and PR #11 was merged that afternoon (`ae25cd0`).

### One interface, and going public (7 November)

- **One interface.** `8991441` made the React app the site itself, at `/`, with React sign-in and the public pages. `6187def` deleted the classic Django-template UI: every classic page, template and static file, and the legacy JSON endpoints. One of them, `/calendar/block/`, had told anyone, signed in or not, the categories of a person's current events; the availability endpoint replaces it.
- **Smart search** (`9085a26`): free text such as `dog toronto 2019` is read into places, objects, cameras, dates, types, albums and libraries, with typo matching, shown as removable chips.
- **Smaller files.** The biggest API modules (`scheduler/api_v2.py` at 1,420 lines, `tasks/api.py`, `photos/api_v2.py`) were split, each checked against an identical OpenAPI schema.
- **Going public.** Site-specific values moved into an untracked `site.json`, personal details left seed data, scripts and docs, `nginx.conf` became a template, the history was cleaned of private details, and the [screenshots through the years](SCREENSHOTS-HISTORY.md) were rendered offline from each version's own code with fictional data. The project was licensed under the AGPL-3.0 (`875be96`).
- **Nilaya.** Just before going public, the product got its final name: Sanskrit for "home, abode", with Indian roots, at home anywhere. Page titles, emails, notifications, feeds and the API key prefix (`nly_`) changed; the code name stayed, because it ran through the Django project and the database schema, until 3.0 renamed them too.

## After going public (November to December 2026)

**About 200 commits · Claude Code, reviewed and run by me**

Going public raised the bar: every dependency's licence checked, every outbound call justified, and the security model written down.

- **placewise** (`a136d73`, 2026-11-20): place names and place search offline, as one local service shared by Photos and Places, so nothing about where your photos were taken leaves the server. Searching a lake or a bay finds the photos taken on or near it, within a distance that scales with its size.
- **The last legacy CSS** went (`d012bcf`), after a screenshot-by-screenshot comparison of every app against the classic pages.
- **Django 5.2 LTS** (`823faa3`), and a **dual licence**, AGPL-3.0 or commercial, with a Contributor License Agreement (`10b7aa0`).
- **Security rounds**: failed sign-ins limited per username *and* per address (IPv6 by /64) without ever locking the owner out, HTTPS-only session and CSRF cookies, and Pillow restricted to decoding only the formats Nilaya keeps.
- **HEIF photos** from iPhones and Sony and Canon cameras (`a8acd42`), then moved to a decode-only build (`c5830ce`), because the usual wheels bundle a GPL encoder.
- **Object tags from D-FINE-N** on ONNX Runtime (`0210d53`), trained on COCO, replacing ultralytics YOLO: no AGPL model code, no PyTorch, and an optional install.
- **Usernames** became lowercase letters and digits (`4909657`), ready to be `username@domain` addresses.
- **Pick your apps** (`6fc5a36`): every app and cross-app integration can be switched off, and an app that's off doesn't exist: no pages, API, feeds, reminders or background jobs, with its data kept for when it's back.
- **Faces** (`bab7ef5` onwards): faces found locally with the AI install, grouped into people per account, linked to contacts, with "Same person?" merging, hidden faces and faces in videos. I was very particular about it telling my brother and me apart, because most face models think we're the same person; someone who grew up an only child might never feel that need. The flip side: I've never had a pet, so I have no feel for what a pet feature needs, and pet recognition isn't coming any time soon. We build for what we've lived.
- **Screenshots** (`c693bbd` onwards): found by headers and file names without storing anything but the path, routed per library, and laid out like the photo timeline; each knows its app and device.
- **One chart kit** for the whole web app (`8c8dbc9`).
- **Two-step sign-in** with an authenticator app, and **calendar kinds** (own, subscribed and generated calendars), at the end of the year.

### Thirty days stopped being enough

What changed is me. I make content now, with a much nicer phone that I use far more, and for the first time three things line up: lots of very large files (far more video), a phone with room to keep them, and a reason to keep them there. I was also tired of juggling a phone gallery that shows what's local and a web app that shows everything else, and wanted one timeline on the phone. That's why there's a Nilaya phone app at all. The old way has started to cost something too: saving a year of photos back to my phone sends them all to the server again as if they were new.

So why can't the phone app free up space yet? Because I've seen the worst case second-hand. A friend built a backup tool; it broke, and deleted *both* copies, the original and the backup. People trust backup tools more than almost any other software, which is exactly what makes them dangerous: a tool that frees up space after uploading has the power to destroy the only copies of someone's photos. A tool I build for myself can have bugs, as long as I've found the ones that would hit me. A tool I publish is different: someone else will hit a bug I never would, and lose photos I'll never see.

> I don't owe anyone the best product. But I do owe them this: never delete people's files because I got the code wrong. I'd rather ship nothing than ship something with any chance of that.

That's why deleting a photo in Nilaya means typing *DELETE*, why a Trash folder that keeps deleted photos for 30 days is coming next to Ingest, and why the phone app gets ingest only once it's tested hard enough that it can never delete a photo on both sides.

## What's next

There won't be a separate successor. For a while the plan was a from-scratch rewrite, called Memex; instead, this app is being upgraded into the complete platform. **Nilaya 3.0**, released in December 2026, keeps everything here and every family's data, and lays the foundation:

- **A rebuilt database schema**, stable for future changes: UUID ids, consistent names across apps, and dates in each person's own time zone.
- **Apps as plug-ins**, each described by a manifest, loaded only when switched on, and talking to each other only through the SDK.
- **Settings in one config file**, and real version numbers, with breaking changes only in major versions, each with an upgrade script.

Next, in rough order:

- **Container images** as the main way to install, coming soon and ready before 2027, with the raw code kept for developers.
- **Two-way phone sync.** The phone sends its photos and videos; the server keeps a lossless original and sends back a smaller copy, so the phone holds years of footage instead of months. Folders stay: cameras and GoPros don't run apps, so copying into an Ingest folder remains a first-class way in.
- **More to build on.** Three kinds of add-on, by how much they own: *plugins* (logic only, using an app's own plugin SDK), *apps* (their own tables and pages, lightly sandboxed, and the bigger ones installable on their own too) and *integrations* (separate programs that sign in through Nilaya and exchange data with it). The SDK is MIT-licensed, so anyone can build on it under any licence, paid ones included.
- **Federation.** Paired Nilaya servers, paired only by their admins, share calendars, tasks and then photos between families and friends. It's off unless you switch it on.

The hard parts, sign-in, sharing, a family's data and imports from everywhere, are already done; Nilaya 3 opens them up for others to build on. The folder still comes first; there are just more ways to fill it.

If this story has a moral, it's that the ship of Theseus does sail. Docket's `calendar.js` became a calendar with shared roles, sync and insights, and the calendar's todos grew into a Tasks app. A hackathon photo indexer became a library you can search for "dog" across fifteen years of videos. Nilaya 3 will be the same ship again, plank by plank, and it will still have a little Docket in it.

## The apps that didn't make it

| App | Born | Died | What it was |
|---|---|---|---|
| `bg_images` | 2021-02 `69a0018` | 2023-04 `e71ae09` | Background photos for the login page; a fresh install crashed without one |
| `chat` | 2021-03 `86e8811` | Off 2025-02; removed 2026-11 `5339220` | WebSocket chat with its own database, a ding sound and chat commands |
| `desktopapps` / `stuff` | 2021-03 | 2023-02 | A single `test.py`, renamed along the way |
| `gamevault` | 2021-04 `d6a1ea1` | 2023-02 `4e9d6da` | Flappy Block, a YMCA game and multiplayer Scrabble |
| `microapps/birthday` | 2021-04 | One week later | A birthday app that never had a birthday |
| OIDC provider | 2021-05 `fd19737` | 2023-02 | "Log in with Comptech", tested on Docket |
| `socialmedia` | 2021-09 `6218399` | 2025-03 `1bac78f` | A scaffold that never grew |
| Scheduler `Habit` | 2024-03 `880d66f` | 2026-02 `f5c3341` | Reborn as the Habits app |
| Handwritten V2 API | 2024 | 2025-01, the SSD | Never committed; reborn on Django Ninja |
| Upload portal | 2026-08 `51b5da3` | 2026-11 | A public page for sending photos into the library |
| Classic UI | 2021-02 `69a0018` | 2026-11 `6187def` | Every Django-template page before the React app |

## Numbers

**Commits per year** (merges excluded, to mid-December 2026):

| Year | Commits | |
|---|---:|---|
| 2021 | 39 | ███ |
| 2022 | 3 | ▏ |
| 2023 | 5 | ▏ |
| 2024 | 4 | ▏ |
| 2025 | 19 | █ |
| 2026 | 417 | ████████████████████████████████ |

**Lines added and removed per era** (merges excluded; not counting the generated API schema and the npm lockfile):

| Era | Dates | Commits | Lines + / − |
|---|---|---:|---:|
| Beginnings | 2021-02 → 2021-07 | 33 | +10,230 / −3,163 |
| Great revamps | 2021-07 → 2022-05 | 9 | +6,117 / −5,188 |
| Quiet years | 2023-02 → 2024-05 | 9 | +4,962 / −2,878 |
| Recovery and first AI help | 2025-02 → 2025-05 | 19 | +3,611 / −719 |
| 2026 renaissance | 2026-02 → 2026-11-02 | 54 | +17,580 / −4,295 |
| Claude Code overhaul | 2026-11-04 → 11-07 | 167 | +95,739 / −64,419 |
| After going public | 2026-11-08 → 12-14 | 196 | +87,374 / −48,794 |

About 25,000 lines of handwritten churn in 2021 and 2022, then a slow drip, then a flood. The overhaul deleted more than any other era: the classic UI, chat and years of one-off scripts went out as the React app and the V2 API came in.

**Fun facts**

- **Authors:** me (one commit as "Amol Venktaraman", a typo of my own name), Claude on the web (12 commits on GitHub PRs in 2026), and my brother Bala (one README typo fix in 2021). Work done with Claude Code is committed under my name.
- **Pull requests:** two on my self-hosted Gitea in 2021, then GitHub from 2026.
- **Longest silences:** 303 days right after "Making the Program of Theseus!", 271 days after the 2025 heat map, 251 days in 2023, and 247 days in 2024. Only the last was involuntary: it's the gap where the lost 2024 work should be.
- **Busiest hour:** 22:00 to 23:00. This has always been a late-night project.
- **Most-touched files** by early November 2026: `Comptech/settings.py`, `photos/views.py`, `photos/models.py` and `templates/base.html`.

## Commit-message hall of fame

| Date | Hash | Message |
|---|---|---|
| 2021-04-03 | `d6a1ea1` | "Did all kinds of stuff, cant explain here :D" |
| 2021-05-01 | `08a7bf5` | "I wrote some code" *(it was Scrabble)* |
| 2021-05-09 | `fd19737` | "Completely Finished Calendar" *(it was not)* |
| 2021-06-12 | `72aacbc` | "¯\\\_(ツ)\_/¯" |
| 2021-07-10 | `e05d8d7` | "UWU" |
| 2021-07-14 | `4cdf182` | "Calendar Upgrade #65536" |
| 2021-07-30 | `8b709ef` | "Completely Revamp the entire codebase Part 1" *(there is no Part 2)* |
| 2022-05-01 | `41e6f89` | "Making the Program of Theseus!" |
| 2024-03-28 | `880d66f` | "Did some things" |
| 2025-02-12 | `eae3ab5` | "RECOVER BACKUP FROM DATA LOSS" |
| 2025-03-11 | `9f2f889` | "I am a foreman for LLMs - Speedran the Map app" |
| 2025-03-11 | `744ffaf` | "Added Neonatim integration…" |
| 2026-05-28 | `c0ef870` | "Phoros app sidebar updates" |
| 2026-06-28 | `4dff58a` | "Add Phash and Bluur score" |

And from the Docket archives: "Pray it work", "sdf sdfasd fdafsa dsaf s", and the immortal "E", "EE", "EEE", "EEEE".

*Sources: this repository's full history and GitHub PRs, the README through the years, my archive of old projects (the Docket repositories' git history, PikPic's file dates), and my own account of the SSD loss, the lost V2 API and the AI tools used.*
