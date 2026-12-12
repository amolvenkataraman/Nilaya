# Running and upgrading a server

Commands assume the layout the scripts use: code in `/opt/Comptech`, venv `/opt/Comptech/CT_env`, Postgres database `Comptech`, nginx in front, and a tmux session `Comptech` started by `Comptech.sh` (window 0 Daphne, 2 Celery worker, 3 Celery beat, 4 placewise).

## Server files and settings

Untracked files in `Comptech/` (or the folder in `COMPTECH_SECRETS_DIR`):

| File | What |
|---|---|
| `secret.txt` | Django secret key (required) |
| `salt.txt` | Photo URL signing secret (required); the same value goes in both `secure_link_secret` lines in nginx |
| `db_password.txt` | Postgres password |
| `email_password.txt` | SMTP password, if notifications go by email (`EMAIL_HOST`, `EMAIL_HOST_USER` in settings). With `ONLINE_MODE` off, email goes only to a mail server on this machine or the LAN |
| `site.json` | Site settings (below). Required |
| `photos_locate.json` | Optional: one-click spots for the location tool |

### `site.json`

Without it the site answers only to `example.com` (every other host gets **400 Bad Request**), and `manage.py check` warns `mainsite.W001`.

```json
{
  "site_url": "https://app.example.com",
  "csrf_trusted_origins": ["https://app.example.com", "http://192.168.50.10", "https://192.168.50.10"],
  "internal_ips": ["127.0.0.1", "192.168.50.10"],
  "default_from_email": "Nilaya <noreply@example.com>"
}
```

