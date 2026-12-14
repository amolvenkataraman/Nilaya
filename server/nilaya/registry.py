"""App switches: which of Nilaya's apps run on this server, and which cross-app integrations are on.

- The apps and the platform come from their manifests (nilaya/loader.py): apps/<id>/app.toml for each built-in app,
  <data>/apps/<id>/app.toml for each app installed with `manage.py app install` ([paths] data), nilaya/platform.toml for the core, the platform's parts (Home, Notifications: always on), the shared services
  (placewise) and Home's integrations. Each describes its API routers, other URLs, Celery task modules and beat
  entries, API-key scopes, feed kinds, page routes, admin models and the paths nginx serves for it without Django.
  Each cross-app integration lists the apps it `requires`; each shared service the apps it is `used_by`. An app
  whose manifest is broken is skipped: it counts as off (SKIPPED says why).
- The switches, [apps] off in nilaya.toml (written by `manage.py app`), list what is off:
  off = ["photos", "calendar.contacts"]. None listed: everything is on. An app is on when it isn't switched off and
  the apps it requires are on; an integration when every app it requires is on and it isn't switched off itself; a
  shared service while any app that uses it is on.

Read once at start-up (nilaya/settings.py calls load()); a restart applies a change. Everything derived from the
switches (URL list, routers, beat schedule, scopes) is worked out here once, so a request pays nothing for them.
Code asks with on("photos") or on("calendar.photos"): that is the one check for every cross-app feature. What runs
(an app's feeds, jobs, services, receivers) each app registers once Django is ready (nilaya/sdk/context.py); an app
whose register fails is skipped too (skip()).
docs/APPS.md explains it all for people running a server.
"""

import logging
import re
import sys
from functools import cached_property

from nilaya import config as _config, loader
from nilaya.config import ConfigError

log = logging.getLogger(__name__)


def testing():
    """Whether this is a test run (manage.py test)."""
    return len(sys.argv) > 1 and sys.argv[1] == "test"


# The installed apps ([paths] data): not in a test run, so `make test` is the same on every checkout, unless the run
# names one (manage.py test nilaya_apps.bookmarks.tests).
DATA_DIR = _config.load().data_dir
INSTALLED_TOO = not testing() or any(a.startswith(loader.PACKAGE + ".") for a in sys.argv[2:])
LOADED = loader.load(data=DATA_DIR if INSTALLED_TOO else None)
CORE, APPS, INTEGRATIONS, SHARED = LOADED.core, LOADED.apps, LOADED.integrations, LOADED.shared
SKIPPED = LOADED.skipped  # app id -> why it was skipped (its manifest, or its register: skip()): known, always off
KNOWN = frozenset(APPS) | frozenset(INTEGRATIONS) | frozenset(SHARED) | frozenset(SKIPPED)  # what on() answers for
SWITCHABLE = (frozenset(a for a in APPS if not APPS[a].get("core")) | frozenset(INTEGRATIONS)
              | frozenset(SKIPPED))  # what can be off: not the platform's parts, nor shared services
OWNERS = {name: a for a in APPS for name in APPS[a].get("django", ())}  # app label or label.Model -> app


