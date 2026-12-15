# Contributing to Nilaya

Outside contributions are welcome, and a PR can be quite literally anything: a bug fix, a mobile app, a new photo ingest method, or a whole new app. What matters is that it follows the [build philosophy](https://amolven.com/build-philosophy) and the rules of this repo, below.

## Contributor License Agreement (CLA)

**You must sign the Contributor License Agreement before your pull request can be merged.** You can open a PR before you sign, but it won't be merged until the CLA is signed.

Nilaya is dual-licensed (AGPL-3.0 or a commercial licence, see [Licence](README.md#licence)). The CLA lets contributions be included in both.

**Major contributors may get a share of commercial licence sales.** The CLA isn't a way to take your work for free. Details are agreed with each contributor individually, and other laws (employment contracts, tax and payment rules) may limit what's possible, so nothing here promises a specific amount, and the CLA itself gives no right to a share.

To get the CLA, contact the owner: open an issue titled "Contributor agreement" in the [GitHub repository](https://github.com/amolvenkataraman/Nilaya/issues).

<!-- TODO(owner): add a preferred contact method for getting and signing the CLA (GitHub Discussions is off for this repo). -->

## Issues

- **Bugs:** open an issue with what you did, what you expected and what happened instead. Include the app (Calendar, Photos, …), your browser or device, and any error from the browser console or the server log.
- **Ideas and anything big:** open an issue first so we can agree on the approach before you write the code. Read [What it stands for](README.md#what-it-stands-for) and [Is it for you?](README.md#is-it-for-you) first; some things are left out on purpose.
- **Security problems:** don't put the details in a public issue. Open an issue asking for a private way to report it, without the details.

## Pull requests

1. Fork the repo and make a branch from `master`.
2. Set up a local copy (SQLite, no Redis, no nginx, dummy data) as described in [localdev/README.md](localdev/README.md):

   ```bash
   localdev/setup.sh [--photos]
   frontend/build.sh
   localdev/run.sh                   # http://127.0.0.1:8000  (login: amol / localdev)
   ```

3. Make your change. A new app starts from [examples/bookmarks](examples/bookmarks) and [docs/APPS.md](docs/APPS.md) (manifests, `register(ctx)`, the SDK). For the React app, follow [frontend/AGENTS.md](frontend/AGENTS.md) (styling, shared components, file layout) and [frontend/README.md](frontend/README.md) (hot-reloading dev server).
4. Run the checks below, and fix anything they report.
5. Open the PR. Say what it changes and why, how you tested it, and include before and after screenshots for visible changes (`localdev/screens.py` takes light, dark, desktop and phone shots).

Keep a PR to one change. Several small PRs are easier to review than one large one.

### Checks

Backend tests, from the repo root (they use the local test instance's settings, `localdev/nilaya.dev.toml`):

```bash
make test
```

Frontend, in `frontend/` (typecheck, Biome lint and format check, tests):

```bash
npm ci
npm run check
```

If you change an API schema or an app manifest (`app.toml`), regenerate the frontend's API types and app manifest with `make api-types`; `npm run check` fails while they're out of date.

`.venv/bin/python localdev/smoke.py` signs in and checks every route against a running local copy, which is a quick way to catch a broken page.

### Tests

Add tests for what your change does, and keep them small: cover the cases nothing else covers, and don't duplicate an existing test. Frontend tests cover pure logic only.

## Ground rules

- **No CDNs.** The app bundles its dependencies from npm, pinned in `frontend/package-lock.json`.
- **No new outbound network calls** that ignore `ONLINE_MODE` (`[site] online` in `nilaya.toml`). With it off, the server only talks to the LAN.
- **Never commit secrets** or site-specific values. They live in untracked files: `nilaya.toml` and the `[paths] secrets` folder.
- **Apps don't import each other**, and the platform imports no app: cross-app work goes through services, signals and integrations ([docs/APPS.md](docs/APPS.md)). A test (`server/nilaya/tests/test_boundaries.py`) checks it.
- **Speed matters.** Keep requests few and queries indexed; the production photo library has 80,000 to 100,000 photos, and search is load-tested at 300,000.
- **Don't drop information.** A redesigned page keeps every field and detail the current one shows.
- **AI-written code is fine** as long as a human has read, understood and tested every line before opening the PR. That's the same standard this repo holds itself to (see [How AI was (and wasn't) used](README.md#how-ai-was-and-wasnt-used)).
