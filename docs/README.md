# Documentation

The project overview is in the [main README](../README.md).

| Doc | What's in it |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the pieces fit, the Django apps, the stack, the API, performance and naming quirks |
| [UPGRADING.md](UPGRADING.md) | Server files and settings, the upgrade routine, one-time steps by version |
| [APPS.md](APPS.md) | Picking your apps: switching apps and integrations on and off (`manage.py app`, [apps] in nilaya.toml, app manifests) |
| [CHARTS.md](CHARTS.md) | The web app's chart kit: which chart for which data, the palette and why |
| [calendar/DATA_MODEL.md](calendar/DATA_MODEL.md) | Calendar models (`Calendar`, `Subscriber`, `Event`, `Todo`, `Invite`) |
| [calendar/ETL_PIPELINES.md](calendar/ETL_PIPELINES.md) | ICS, Google and UWaterloo sync, and the auto-sync task |
| [calendar/KINDS.md](calendar/KINDS.md) | Own, subscribed and generated calendars, and what a synced event lets you change |
| [photos/DATA_MODEL.md](photos/DATA_MODEL.md) | Photos models (`Album`, `Photo`, `ShareAlbum`) and materialized views |
| [photos/ETL_PIPELINES.md](photos/ETL_PIPELINES.md) | The ingest pipeline, object detection and the ingest task |
| [users/TWO_STEP_SIGN_IN.md](users/TWO_STEP_SIGN_IN.md) | Two-step sign-in (TOTP): how it works, security choices, the API phones use |
| [SCREENSHOTS.md](SCREENSHOTS.md) | The current app |
| [HISTORY.md](HISTORY.md) | The history of the project, 2020 to 2026, with commit hashes |
| [SCREENSHOTS-HISTORY.md](SCREENSHOTS-HISTORY.md) | Screenshots of every major version, 2020 to today |
| [../localdev/README.md](../localdev/README.md) | Local setup and how it differs from the server |
| [../frontend/README.md](../frontend/README.md) | The React app: layout, development, build and deploy |
| [../frontend/AGENTS.md](../frontend/AGENTS.md) | Conventions for changing the React app |
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | The CLA, issues, pull requests and checks |

On a running server: the API reference at `/api/v2/docs`, and each app's guide at `/api/v2/<app>/guide.md`.
