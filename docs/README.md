# Documentation

The project overview is in the [main README](../README.md).

| Doc | What's in it |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the pieces fit: the platform and the apps, the folders, the stack, the API, performance, quirks that stay |
| [APPS.md](APPS.md) | Picking your apps: switching apps and integrations on and off, app manifests, `register(ctx)`, installing apps you write |
| [UPGRADING.md](UPGRADING.md) | Running a server: `nilaya.toml` and secrets, placewise, nginx, Postgres, the upgrade routine, one-time steps by version |
| [v3/CUTOVER.md](v3/CUTOVER.md) | Moving a v2 server to 3.0: rehearsals, the switch, the way back |
| [v3/DATA_MODEL.md](v3/DATA_MODEL.md) | The 3.0 data model's rules, and every v2 table and field with its 3.0 name (what the copy script follows) |
| [v3/CLEANUP.md](v3/CLEANUP.md) | The 3.0 cleanup checklist: duplicated or misplaced code, the bugs it caused, and where each piece lives now |
| [calendar/DATA_MODEL.md](calendar/DATA_MODEL.md) | Calendar models: `Calendar`, `Member`, `Invite`, `Category`, `Event` and its reminders and attendees, `Settings` |
| [calendar/ETL_PIPELINES.md](calendar/ETL_PIPELINES.md) | Calendar sync from iCalendar links, Google and UWaterloo WCMS: when it runs, the window, how source events map onto events |
| [calendar/KINDS.md](calendar/KINDS.md) | Own, subscribed and generated calendars, what a synced event lets you change, generated-calendar providers |
| [tasks/DATA_MODEL.md](tasks/DATA_MODEL.md) | Tasks models: `Project`, `Member`, `Bucket`, `Label`, `Task`, `Reminder`, `Comment`, `Relation`, `SavedView`, `Settings` |
| [photos/DATA_MODEL.md](photos/DATA_MODEL.md) | Photos models: `Library`, `Photo`, `Album`, faces and people, screenshots, the two materialized views, files on disk |
| [photos/ETL_PIPELINES.md](photos/ETL_PIPELINES.md) | Photo ingest (dates, names, RAW files, screenshots) and AI indexing (duplicates, blur, object tags, faces), workers, maintenance |
| [photos/OBJECT_DETECTION_COMPARISON.md](photos/OBJECT_DETECTION_COMPARISON.md) | December 2026: the measured switch from YOLO11n Objects365 to D-FINE-N COCO (tags lost and kept, speed, licences) |
| [UPGRADE-object-detection.md](UPGRADE-object-detection.md) | A v2 one-time step (in v2-final): moving a v2 server to the new object detection |
| [users/TWO_STEP_SIGN_IN.md](users/TWO_STEP_SIGN_IN.md) | Two-step sign-in (TOTP): how it works, security choices, the API phones use |
| [CHARTS.md](CHARTS.md) | The web app's chart kit: which chart for which data, the palette and why |
| [SCREENSHOTS.md](SCREENSHOTS.md) | The current app |
| [HISTORY.md](HISTORY.md) | The history of the project, 2020 to 2026, with commit hashes |
| [SCREENSHOTS-HISTORY.md](SCREENSHOTS-HISTORY.md) | Screenshots of every major version, 2020 to today |
| [../examples/bookmarks](../examples/bookmarks) | The example app (MIT): a complete installable app, server and web halves |
| [../localdev/README.md](../localdev/README.md) | The local test instance and how it differs from a server |
| [../frontend/README.md](../frontend/README.md) | The React app: layout, development, build and deploy |
| [../frontend/AGENTS.md](../frontend/AGENTS.md) | Conventions for changing the React app |
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | The CLA, issues, pull requests and checks |

On a running server: the API reference at `/api/v3/docs`, and each app's guide at `/api/v3/<app>/guide.md`.
