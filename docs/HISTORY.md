# History

From a high-school homework planner to a family's self-hosted platform, 2020 to 2026. Dates are git author dates; hashes are short hashes in this repository (`git show <hash>`). The project was called Comptech until it became Nilaya in November 2026.

## Timeline

| Date | Milestone |
|---|---|
| 2020-05-12 | **[Docket](https://github.com/amolvenkataraman/Docket)**, my school scheduler for the COVID lockdowns: one calendar for deadlines split across Google Classroom and Brightspace. Deployed a week later |
| 2020-08 → 11 | Docket gains invites, school-wide events, timetables, an indoor school map, then chat, video calls and a home page (REV 1.1) |
| 2021-02-19 | **Comptech's first commit** (`69a0018`): a login page with a background image |
| 2021-03-02 | Calendar arrives with Docket's `calendar.js`, byte for byte (`16d8aeb`); school features removed the same day (`286f4e1`) |
| 2021-03 → 05 | Chat over WebSockets, Game Vault (Flappy Block, Scrabble), a countdown page, friend requests, an OpenID Connect provider |
| 2021-06-06 | First pull request: Google Calendar sync (`1c62746`), reviewed on my own Gitea server |
| 2021-07-30 | "Completely Revamp the entire codebase Part 1" (`8b709ef`). There is no Part 2 |
| 2021-09-18 | **PikPic**, a Hack the North 2021 project and the original Photos: search a folder by objects (YOLOv3), text (OCR) and faces |
| 2021-11-13 | Calendar revamp (`9ff9714`): subscriber roles, ICS calendars and the first `Todo`, the data model still in use |
| 2022-05-01 | "Making the Program of Theseus!" (`41e6f89`): the calendar's JSON API moves into `scheduler/api.py` |
| 2023-02-28 | **Photos revamp** (`bdda2e0`): timeline, photo heat map, Celery, calendar auto-sync, availability and public calendars. Game Vault and the OIDC provider are removed |
| 2023-07-21 | Photo GeoGuessr, a notifications app stub, `base_v2.html` (`acafe96`) |
| 2024-03-28 | Todo statuses, a first `Habit` model, course-schedule import (`880d66f`) |
| 2024-05-31 | Last commit before the gap (`84ce14a`). Work through late 2024, including a handwritten V2 API, stayed on the server |
| 2025-01 | **The server's SSD fails**; the late-2024 work is lost |
| 2025-02-12 | "RECOVER BACKUP FROM DATA LOSS" (`eae3ab5`) from an April 2024 backup. Chat and the social media scaffold are switched off. From here on, AI editors help (Cursor, Windsurf, Google Antigravity) |
| 2025-03-11 | "I am a foreman for LLMs - Speedran the Map app" (`9f2f889`); photos show their city |
| 2025-05-09 | Photo heat map on a materialized view (`d835929`) |
| 2026-02-04 → 05 | Shared albums (`f5c3341`), scheduled ingest and `Comptech.sh` (`0e8df87`), **YOLO object search** (`9f3873d`), five years after PikPic; replaced in December 2026 by D-FINE-N on ONNX Runtime |
| 2026-04-06 | First commits by an AI author: Claude on the web, GitHub PRs #1 and #2 (OpenStreetMap compliance) |
| 2026-05 → 09 | Photos: indexing on ingest, video object detection, better city names, stats, storage, RAW files, a justified grid, superlatives, nested albums |
| 2026-11-04 | **Claude Code overhaul, phase 1** (PR #10): security hardening from an audit, a local dev setup, no CDNs. Chat is removed |
| 2026-11-04 → 05 | Shared theme and dark mode, notifications with delivery channels, the **V2 API** on Django Ninja with per-app keys and agent guides, **Tasks**, **Habits**, **Contacts**, Places, hidden photos, ICS feeds, usage analytics, and a React interface at `/app/` |
| 2026-11-05 | PR #11 merged (`ae25cd0`): the React interface reaches parity; a 300,000-photo load test drives indexes, caching and a connection pool (timeline page 162 → 23 ms) |
| 2026-11-07 | **The React app becomes the only interface**, at `/` (`8991441`); the classic UI and its endpoints are deleted (`6187def`). Photos smart search (`9085a26`). AGPL-3.0 licence (`875be96`). The product is renamed **Nilaya** (`2e1a649`) and the repository is prepared for publication |
| 2026-11-19 | Encoded, cacheable photo URLs; read-only phone Photos keys (`3166b3e`) |
| 2026-11-20 | **placewise** (`a136d73`): place names and place search offline, as a local service |
| 2026-11-24 | Django 5.2 LTS (`823faa3`); dual licence and a Contributor License Agreement (`10b7aa0`); per-account preferences (`b1ffab4`) |
| 2026-11-24 → 12-03 | Security rounds: sign-in limits per address that can't lock the owner out, HTTPS-only cookies, admin sign-in through the app, open-redirect fixes |
| 2026-12-03 | HEIF photos from iPhones and Sony and Canon cameras (`a8acd42`) |
| 2026-12-09 | Usernames become lowercase a-z and 0-9, ready to be `username@domain` addresses (`4909657`) |
| Next | **Memex**, a modular V2, planned separately |

## Apps that didn't make it

| App | Lived | What it was |
|---|---|---|
| `bg_images` | 2021-02 → 2023-04 | Background photos for the login page; a fresh install crashed without one |
| `chat` | 2021-03 → 2026-11 | WebSocket chat with its own database; switched off in 2025 |
| `gamevault` | 2021-04 → 2023-02 | Flappy Block, a YMCA game and multiplayer Scrabble |
| `microapps/birthday` | 2021-04, one week | A birthday app that never had a birthday |
| OIDC provider | 2021-05 → 2023-02 | "Log in with Comptech", tested on Docket |
| `socialmedia` | 2021-09 → 2025-03 | A scaffold that never grew |
| Handwritten V2 API | 2024 | Lost with the SSD; reborn on Django Ninja in 2026 |
| Upload portal | 2026-08 → 2026-11 | A public page for sending photos into the library |
| Classic UI | 2021-02 → 2026-11 | Every Django-template page before the React app |

## Numbers

- 201 commits by 2026-11-05, 127 of them in 2026. November 2026 alone had more commits than 2022 to 2025 combined.
- Authors: me, Claude (12 commits on GitHub PRs in 2026) and my brother Bala (one README typo fix in 2021).
- Longest silence: 303 days, right after "Making the Program of Theseus!". Only the 2024 gap was involuntary.
- Busiest hour: 22:00 to 23:00.
- Commit-message hall of fame: "Did all kinds of stuff, cant explain here :D", "I wrote some code" (it was Scrabble), "Completely Finished Calendar" (it was not), "UWU", "Calendar Upgrade #65536". From Docket: "Pray it work" and "E", "EE", "EEE", "EEEE".

## In pictures

Each version was rendered offline from that commit's own code with the same fictional data (a made-up user, Alex Morgan, and 34 photos from one day in Sequoia National Park), at 1440 × 900 in light mode. Docket comes from its own repos, PikPic from the Hack the North code. Today's app: [SCREENSHOTS.md](SCREENSHOTS.md).

### Calendar

<table>
<tr>
<td width="50%" valign="top"><a href="history/calendar-2020-05-15-8cb2b39-docket.png"><img src="history/calendar-2020-05-15-8cb2b39-docket.png" width="420" alt="Docket, first deployable version"></a><br><sub><b>2020-05-15</b> · Docket, first deployable version: each class's assignments on their due dates</sub></td>
<td width="50%" valign="top"><a href="history/calendar-2020-11-04-47ba860-docket.png"><img src="history/calendar-2020-11-04-47ba860-docket.png" width="420" alt="Docket REV 1.1"></a><br><sub><b>2020-11-04</b> · Docket REV 1.1, the calendar code Comptech started from</sub></td>
</tr>
<tr>
<td width="50%" valign="top"><a href="history/calendar-2021-04-03-d6a1ea1.png"><img src="history/calendar-2021-04-03-d6a1ea1.png" width="420" alt="First Comptech calendar to show events"></a><br><sub><b>2021-04-03</b> · <code>d6a1ea1</code> · The first Comptech calendar to show events</sub></td>
<td width="50%" valign="top"><a href="history/calendar-2021-11-13-9ff9714.png"><img src="history/calendar-2021-11-13-9ff9714.png" width="420" alt="Complete Calendar Revamp"></a><br><sub><b>2021-11-13</b> · <code>9ff9714</code> · "Complete Calendar Revamp": the data model still in use</sub></td>
</tr>
<tr>
<td width="50%" valign="top"><a href="history/calendar-2023-07-21-acafe96.png"><img src="history/calendar-2023-07-21-acafe96.png" width="420" alt="Calendar 6.0.0 on the base_v2 shell"></a><br><sub><b>2023-07-21</b> · <code>acafe96</code> · Calendar 6.0.0 with todos on the grid</sub></td>
<td width="50%" valign="top"><a href="history/calendar-2026-11-05-e8d40f9.png"><img src="history/calendar-2026-11-05-e8d40f9.png" width="420" alt="The last classic calendar"></a><br><sub><b>2026-11-05</b> · <code>e8d40f9</code> · The last classic calendar</sub></td>
</tr>
</table>

### Home and Tasks

<table>
<tr>
<td width="50%" valign="top"><a href="history/home-2021-04-03-d6a1ea1.png"><img src="history/home-2021-04-03-d6a1ea1.png" width="420" alt="The first real home page"></a><br><sub><b>2021-04-03</b> · <code>d6a1ea1</code> · The first home page: a greeting, a giant clock and link cards</sub></td>
<td width="50%" valign="top"><a href="history/home-2024-03-28-880d66f.png"><img src="history/home-2024-03-28-880d66f.png" width="420" alt="Home on base_v2"></a><br><sub><b>2024-03-28</b> · <code>880d66f</code> · Home with Recent Events and Upcoming Todos</sub></td>
</tr>
<tr>
<td width="50%" valign="top"><a href="history/tasks-2026-11-05-a75b507.png"><img src="history/tasks-2026-11-05-a75b507.png" width="420" alt="The first standalone Tasks page"></a><br><sub><b>2026-11-05</b> · <code>a75b507</code> · The first standalone Tasks page; before this, tasks lived only in the calendar</sub></td>
<td width="50%"></td>
</tr>
</table>

### Photos

<table>
<tr>
<td width="50%" valign="top"><a href="history/photos-2021-05-31-d82ff1f.webp"><img src="history/photos-2021-05-31-d82ff1f.webp" width="420" alt="Comptech's first photo page"></a><br><sub><b>2021-05-31</b> · <code>d82ff1f</code> · The first photo page: one floating grid of thumbnails</sub></td>
<td width="50%" valign="top"><a href="history/photos-2021-09-19-htn2021-pikpic.webp"><img src="history/photos-2021-09-19-htn2021-pikpic.webp" width="420" alt="PikPic"></a><br><sub><b>2021-09</b> · PikPic at Hack the North 2021: search by object, text or face</sub></td>
</tr>
<tr>
<td width="50%" valign="top"><a href="history/photos-2023-02-28-bdda2e0.webp"><img src="history/photos-2023-02-28-bdda2e0.webp" width="420" alt="Complete revamp of Photos app"></a><br><sub><b>2023-02-28</b> · <code>bdda2e0</code> · The revamp: a day-by-day timeline with infinite scroll</sub></td>
<td width="50%" valign="top"><a href="history/photos-2023-02-28-bdda2e0-map.webp"><img src="history/photos-2023-02-28-bdda2e0-map.webp" width="420" alt="The first photo heatmap"></a><br><sub><b>2023-02-28</b> · <code>bdda2e0</code> · The first photo heat map over OpenStreetMap</sub></td>
</tr>
<tr>
<td width="50%" valign="top"><a href="history/photos-2025-03-12-5b0cb4d.webp"><img src="history/photos-2025-03-12-5b0cb4d.webp" width="420" alt="After the restore"></a><br><sub><b>2025-03-12</b> · <code>5b0cb4d</code> · After the restore: a stats bar and city tags</sub></td>
<td width="50%" valign="top"><a href="history/photos-2026-05-29-561648d.webp"><img src="history/photos-2026-05-29-561648d.webp" width="420" alt="Justify all images"></a><br><sub><b>2026-05-29</b> · <code>561648d</code> · The justified grid, with Stats and Storage</sub></td>
</tr>
<tr>
<td width="50%" valign="top"><a href="history/photos-2026-11-05-011d286.webp"><img src="history/photos-2026-11-05-011d286.webp" width="420" alt="Google Photos-style redesign"></a><br><sub><b>2026-11-05</b> · <code>011d286</code> · Google Photos-style redesign, the last classic version</sub></td>
<td width="50%"></td>
</tr>
</table>