class Switches:
    """One server's choice of apps and integrations; everything that depends on it, worked out once."""

    def __init__(self, off=()):
        self.off_requested = frozenset(off) & SWITCHABLE  # core apps and shared services are never switched
        apps = []
        for a, spec in APPS.items():  # load order: an app's required apps come before it
            if a not in self.off_requested and a not in SKIPPED and all(r in apps for r in spec.get("requires", ())):
                apps.append(a)
        self.apps = tuple(apps)
        self.integrations = tuple(i for i, spec in INTEGRATIONS.items()
                                  if i not in self.off_requested and all(r in self.apps for r in spec["requires"]))
        self.shared = tuple(s for s, spec in SHARED.items() if any(a in self.apps for a in spec["used_by"]))
        self.ids = frozenset(self.apps) | frozenset(self.integrations) | frozenset(self.shared)
        # The core, each app, each shared service, then each integration: their routers, URLs and the rest, in order.
        self.parts = (CORE, *(APPS[a] for a in self.apps), *(SHARED[s] for s in self.shared),
                      *(INTEGRATIONS[i] for i in self.integrations))

    def on(self, name):
        if name not in KNOWN:
            if name.partition(".")[0] in SKIPPED:  # an integration of an app that was skipped
                return False
            raise KeyError(f"{name!r} isn't an app, integration or shared service (apps/*/app.toml, "
                           "nilaya/platform.toml)")
        return name in self.ids

    @property
    def everything(self):
        return len(self.ids) == len(KNOWN)

    def _collect(self, key):
        return [item for part in self.parts for item in part.get(key, {}).items()]

    def _listed(self, key):
        return [item for part in self.parts for item in part.get(key, ())]

    @cached_property
    def routers(self):
        """(prefix, dotted router) for the V2 API, in mounting order."""
        return self._collect("api")

    @cached_property
    def urls(self):
        """(Django path, dotted view) outside the API."""
        return self._collect("urls")

    @cached_property
    def local_files(self):
        """(Django path, dotted view) for files nginx serves in production (mounted with SERVE_FILES_WITH_DJANGO)."""
        return self._collect("local_files")

    @cached_property
    def scopes(self):
        """API-key scopes (app: label) keys may hold and use."""
        return dict(self._collect("scopes"))

    @cached_property
    def task_packages(self):
        """Packages whose tasks module the Celery worker imports."""
        return sorted({m.rpartition(".")[0] for m in self._listed("tasks")})

    @cached_property
    def beat(self):
        return frozenset(self._listed("beat"))

    @cached_property
    def feeds(self):
        """Kinds of private ICS feed (feeds.models.Feed.KINDS) that may be made and fetched."""
        return frozenset(self._listed("feeds"))

    @cached_property
    def off(self):
        """Everything off (apps, skipped apps, integrations, shared services) in load order: the app learns it from
        index.html (spa.py)."""
        return [name for name in dict.fromkeys((*APPS, *SKIPPED, *INTEGRATIONS, *SHARED)) if name not in self.ids]

    def _of_off_apps(self, key):
        return [item for a in APPS if a not in self.apps for item in APPS[a].get(key, ())]

    @cached_property
    def off_route(self):
        """Matches page paths of apps that are off (they 404), or None when every app is on."""
        routes = self._of_off_apps("routes")
        return re.compile(r"^/(?:%s)(?:/|$)" % "|".join(map(re.escape, routes))) if routes else None

    @cached_property
    def off_files(self):
        """Matches the paths of files nginx serves without Django for apps that are off (None when there are none):
        what nginx()'s rules refuse, so local file serving (nilaya/urls.py) refuses the same."""
        patterns = self._of_off_apps("nginx")
        return re.compile("|".join(patterns)) if patterns else None

    def admin_hidden(self, model):
        """Whether a model's admin pages are hidden: its owner (app label, or label.Model for one model) is off.
        The most specific owner wins (an app can list one model of another app's label)."""
        app = owner(model)
        return app is not None and app not in self.apps

    def schedule(self, entries):
        """The beat entries (name: entry) that run: core's, and those of apps and integrations that are on."""
        unknown = set(entries) - beat_names()
        if unknown:
            raise ValueError(f"Beat entries no manifest lists (apps/*/app.toml, nilaya/platform.toml \"beat\"): "
                             f"{', '.join(sorted(unknown))}")
        return {name: entry for name, entry in entries.items() if name in self.beat}

    def nginx(self):
        """nginx rules refusing what nginx would serve without Django for the apps that are off."""
        rules = []
        for a in APPS:
            if a not in self.apps and APPS[a].get("nginx"):
                rules.append(f"# {APPS[a]['name']} is off (manage.py app): nginx serves these without Django.")
                rules += [f'location ~ "{pattern}" {{ return 404; }}' for pattern in APPS[a]["nginx"]]  # quoted: {32}
        return "\n".join(rules)


def beat_names():
    """Every beat entry the registry knows of (each must belong to the core, an app or an integration)."""
    return Switches().beat  # everything on: every part


def owner(model):
    """The app a model belongs to (its "django" entry: label.Model, else its app label); None for the core."""
    meta = model._meta
    return OWNERS.get(f"{meta.app_label}.{meta.object_name}") or OWNERS.get(meta.app_label)


def read(config):
    """The names switched off in nilaya.toml ([apps] off; no section: none), and those ignored: names no manifest
    knows, the platform's parts and shared services (they can't be switched off)."""
    section = config.data.get("apps", {})
    off = section.get("off", []) if isinstance(section, dict) else None
    if not isinstance(off, list) or not all(isinstance(n, str) for n in off):
        raise ConfigError(f'{config.path}: [apps] off must be a list of names, like off = ["habits", "calendar.photos"]')
    return [n for n in off if n in SWITCHABLE], [n for n in off if n not in SWITCHABLE]


active = Switches()  # everything on until settings load the switches


def load(config, secrets):
    """Read the switches at start-up. A test run always starts with everything on (tests switch apps themselves).
    The switches used to be apps.json in the secrets folder: while it's there and nilaya.toml has no [apps], Nilaya
    refuses to start rather than run with apps the admin switched off."""
    global active
    if "apps" not in config.data and (secrets / "apps.json").exists():
        raise ConfigError(
            f"{secrets / 'apps.json'} switched apps off, and Nilaya now reads that from {config.path}. Move its list "
            f'there, as [apps] off = ["photos", "calendar.photos"] (or an empty list), then delete apps.json.')
    off, ignored = read(config)
    if ignored and not testing():
        log.warning("[apps] off in %s: ignored %s (no app or integration has that name, or it can't be switched off)",
                    config.path, ", ".join(ignored))
    active = Switches(() if testing() else off)
    return active


def skip(reasons):
    """Apps whose register(ctx) failed once Django was ready (nilaya/sdk/context.py), {app: why}: off from then on,
    like an app whose manifest was skipped, with the apps and integrations that need them. The URL list, API, scopes
    and task modules are worked out after this; the beat schedule (worked out with the settings) drops their
    entries here."""
    global active
    SKIPPED.update(reasons)
    active = Switches(active.off_requested)
    from django.conf import settings
    for name in [n for n in settings.CELERY_BEAT_SCHEDULE if n not in active.beat]:
        del settings.CELERY_BEAT_SCHEDULE[name]


def on(name):
    """Whether an app ("photos") or integration ("calendar.photos") is on. The one check for cross-app features."""
    return active.on(name)