- `site_url`: used for links in notifications and feeds.
- `csrf_trusted_origins`: every address people open the site with, as `scheme://host` (no port, no path). `ALLOWED_HOSTS` is built from these plus `localhost` and `127.0.0.1`.
- `trusted_proxies` (default `["127.0.0.1", "::1"]`): proxies whose `X-Real-IP` names the visitor. Set it only when nginx runs elsewhere, e.g. `["172.18.0.0/16"]` for nginx in Docker; otherwise every visitor shares the proxy's address in the sign-in limits.
- `secure_cookies` (default `true`): session and CSRF cookies are HTTPS-only. Set `false` only if people sign in over plain http (see [Daphne on the LAN](#daphne-on-the-lan)).
- Every key is optional. A JSON syntax error stops start-up with the file name. Keep the file `chmod 600`.

### `photos_locate.json`

```json
{"presets": [{"label": "Home", "lat": 0.0, "lng": 0.0}],
 "focus":   [{"label": "City", "lat": 0.0, "lng": 0.0, "zoom": 15}]}
```

### placewise data packs

Place names and place search come from placewise, which runs offline (`--offline`) and never downloads anything itself. As the user that runs `Comptech.sh`, install the packs once (about 250 MB to download, 650 MB on disk; the service uses about 2 GB of RAM):

```bash
placewise data install world usa can ind usa-parks can-parks world-notable world-parks world-postal world-towns world-water
placewise data status
curl -s http://127.0.0.1:8770/v1/health    # once the service runs
```

`placewise data update` fetches newer packs when you choose; restart window 4 afterwards. Set `PLACEWISE_URL` if the service runs elsewhere.

### nginx

[`nginx.conf`](../nginx.conf) is a template; its header lists what to replace (host name, certificate paths, the salt, and the folders from `Comptech/settings.py`). Once HTTPS works everywhere, you can add HSTS; browsers remember it.

### Daphne on the LAN

Daphne listens on `127.0.0.1:8000`, so Django is reachable only through nginx. To also open `http://<server>:8000` from the LAN, change window 0's command in `Comptech.sh` from `make` to `make DAPHNE_BIND=0.0.0.0`, and set `"secure_cookies": false`, or sign-in won't stick over plain http.

### Postgres

Postgres 14 or newer (Django 5.2). Recommended: turn off query JIT, which can spend longer compiling small queries than running them:

```bash
psql -h 127.0.0.1 -U postgres -c "ALTER SYSTEM SET jit = off;" -c "SELECT pg_reload_conf();"
```

Recommended hardening: let the app connect as a role that owns only its database, not as the `postgres` superuser:

```bash
psql -h 127.0.0.1 -U postgres <<'SQL'
CREATE ROLE comptech LOGIN PASSWORD 'choose-a-long-random-password';
ALTER DATABASE "Comptech" OWNER TO comptech;
\c Comptech
ALTER SCHEMA public OWNER TO comptech;
DO $$DECLARE r record; BEGIN
  FOR r IN SELECT format('ALTER %s public.%I OWNER TO comptech',
                         CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END, c.relname) AS q
           FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm')
  LOOP EXECUTE r.q; END LOOP;
END$$;
SQL
```

Then put the password in `Comptech/db_password.txt`, change `'USER': 'postgres'` to `'comptech'` in `DATABASES` (`Comptech/settings.py`) and restart. Keep `postgres` for backups and admin.

## Upgrading

1. **Back up and note the commit.**
   ```bash
   cd /opt/Comptech
   pg_dump -h 127.0.0.1 -U postgres Comptech > ~/comptech-backup-$(date +%F).sql
   git rev-parse HEAD > ~/comptech-previous-commit
   ```
2. **See what changed for the server**, and plan any [one-time steps](#one-time-steps) newer than your version:
   ```bash
   git fetch
   git diff --stat HEAD origin/master -- nginx.conf requirements.txt Comptech.sh '*/migrations/*'
   ```
3. **Optional: rehearse the migrations on a copy.** The new code goes into a separate git worktree, so the running app and the live database aren't touched:
   ```bash
   createdb -h 127.0.0.1 -U postgres Comptech_rehearsal
   pg_dump -h 127.0.0.1 -U postgres Comptech | psql -h 127.0.0.1 -U postgres -q Comptech_rehearsal
   git worktree add ~/comptech-rehearsal origin/master
   source CT_env/bin/activate && pip install -r ~/comptech-rehearsal/requirements.txt
   (cd ~/comptech-rehearsal && COMPTECH_SECRETS_DIR=/opt/Comptech/Comptech COMPTECH_DB_NAME=Comptech_rehearsal python manage.py migrate)
   dropdb -h 127.0.0.1 -U postgres Comptech_rehearsal && git worktree remove --force ~/comptech-rehearsal
   ```
4. **Build the web app** on your computer at the new commit (Node 20.19+, 22 recommended): `frontend/build.sh`.
5. **Stop the app**, so no sync or ingest runs mid-migration: `tmux kill-session -t Comptech`.
6. **Get the code, packages and migrations.**
   ```bash
   git checkout master && git pull
   source CT_env/bin/activate
   pip install -r requirements.txt
   python manage.py check          # must not show mainsite.W001
   python manage.py migrate
   ```
7. **Copy the web app and collect static files.** Every page needs the build, and it must come from the same commit as the server.
   ```bash
   rsync -av --delete static_files/static/app/ server:/opt/Comptech/static_files/static/app/   # from your computer
   make cs                                                                                     # on the server
   ```
8. **nginx**, if `nginx.conf` changed: copy the changed blocks into your live config (keep your host names, certificate paths and salt), then `sudo nginx -t && sudo systemctl reload nginx`.
9. **Start everything.**
   ```bash
   /opt/Comptech/Comptech.sh
   tmux attach -t Comptech         # window 0: "Listening on TCP address 127.0.0.1:8000"
   ```
10. **Check it.** Sign in and open every app; photos show thumbnails and open originals; Notifications › Send test arrives; a request with an existing API key answers JSON; Celery beat's log shows reminder tasks within a minute. Watch Daphne's window and nginx's error log for errors.

**Web app only:** build, copy and `make cs` (steps 4 and 7); no restart.

**Rolling back:** stop the app, check out the commit in `~/comptech-previous-commit`, `pip install -r requirements.txt`, rebuild and copy the app at that commit, `make cs`, start. If migrations ran, reverse them first (`python manage.py migrate <app> <previous migration>`) or restore the backup, which loses anything created since:

```bash
psql -h 127.0.0.1 -U postgres -c 'DROP DATABASE "Comptech"' -c 'CREATE DATABASE "Comptech"'
psql -h 127.0.0.1 -U postgres Comptech < ~/comptech-backup-<date>.sql
```

## One-time steps

Do the ones newer than the version you run, oldest first, as part of the routine above.

### 2026-11-19: encoded photo URLs

Signed photo URLs are percent-encoded (file names with spaces, `#`, `?`, `%` or accents now load) and thumbnails carry `?v=N`, so they're served `immutable`. Phone Photos keys become read-only (`apikeys.0003`).

- **Update nginx before the new code goes live**: copy the `location /private/`, `/photo_cdn/`, `/secure_privmedia/` and `/secure_photocdn/` blocks from `nginx.conf`, keeping your `secure_link_secret` and `alias` paths. The new blocks also serve the old URLs.
- Rollback: `python manage.py migrate apikeys 0002 && python manage.py migrate photos 0032`; the nginx blocks can stay.

### 2026-11-20: placewise

placewise replaces `reverse_geocode` and the Nominatim search, so the server no longer makes outbound place lookups.

- Install the [data packs](#placewise-data-packs). `pip uninstall -y reverse_geocode` is optional.
- `Comptech.sh` starts the service in window 4. The first lookups after a start take a few seconds while its indexes load.
- After the restart, rename the library's places: Settings › Maintenance › Name photo places, with "Preview only" first. New photos are named on ingest.
- Rollback: the previous commit and `pip install reverse_geocode`; `location_admin1` stays unused.

### 2026-11-24: Django 5.2

Needs Postgres 14 or newer. Check with `psql -h 127.0.0.1 -U postgres -c 'SHOW server_version;'`.

### 2026-12-03: HTTPS-only cookies

Session and CSRF cookies are HTTPS-only, and Django reads `X-Forwarded-Proto` from nginx. Make sure your live config has `proxy_set_header X-Forwarded-Proto $scheme;` in `location /` (as the template does). If people sign in over plain http, set `"secure_cookies": false` in `site.json`. If nginx runs on another machine or in Docker, set `trusted_proxies`.

### 2026-12-09: lowercase usernames

`users.0007` lowercases usernames (a-z and 0-9 only) and prints any it couldn't fix. Rename those in the admin: a username whose lowercase belongs to someone else can't sign in until it's renamed.
