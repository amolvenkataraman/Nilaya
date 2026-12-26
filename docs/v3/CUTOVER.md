# Moving a server from v2 to 3.0

v2 keeps running until the moment of the switch, and its database is only ever **read**: the copy goes into a new
database. Going back is stopping 3.0 and starting v2 again, until you decide to retire the old database.

| | v2 (v2-final) | 3.0 |
|---|---|---|
| Checkout | v2's checkout | `/opt/nilaya` (a new checkout, side by side) |
| Settings | `site.json`, `apps.json` and settings.py in v2's settings package | `nilaya.toml` (deploy/nilaya.example.toml) |
| Secrets | the `*.txt` files in v2's settings package | `[paths] secrets` folder, same files |
| Database | v2's | a new one, e.g. `nilaya` |
| API | `/api/v2` | `/api/v3` (the phone app needs its 3.0 update, which works with both) |
| Start | v2's start script | `deploy/nilaya.sh` |

## Before the day: two clean rehearsals

A rehearsal is the whole copy on a real copy of the data, away from the live server. Done when two in a row are
clean (every line of the report matches and every check passes).

1. On the server: `pg_dump -Fc -f v2.dump <v2 database>` (read-only for v2). Copy `v2.dump` to the rehearsal machine.
2. On the rehearsal machine, a Postgres you can throw away (a userspace one is fine): restore it as `v2copy`,
   and create an empty `nilaya` database.
3. A scratch 3.0 checkout with a `nilaya.toml` pointing `[database]` at `nilaya`, `[paths] secrets` at a copy
   of the v2 secrets (the same `secret.txt` and `salt.txt`: signed photo links depend on the salt).
4. `python manage.py migrate`
5. `python manage.py port_from_v2 "postgres://user@host/v2copy" --dry-run --report rehearsal.md`, then without
   `--dry-run`. It refuses a database that already has accounts, and a v2 that isn't at v2-final.
6. Read `rehearsal.md`: every table's v2 and 3.0 counts, rows deliberately not copied (friends lists), and the
   checks: photo files, hashes and times; passwords, two-step secrets, keys, devices and feed links; references
   between apps; repeating events; open tasks per project; each person's totals. Any mismatch rolled everything
   back; fix and repeat.
7. Start it (`deploy/nilaya.sh` with `NILAYA_DIR` at the scratch checkout, on other ports) and click through:
   every app, a photo and a video, a shared album link, a calendar feed URL in a calendar app, signing in with
   two-step, an API key.

## The switch

Allow an hour. Tell people beforehand; uploads and edits made during it would be lost.

1. **3.0 ready next to v2** (can be done days before): checkout in `/opt/nilaya`, `.venv` with
   `requirements.txt`, the frontend built (`frontend/build.sh`), `nilaya.toml` written from `site.json`
   (`site_url` → `[site] url`, `csrf_trusted_origins` → `origins`, `internal_ips`, `trusted_proxies`,
   `secure_cookies`, `default_from_email` → `[email] from`) and from settings.py's paths and database, the
   secrets copied into `[paths] secrets` (`chmod 600`). Apps switched off in v2's `apps.json` go into
   `[apps] off`; don't copy apps.json (3.0 refuses to start while one sits in its secrets folder and nilaya.toml
   has no `[apps]`). The empty `nilaya` database
   created and migrated: `python manage.py migrate`. `python manage.py app check` and `python manage.py check
   --deploy` clean.
2. **Stop v2**: `tmux kill-session -t <v2 session>` (Daphne, the Celery worker and beat stop with it). Check
   nothing of v2's still runs: `pgrep -af "daphne|celery"`.
3. **Back up**: `pg_dump -Fc -f /backup/v2-final-$(date +%F).dump <v2 database>`, and keep it.
4. **Copy**: `cd /opt/nilaya/server && ../.venv/bin/python manage.py port_from_v2 "postgres://…/<v2 database>"
   --report /backup/cutover-report.md`. A mismatch rolls back and nothing is kept: read the report, stop here,
   start v2 again (step 8's way back) and fix it in a rehearsal.
5. **nginx**: install `deploy/nginx.conf` (same `secure_link_secret` as v2's, from `salt.txt`; same photo,
   private, static and media paths), `nginx -t`, reload. `python manage.py app nginx` prints the rules for apps
   that are off.
6. **Start 3.0**: first clear the jobs v2 left in the AI queue. Both versions use the same Redis database, and
   3.0's AI worker would log each one as an unregistered task: `cd /opt/nilaya/server && ../.venv/bin/celery -A
   nilaya purge -f -Q ai`. Then `NILAYA_DIR=/opt/nilaya deploy/nilaya.sh`. Beat's schedule is written fresh from the settings at start (periodic tasks
   made by hand in v2's admin aren't copied: their task names changed; recreate any you need); the worker
   listens on the `nilaya` queue, and the AI worker on `ai`.
7. **Check**: sign in; open each app; open a photo and a video (signed links unchanged), a shared album link,
   a calendar feed in a calendar app; an API key; notifications arrive (a test reminder). `python manage.py app
   list`. Watch the worker's window (beat runs inside it) for errors for a few minutes.
8. **The way back**, if something is wrong: `tmux kill-session -t nilaya`, put v2's nginx config back and reload,
   start v2 with its start script. v2's database was never written to, so nothing is lost but what was done in 3.0
   since the switch.

## After

- Keep v2's checkout, the v2 database and the backup until you're sure; then drop the v2 database to retire
  the way back.
- Update the phone app before the switch: an older build can't sign in or load photos on 3.0. The update works with both servers, so it can go on phones days ahead. It asks each server once which API it speaks (an unsigned `GET /api/v3/me`: 401 on 3.0, 404 before) and uses `/api/v3` or `/api/v2`, and it reads a video's length as `duration_s` or, from an older server, `length`. Every other endpoint and field it uses is unchanged (checked against the 3.0 schema). A phone that had the app open during the switch picks up the new API when the app restarts.
- Calendar subscriptions and feed links keep working (same tokens). API keys keep working (same keys).
