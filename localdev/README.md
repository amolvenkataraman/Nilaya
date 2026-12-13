# Local testing

A self-contained copy of the app (code name Comptech) that runs on this machine with **SQLite,
no Redis, no nginx and no Celery worker**, filled with dummy data. Nothing
here is used on the server.

```bash
localdev/setup.sh            # venv (.venv), secrets, SQLite DB, dummy users/calendars/todos/places
localdev/setup.sh --photos   # ... plus photos from localdev/data/sources/{Phone,Camera}
frontend/build.sh            # builds the app into static_files/static/app/ (Node 20.19+)
localdev/run.sh              # http://127.0.0.1:8000   (login: amol / localdev; also alex, sam)
.venv/bin/python localdev/smoke.py   # signs in, checks every route, redirect, public page and signed file URL
.venv/bin/python localdev/screens.py /calendar /login   # screenshots, light + dark, desktop + phone
```

For `--photos`, put (or symlink) any folders of photos and videos at `localdev/data/sources/Phone` and `localdev/data/sources/Camera`, or point `LOCALDEV_PHONE_PHOTOS` / `LOCALDEV_CAMERA_PHOTOS` at them. They are hardlinked, never copied or modified.

Reseed from scratch: `DJANGO_SETTINGS_MODULE=Comptech.settings_local .venv/bin/python manage.py seed_local --fresh [--photos] [--limit 100]`

## What's different from the server

| Server | Local (`Comptech/settings_local.py`) |
|---|---|
| Postgres | SQLite (`localdev/data/db.sqlite3`); Postgres-only migrations are skipped via `Comptech.db_compat.PostgresOnly`, and the photo-location materialized view is a plain SQLite view (migration `photos 0022`) |
| Redis (Celery broker, Channels) | In-memory; Celery tasks run inline (`CELERY_TASK_ALWAYS_EAGER`) |
| nginx `secure_link` for `/private/` and `/photo_cdn/` | Django serves them (`Comptech/localfiles.py`), checking the **same** md5 signature, so the app's URLs are unchanged |
| `/mnt/data/Photos/`, `/www/private/`, `/www/static`, `/www/media` | All under `localdev/data/` (settings `PHOTOS_ROOT`, `PRIVATE_ROOT`, `THUMBNAIL_DIR`, `STATIC_ROOT`, `MEDIA_ROOT`) |
| Secrets in `Comptech/*.txt` | Generated in `localdev/data/secrets/` (`COMPTECH_SECRETS_DIR`) |
| Ingest copies files | Ingest **hardlinks** (`PHOTOS_INGEST_HARDLINK`): no extra disk, and the originals are never modified (no app code writes library files in place). |
| AI indexing after ingest (`PHOTOS_AI_INDEX_ON_INGEST`) | Off; the AI install (`requirements-ai.txt`) isn't installed by `setup.sh`. To try object tags: `uv pip install --python .venv -r requirements-ai.txt`, put the model at `models/dfine_n_coco.onnx` (`manage.py fetch_object_model` prints how), then `manage.py index_photos` |
| `ONLINE_MODE = True` | `False` (no calendar sync) |
| placewise on 8770 (`Comptech.sh`) | placewise on 8771, started by `localdev/run.sh`; packs from `~/.placewise` |

`localdev/data/` and `.venv/` are gitignored.
