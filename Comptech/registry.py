"""App switches: which of Nilaya's apps run on this server, and which cross-app integrations are on.

- The registry, Comptech/app_registry.json (in the repo), describes the core and every app: its API routers, other
  URLs, Celery task modules and beat entries, API-key scopes, feed kinds, page routes, admin models and the paths
  nginx serves for it without Django. Apps marked "core" (Home, Notifications) are always on. Each cross-app
  integration lists the apps it `requires`; each shared service (placewise) the apps it is `used_by`.
- The switches, apps.json next to site.json (untracked, written by `manage.py apps`), list what is off:
  {"off": ["photos", "calendar.contacts"]}. No file means everything is on. An integration is on when every app it
  requires is on and it isn't switched off itself; a shared service is on while any app that uses it is on.

Read once at start-up (Comptech/settings.py calls load()); a restart applies a change. Everything derived from the
switches (URL list, routers, beat schedule, scopes) is worked out here once, so a request pays nothing for them.
Code asks with on("photos") or on("calendar.photos"): that is the one check for every cross-app feature.
docs/APPS.md explains it all for people running a server.
"""

import json
import re
import sys
from functools import cached_property
from pathlib import Path

REGISTRY = json.loads(Path(__file__).with_name("app_registry.json").read_text())
CORE, APPS, INTEGRATIONS, SHARED = REGISTRY["core"], REGISTRY["apps"], REGISTRY["integrations"], REGISTRY["shared"]
KNOWN = frozenset(APPS) | frozenset(INTEGRATIONS) | frozenset(SHARED)  # what on() answers for
SWITCHABLE = frozenset(a for a in APPS if not APPS[a].get("core")) | frozenset(INTEGRATIONS)  # what can be off
OWNERS = {name: a for a in APPS for name in APPS[a].get("django", ())}  # app label or label.Model -> app


class Switches:
    """One server's choice of apps and integrations; everything that depends on it, worked out once."""

    def __init__(self, off=()):
        self.off_requested = frozenset(off) & SWITCHABLE  # core apps and shared services are never switched
        self.apps = tuple(a for a in APPS if a not in self.off_requested)  # registry order
        self.integrations = tuple(i for i, spec in INTEGRATIONS.items()
                                  if i not in self.off_requested and all(r in self.apps for r in spec["requires"]))
        self.shared = tuple(s for s, spec in SHARED.items() if any(a in self.apps for a in spec["used_by"]))
        self.ids = frozenset(self.apps) | frozenset(self.integrations) | frozenset(self.shared)
        # The core, each app, each shared service, then each integration: their routers, URLs and the rest, in order.
        self.parts = (CORE, *(APPS[a] for a in self.apps), *(SHARED[s] for s in self.shared),
                      *(INTEGRATIONS[i] for i in self.integrations))

    def on(self, name):
        if name not in KNOWN:
            raise KeyError(f"{name!r} isn't an app, integration or shared service in Comptech/app_registry.json")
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
        """Everything off (apps, integrations, shared services) in registry order: the app learns it from index.html
        (spa.py)."""
        return [name for name in (*APPS, *INTEGRATIONS, *SHARED) if name not in self.ids]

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
        what nginx()'s rules refuse, so local file serving (Comptech/urls.py) refuses the same."""
        patterns = self._of_off_apps("nginx")
        return re.compile("|".join(patterns)) if patterns else None

    def admin_hidden(self, model):
        """Whether a model's admin pages are hidden: its owner (app label, or label.Model for one model) is off.
        The most specific owner wins: scheduler.Todo is Tasks' while the rest of scheduler is Calendar's."""
        app = owner(model)
        return app is not None and app not in self.apps

    def schedule(self, entries):
        """The beat entries (name: entry) that run: core's, and those of apps and integrations that are on."""
        unknown = set(entries) - beat_names()
        if unknown:
            raise ValueError(f"Beat entries missing from Comptech/app_registry.json: {', '.join(sorted(unknown))}")
        return {name: entry for name, entry in entries.items() if name in self.beat}

    def nginx(self):
        """nginx rules refusing what nginx would serve without Django for the apps that are off."""
        rules = []
        for a in APPS:
            if a not in self.apps and APPS[a].get("nginx"):
                rules.append(f"# {APPS[a]['label']} is off (manage.py apps): nginx serves these without Django.")
                rules += [f'location ~ "{pattern}" {{ return 404; }}' for pattern in APPS[a]["nginx"]]  # quoted: {32}
        return "\n".join(rules)


def beat_names():
    """Every beat entry the registry knows of (each must belong to the core, an app or an integration)."""
    return Switches().beat  # everything on: every part


def owner(model):
    """The app a model belongs to (its "django" entry: label.Model, else its app label); None for the core."""
    meta = model._meta
    return OWNERS.get(f"{meta.app_label}.{meta.object_name}") or OWNERS.get(meta.app_label)


def read(path):
    """The names switched off in a switches file (missing file: none), and those ignored: names the registry doesn't
    know, core apps and shared services (they can't be switched off)."""
    path = Path(path)
    if not path.exists():
        return [], []
    try:
        off = json.loads(path.read_text()).get("off", [])
    except (ValueError, AttributeError) as e:
        raise ValueError(f"{path} is not valid JSON of the form {{\"off\": [...]}}: {e}") from None
    return [n for n in off if n in SWITCHABLE], [n for n in off if n not in SWITCHABLE]


def write(path, off):
    off = set(off)
    Path(path).write_text(json.dumps({"off": [n for n in (*APPS, *INTEGRATIONS) if n in off]}, indent=2) + "\n")


active = Switches()  # everything on until settings load the switches


def load(path):
    """Read the switches at start-up. A test run always starts with everything on (tests switch apps themselves)."""
    global active
    testing = len(sys.argv) > 1 and sys.argv[1] == "test"
    active = Switches(() if testing else read(path)[0])
    return active


def on(name):
    """Whether an app ("photos") or integration ("calendar.photos") is on. The one check for cross-app features."""
    return active.on(name)
