"""Django settings for Nilaya. Nothing here is edited per server: every choice comes from nilaya.toml (nilaya/config.py,
deploy/nilaya.example.toml), and secrets from files in [paths] secrets."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from celery.schedules import crontab

from nilaya import config as _config
from nilaya import registry as _registry
from nilaya.zones import canonical

BASE_DIR = Path(__file__).resolve().parent.parent  # server/
REPO_DIR = BASE_DIR.parent
CONFIG = _config.load()
_c = CONFIG.get

# ---- Secrets: files in [paths] secrets
SECRETS_DIR = CONFIG.path_of("paths", "secrets", str(REPO_DIR / "secrets"))


def _read_secret(name, required=True):
    path = SECRETS_DIR / name
    if not required and not path.exists():
        return ""
    return path.read_text().rstrip()


SECRET_KEY = _read_secret('secret.txt')
SALT = _read_secret('salt.txt')  # signs every photo and thumbnail link: never regenerate it on a running server
DB_PASSWORD = _read_secret('db_password.txt', required=False)
EMAIL_HOST_PASSWORD = _read_secret('email_password.txt', required=False)
# Two-step sign-in (users/two_factor.py): authenticator keys are stored encrypted with this. Back it up with secret.txt.
TWO_FACTOR_KEY = _read_secret('totp_key.txt', required=False)
GOOGLE_API_KEY = _read_secret('google_api_key.txt', required=False)        # public Google calendars
UWATERLOO_API_KEY = _read_secret('uwaterloo_api_key.txt', required=False)  # UWaterloo WCMS calendars

# Location-entry tool spots (photos/api_presets.py): personal coordinates in an untracked file next to the secrets,
# {"presets": [{label, lat, lng}], "focus": [{label, lat, lng, zoom}]}
try:
    _spots = json.loads(_read_secret('photos_locate.json', required=False) or '{}')
except ValueError:
    _spots = {}
PHOTOS_LOCATE_PRESETS = _spots.get('presets', [])
PHOTOS_LOCATE_FOCUS = _spots.get('focus', [])

# Which apps and cross-app integrations run here: [apps] off in nilaya.toml, written by `manage.py app`
# (nilaya/registry.py, docs/APPS.md). None listed: everything on. Read once; a restart applies a change.
_switches = _registry.load(CONFIG, SECRETS_DIR)

# ---- [site]
DEBUG = _c("site", "debug", False)
LOCAL = _c("site", "local", False)        # the local test instance: seed_local may run
ONLINE_MODE = _c("site", "online", True)  # False: no calendar sync or other outbound calls
SITE_URL = _c("site", "url", "https://example.com")  # links in notifications pushed to phones and email
# Canonical name (Canada/Eastern → America/Toronto): it goes into SQL, and PostgreSQL may not know aliases (nilaya/zones.py).
TIME_ZONE = canonical(_c("site", "time_zone", "America/Toronto"))
# Origins (scheme://host) people open the site at; hosts are derived from them, plus localhost.
CSRF_TRUSTED_ORIGINS = _c("site", "origins", [SITE_URL])
ALLOWED_HOSTS = sorted({urlsplit(o).hostname for o in CSRF_TRUSTED_ORIGINS} | {'localhost', '127.0.0.1', '[::1]'})
INTERNAL_IPS = _c("site", "internal_ips", ['127.0.0.1'])
# Reverse proxies whose X-Real-IP header names the client (users/auth_api.py client_ip): nginx on this machine by
# default. If nginx runs elsewhere (another host, a Docker network), list it, or every visitor looks like it.
TRUSTED_PROXIES = _c("site", "trusted_proxies", ['127.0.0.1', '::1'])
# HTTPS only: nginx terminates TLS and says so in X-Forwarded-Proto. secure_cookies = false keeps sign-in working
# for a site opened over plain http (the local test instance, Daphne on the LAN), without that protection.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = _c("site", "secure_cookies", True)

# ---- [paths]
PHOTOS_ROOT = str(CONFIG.path_of("paths", "photos", "/mnt/data/Photos")) + '/'     # nginx /photo_cdn/ aliases it
PRIVATE_ROOT = str(CONFIG.path_of("paths", "private", "/www/private")) + '/'      # nginx /private/ aliases it
THUMBNAIL_DIR = PRIVATE_ROOT + 'photo_cache/thumbnail/'
STATIC_ROOT = str(CONFIG.path_of("paths", "static", "/www/static"))
MEDIA_ROOT = str(CONFIG.path_of("paths", "media", "/www/media"))
_MODELS = CONFIG.path_of("paths", "models", str(REPO_DIR / "models"))  # ONNX files, `manage.py fetch_object_model`
DATA_DIR = CONFIG.data_dir  # installed apps, <data>/apps/<id>/, and their checksums, <data>/apps.lock (manage.py app)

# ---- [database]
_db = CONFIG.data.get("database", {})
if _db.get("engine", "postgres") == "sqlite":
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': CONFIG.path_of("database", "path", "nilaya.sqlite3"),
        'OPTIONS': {'transaction_mode': 'IMMEDIATE', 'timeout': 20},
    }}
else:
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.postgresql',  # psycopg 3
        'NAME': _db.get('name', 'nilaya'),
        'USER': _db.get('user', 'postgres'),
        'PASSWORD': DB_PASSWORD,
        'HOST': _db.get('host', '127.0.0.1'),
        'PORT': str(_db.get('port', 5432)),
        # A small pool of open connections (psycopg 3) instead of a new connection per request; pool = false: none.
        'OPTIONS': {'pool': {'min_size': 1, 'max_size': 8, 'timeout': 10}} if _db.get('pool', True) else {},
    }}

# ---- [redis]: Celery broker and results (db 1), the shared cache (db 2). redis = false: none of them
# (the local test instance: in-memory cache, Celery tasks run inline).
_redis = _c("redis", "url", "redis://localhost:6379")
if CONFIG.data.get("redis", {}).get("enabled", True):
    CACHES = {'default': {'BACKEND': 'nilaya.cache.RedisCache', 'LOCATION': f'{_redis}/2',
                          'KEY_PREFIX': 'nilaya', 'TIMEOUT': 300}}
    CELERY_BROKER_URL = CELERY_RESULT_BACKEND = f'{_redis}/1'
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
    CELERY_TASK_ALWAYS_EAGER = CELERY_TASK_EAGER_PROPAGATES = True
    CELERY_BROKER_URL = 'memory://'
    CELERY_RESULT_BACKEND = 'cache+memory://'

# ---- [email]: notification emails. No host: no email delivery. backend = "file": written to [email] path instead.
EMAIL_HOST = _c("email", "host", "")
EMAIL_PORT = _c("email", "port", 587)
EMAIL_HOST_USER = _c("email", "user", "")
EMAIL_USE_TLS = _c("email", "tls", True)
DEFAULT_FROM_EMAIL = _c("email", "from", 'Nilaya <noreply@example.com>')
if _c("email", "backend") == "file":
    EMAIL_BACKEND = 'django.core.mail.backends.filebased.EmailBackend'
    EMAIL_FILE_PATH = str(CONFIG.path_of("email", "path", "emails"))

# ---- [placewise]: the offline place-name and place-search service (nilaya/geo/), started next to Daphne
PLACEWISE_URL = _c("placewise", "url", "http://127.0.0.1:8770")

# ---- [photos]
# After each ingest, index the new photos: md5 (duplicates), blur score (quality), object tags and faces.
PHOTOS_AI_INDEX_ON_INGEST = _c("photos", "index_on_ingest", True)
PHOTOS_INGEST_HARDLINK = _c("photos", "ingest_hardlink", False)  # the local test instance: link instead of copy
# Serve /private/ and /photo_cdn/ from Django (same signed URLs) when there's no nginx: the local test instance.
SERVE_FILES_WITH_DJANGO = _c("photos", "serve_files", False)
# Object tags need the optional AI install (requirements-ai.txt: onnxruntime) and the model file
# (`manage.py fetch_object_model`); faces need the two face models (`--faces`). "" switches either off.
PHOTOS_OBJECTS_MODEL = _c("photos", "objects_model", str(_MODELS / "dfine_n_coco.onnx"))
PHOTOS_FACE_MODELS = _c("photos", "face_models", str(_MODELS))
PHOTOS_AI_THREADS = _c("photos", "ai_threads", 1)  # CPU threads per model; one AI worker process runs them
# How long a file stays in a library's Ingest folder once the library holds the same bytes (photofile kinds: photo,
# video, raw). Each library may set its own (Photos › Libraries); these are the defaults for those that don't.
PHOTOS_INGEST_KEEP_DAYS = {"photo": _c("photos", "keep_photos_days", 90), "video": _c("photos", "keep_videos_days", 30),
                           "raw": _c("photos", "keep_raw_days", 30)}
PHOTOS_KEEP_TRASH_DAYS = _c("photos", "keep_trash_days", 30)  # how long a deleted photo can be restored


# ---- Django and libraries (the same everywhere)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',  # GIN index (postgres.E005 on Django 6 without it); harmless on SQLite
    'ninja',  # listed so its docs use bundled (not CDN) assets
    'django_celery_beat',

    # The platform (always on)
    'nilaya',
    'nilaya.users',
    'nilaya.notifications',
    'nilaya.apikeys',
    'nilaya.analytics',
    'nilaya.feeds',
    'nilaya.maintenance',

    # The apps whose manifests loaded (apps/<id>/app.toml, and the apps installed into [paths] data: nilaya/loader.py),
    # in load order. Every one is installed, switched off or not: switching off only unmounts it, so its tables and
    # migrations stay.
    *_registry.LOADED.packages,
]

MIDDLEWARE = [
    'nilaya.server_version.ServerVersionMiddleware',  # X-Nilaya-Version on every /api/ answer (phone apps check it)
    'django.middleware.gzip.GZipMiddleware',  # nginx only gzips static files. BREACH: Django masks CSRF tokens per request
    'django.middleware.http.ConditionalGetMiddleware',  # ETag/If-None-Match: unchanged GETs become tiny 304s
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'nilaya.analytics.middleware.AnalyticsMiddleware',  # usage per person, app and day
]

X_FRAME_OPTIONS = 'SAMEORIGIN'  # other sites can't frame us (clickjacking)
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"  # OSM tile servers need the Referer

ROOT_URLCONF = 'nilaya.urls'
WSGI_APPLICATION = 'nilaya.wsgi.application'
ASGI_APPLICATION = 'nilaya.asgi.application'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],  # only Django admin's and the API docs' own templates
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.debug',
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]

AUTH_USER_MODEL = 'users.User'
AUTH_PASSWORD_VALIDATORS = [{'NAME': f'django.contrib.auth.password_validation.{v}'} for v in (
    'UserAttributeSimilarityValidator', 'MinimumLengthValidator', 'CommonPasswordValidator', 'NumericPasswordValidator')]
LOGIN_URL = '/login'  # the app's sign-in page (nilaya/spa.py)
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30  # 30 days

TWO_FACTOR = {
    'issuer': 'Nilaya',       # the name authenticator apps show next to the account
    'step_seconds': 30,       # step_seconds and digits are what authenticator apps expect: changing them
    'digits': 6,              # breaks every enrolled app
    'drift_steps': 1,         # also accept the code just before and just after (a phone's clock a little off)
    'recovery_codes': 10,
    'fail_limit': 5,          # wrong codes per account (local and remote apart), then waits of 1, 2, 4 ... 60 min
    'trust_days': 30,         # "Don't ask again on this browser"
}

LANGUAGE_CODE = 'en'
LANGUAGES = [('en', 'English')]
USE_I18N = False
USE_TZ = True

STATIC_URL = '/static/'
# The React app's build (frontend/, `npm run build`), served as /static/app/, and the built web files of each installed
# app with a [web] module (<data>/apps/<id>/web/), as /static/apps/<id>/: collectstatic copies them (nginx serves them
# without caching: deploy/nginx.conf); the dev server serves them from there.
_BUILD = REPO_DIR / 'frontend' / 'dist'
STATICFILES_DIRS = ([('app', _BUILD)] if _BUILD.is_dir() else []) + [
    (f'apps/{app}', str(Path(spec['folder']) / 'web')) for app, spec in _registry.LOADED.apps.items() if 'module' in spec]
# Hashed names (nilaya/storage.py): nginx serves /static/ with `expires max`. Plain names for a test instance
# without collectstatic.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage' if LOCAL
                    else 'nilaya.storage.LenientManifestStorage'},
}
MEDIA_URL = '/media/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ---- Celery
CELERY_TASK_DEFAULT_QUEUE = "nilaya"
CELERY_TIMEZONE = TIME_ZONE
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = CELERY_RESULT_SERIALIZER = 'json'
CELERY_TASK_IGNORE_RESULT = True  # nothing reads them, and Redis kept each one a day: 7,000 of the minute jobs'
# AI indexing runs in its own queue, served by one worker process (deploy/nilaya.sh): the face models take ~1 GB.
CELERY_TASK_ROUTES = {f"apps.photos.tasks.{t}": {"queue": "ai"} for t in ("ai_index_photos", "find_faces", "group_faces")}
# One worker process at rest, more while tasks are waiting (nilaya/autoscale.py; the worker's --autoscale).
CELERY_WORKER_AUTOSCALER = 'nilaya.autoscale:Autoscaler'
# django-celery-beat's DatabaseScheduler that also switches off the entries of apps that are off (nilaya/beat.py).
CELERY_BEAT_SCHEDULER = 'nilaya.beat:Scheduler'
# Written into the beat database on every beat start: change intervals here, not in the admin. Only the entries of
# the apps and integrations that are on run; each name belongs to one in a manifest ("beat" in apps/<id>/app.toml or
# nilaya/platform.toml).
CELERY_BEAT_SCHEDULE = _switches.schedule({
    'task-reminders': {'task': 'apps.tasks.tasks.send_due_reminders', 'schedule': 60.0},
    'auto-reminders': {'task': 'apps.tasks.tasks.send_auto_reminders', 'schedule': 60.0},
    'calendar-reminders': {'task': 'apps.calendar.tasks.send_calendar_reminders', 'schedule': 60.0},
    'habit-reminders': {'task': 'apps.habits.tasks.send_habit_reminders', 'schedule': 60.0},
    'contact-reminders': {'task': 'apps.contacts.tasks.send_contact_reminders', 'schedule': crontab(minute=0, hour=8)},
    'held-notifications': {'task': 'nilaya.notifications.tasks.deliver_held_notifications', 'schedule': 60.0},
    'cleanup-notifications': {'task': 'nilaya.notifications.tasks.cleanup_expired_notifications', 'schedule': 6 * 3600.0},
    # Every calendar with "Sync automatically" on (ICS feeds use conditional GETs: cheap when unchanged).
    'calendar-autosync': {'task': 'apps.calendar.tasks.autosync_calendars', 'schedule': 30 * 60.0},
    # Faces in photos and videos not looked at yet (a library switched on, models newly installed): checked on the main
    # queue, then queued on the "ai" queue only when the face models are installed.
    'photos-faces': {'task': 'apps.photos.tasks.find_faces_nightly', 'schedule': crontab(minute=30, hour=3)},
    # Photos whose days in Trash ([photos] keep_trash_days) are over: deleted for good.
    'photos-trash': {'task': 'apps.photos.tasks.empty_old_trash', 'schedule': crontab(minute=15, hour=4)},
})
