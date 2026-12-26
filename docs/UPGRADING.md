# Running and upgrading a server

Commands assume the layout the scripts use: the checkout in `/opt/nilaya` with its venv in `.venv`, the
configuration in `/opt/nilaya/nilaya.toml`, a Postgres database `nilaya`, nginx in front, and a tmux session
`nilaya` started by `deploy/nilaya.sh` (window 0 Daphne, 2 the Celery worker with beat inside it, 4 placewise, 5 the AI worker when a model file is installed).
Moving a v2 server to 3.0 is its own procedure: [v3/CUTOVER.md](v3/CUTOVER.md).

## Server files and settings

**`nilaya.toml`** at the top of the checkout (or wherever `NILAYA_CONFIG` points) holds every setting: the site's
addresses, paths, the database, Redis, email, placewise, photos and which apps are off. Copy
[`deploy/nilaya.example.toml`](../deploy/nilaya.example.toml), which documents every key and its default. Without
`[site] url` and `origins` the site answers only to `example.com` (every other host gets **400 Bad Request**), and
`manage.py check` warns `nilaya.W001`. A syntax error stops start-up with the file name.

- `[site] origins`: every address people open the site with, as `scheme://host` (no port, no path).
  `ALLOWED_HOSTS` is built from these plus `localhost` and `127.0.0.1`.
- `[site] trusted_proxies` (default `["127.0.0.1", "::1"]`): proxies whose `X-Real-IP` names the visitor. Set it
  only when nginx runs elsewhere, e.g. `["172.18.0.0/16"]` for nginx in Docker.
- `[site] secure_cookies` (default `true`): session and CSRF cookies are HTTPS-only. Set `false` only if people sign
  in over plain http (see [Daphne on the LAN](#daphne-on-the-lan)).
- `[apps] off`: apps and integrations switched off; `manage.py app` lists, enables, disables, installs and removes
  them ([APPS.md](APPS.md)).
- `[paths] data`: installed apps and `apps.lock`.
- `[photos] keep_photos_days`, `keep_videos_days`, `keep_raw_days` (90, 30, 30): how long a file stays in a
  library's Ingest folder once the library holds the same bytes. Each library's owner can set its own
  (Photos › Libraries).
- `[photos] keep_trash_days` (30): how long a deleted photo or screenshot stays in Photos › Trash. Then a daily job
  (beat `photos-trash`, 04:15) deletes it for good, with its original and RAW. Its files take up disk space until then.
- Phones signed in to the Photos app, now or before, can set hearts, write captions (in libraries their person owns or
  edits), and put photos in Trash and restore them. Nothing else on their key changed: they can't delete for good.

A new server: `manage.py init` copies the example to `nilaya.toml` (or `NILAYA_CONFIG`) when there's none, and makes
the secrets folder with `secret.txt`, `salt.txt` and `totp_key.txt` (`--db-password`: `db_password.txt` too). It
never replaces a file that's there, and nothing runs it on start, so a server moved from another install keeps its
own. Then edit the config, `manage.py migrate` and `manage.py createsuperuser`.

**Secrets** are files in `[paths] secrets`, never in the TOML. Keep them `chmod 600`:

| File | What |
|---|---|
| `secret.txt` | Django secret key (required) |
| `salt.txt` | Photo URL signing secret (required); the same value goes in both `secure_link_secret` lines in nginx |
| `totp_key.txt` | Encrypts two-step sign-in secrets |
| `db_password.txt` | Postgres password |
| `email_password.txt` | SMTP password, if notifications go by email (`[email]`). With `[site] online = false`, email goes only to a mail server on this machine or the LAN |
| `photos_locate.json` | Optional: one-click spots for the location tool |

### `photos_locate.json`

```json
{"presets": [{"label": "Home", "lat": 0.0, "lng": 0.0}],
 "focus":   [{"label": "City", "lat": 0.0, "lng": 0.0, "zoom": 15}]}
```

### placewise data packs

Place names and place search come from placewise, which runs offline (`--offline`) and never downloads anything itself. As the user that runs `deploy/nilaya.sh`, install the packs once (data 2026.12.1: one `.pw` file per pack, about 260 MB on disk; the service uses about 600 MB of RAM with all of them, more as its answer cache fills; `deploy/placewise.sh` starts it afresh after 15 quiet minutes, back to about 85 MB). Nilaya asks placewise for English names only.

```bash
placewise data install world usa can ind usa-parks can-parks world-notable world-parks world-postal world-towns world-water
placewise data status
curl -s http://127.0.0.1:8770/v1/health    # once the service runs
```

`placewise data update` fetches newer packs when you choose; restart window 4 afterwards. Set `[placewise] url` in nilaya.toml if the service runs elsewhere.

**Moving from placewise 0.1 to 0.3** (Nilaya after 3.0.0): `pip install -r server/requirements.txt` brings 0.3, which
needs data 2026.12 or newer. Run the same `placewise data install` line again (the pack names are unchanged), restart
window 4 and the app, then `placewise data prune` removes the 2026.11.1 folders. A few photos' place names change
(English spellings such as Montreal and Quebec, India's cities from a new source, park labels): run Photos'
maintenance job "photo places" with Preview first to see them, then without it to apply them.

### nginx

[`deploy/nginx.conf`](../deploy/nginx.conf) is a template; its header lists what to replace (host name, certificate
paths, the salt, and the folders from `[paths]`). `manage.py app nginx` prints the rules for apps that are off. Once
HTTPS works everywhere, you can add HSTS; browsers remember it.

Uploads from the web app (files dragged onto Photos) need the template's `/api/v3/photos/libraries/<id>/upload`
location: it allows 1 GB per file and streams it to Daphne. Without it, the server's general `client_max_body_size`
applies.

### Daphne on the LAN

Daphne listens on `127.0.0.1:8000`, so Django is reachable only through nginx. To also open `http://<server>:8000`
from the LAN, change window 0's command in `deploy/nilaya.sh` from `make` to `make DAPHNE_BIND=0.0.0.0`, and set
`[site] secure_cookies = false`, or sign-in won't stick over plain http.

### Postgres

Postgres 14 or newer (Django 5.2). Recommended: turn off query JIT, which can spend longer compiling small queries than running them:

```bash
psql -h 127.0.0.1 -U postgres -c "ALTER SYSTEM SET jit = off;" -c "SELECT pg_reload_conf();"
```

Recommended hardening: let the app connect as a role that owns only its database, not as the `postgres` superuser:

```bash
psql -h 127.0.0.1 -U postgres <<'SQL'
CREATE ROLE nilaya LOGIN PASSWORD 'choose-a-long-random-password';
ALTER DATABASE nilaya OWNER TO nilaya;
\c nilaya
ALTER SCHEMA public OWNER TO nilaya;
DO $$DECLARE r record; BEGIN
  FOR r IN SELECT format('ALTER %s public.%I OWNER TO nilaya',
                         CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END, c.relname) AS q
           FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm')
  LOOP EXECUTE r.q; END LOOP;
END$$;
SQL
```

Then put the password in `db_password.txt` in the secrets folder, set `user = "nilaya"` under `[database]` in nilaya.toml and restart. Keep `postgres` for backups and admin.

## Upgrading

1. **Back up and note the commit.**
   ```bash
   cd /opt/nilaya
   pg_dump -h 127.0.0.1 -U postgres -Fc -f ~/nilaya-backup-$(date +%F).dump nilaya
   git rev-parse HEAD > ~/nilaya-previous-commit
   ```
2. **See what changed for the server**, and plan any [one-time steps](#one-time-steps) newer than your version:
   ```bash
   git fetch
   git diff --stat HEAD origin/master -- deploy requirements.txt 'server/*/migrations/*' 'server/apps/*/app.toml'
   ```
3. **Optional: rehearse the migrations on a copy.** The new code goes into a separate git worktree with its own
   config, so the running app and the live database aren't touched:
   ```bash
   createdb -h 127.0.0.1 -U postgres nilaya_rehearsal
   pg_dump -h 127.0.0.1 -U postgres nilaya | psql -h 127.0.0.1 -U postgres -q nilaya_rehearsal
   git worktree add ~/nilaya-rehearsal origin/master
   sed 's/^name = "nilaya"/name = "nilaya_rehearsal"/' nilaya.toml > ~/nilaya-rehearsal/nilaya.toml   # check the result
   .venv/bin/pip install -r ~/nilaya-rehearsal/requirements.txt
   (cd ~/nilaya-rehearsal/server && /opt/nilaya/.venv/bin/python manage.py migrate)
   dropdb -h 127.0.0.1 -U postgres nilaya_rehearsal && git worktree remove --force ~/nilaya-rehearsal
   ```
4. **Build the web app** at the new commit (Node 20.19+, 22 recommended): `frontend/build.sh` builds into
   `frontend/dist/`. Build it on the server, or on your computer and copy `frontend/dist/` over.
5. **Stop the app**, so no sync or ingest runs mid-migration: `tmux kill-session -t nilaya`.
6. **Get the code, packages and migrations.**
   ```bash
   git checkout master && git pull
   .venv/bin/pip install -r requirements.txt
   cd server
   ../.venv/bin/python manage.py check          # must not show nilaya.W001
   ../.venv/bin/python manage.py app check      # every manifest good, installed apps match apps.lock
   ../.venv/bin/python manage.py migrate
   ```
7. **Collect static files** (the web app's build and installed apps' web files): `make cs`. Every page needs the
   build, and it must come from the same commit as the server.
8. **nginx**, if `deploy/nginx.conf` changed: copy the changed blocks into your live config (keep your host names,
   certificate paths and salt), then `sudo nginx -t && sudo systemctl reload nginx`.
9. **Start everything.**
   ```bash
   NILAYA_DIR=/opt/nilaya /opt/nilaya/deploy/nilaya.sh
   tmux attach -t nilaya           # window 0: "Listening on TCP address 127.0.0.1:8000"
   ```
10. **Check it.** Sign in and open every app; photos show thumbnails and open originals; Notifications › Send test
    arrives; a request with an existing API key answers JSON; beat's log shows reminder tasks within a minute.
    Watch Daphne's window and nginx's error log for errors.

**Web app only:** build and `make cs` (steps 4 and 7); no restart.

**Rolling back:** stop the app, check out the commit in `~/nilaya-previous-commit`, `pip install -r
requirements.txt`, rebuild the web app at that commit, `make cs`, start. If migrations ran, reverse them first
(`python manage.py migrate <app> <previous migration>`) or restore the backup, which loses anything created since:

```bash
psql -h 127.0.0.1 -U postgres -c 'DROP DATABASE nilaya' -c 'CREATE DATABASE nilaya'
pg_restore -h 127.0.0.1 -U postgres -d nilaya ~/nilaya-backup-<date>.dump
```

## One-time steps

Do the ones newer than the version you run, oldest first, as part of the routine above.

### 3.0.0: from v2

Not an upgrade in place: 3.0 is a new checkout with a new database, and a copy script brings the data over. Follow
[v3/CUTOVER.md](v3/CUTOVER.md). The one-time steps for v2 servers are in the `v2-final` tag's copy of this page.

### After 3.0.0: Live Photos, Trash, hearts and captions

- **End the old `nilaya` tmux session** before starting the new `deploy/nilaya.sh`: with both running there are two
  beats, and every scheduled job runs twice.
- Then once, from `server/`, after the migrations. None of them changes an original, and all can be run again:
  - `manage.py screenshot_thumbnails`: finds the monitors in captures of several that were imported before Nilaya
    looked for them, and makes whole again the small screenshots an earlier version split into "monitors".
  - `manage.py join_live_photos`: joins the Live Photos already in a library with their clips.
  - `manage.py fix_video_times --dry-run`, then without it: videos dated in UTC get the clock time of their place.
