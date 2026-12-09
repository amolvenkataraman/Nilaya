"""App switches: which of Nilaya's apps run on this server, and which cross-app integrations are on.

- The registry, Comptech/app_registry.json (in the repo), describes the core and every app: its API routers, other
  URLs, Celery task modules and beat entries, API-key scopes, feed kinds, page routes, admin models and the paths
  nginx serves for it without Django. Each cross-app integration lists the apps it `requires`.
- The switches, apps.json next to site.json (untracked, written by `manage.py apps`), list what is off:
  {"off": ["photos", "calendar.contacts"]}. No file means everything is on. An integration is on when every app it
  requires is on and it isn't switched off itself.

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
CORE, APPS, INTEGRATIONS = REGISTRY["core"], REGISTRY["apps"], REGISTRY["integrations"]
KNOWN = frozenset(APPS) | frozenset(INTEGRATIONS)
OWNERS = {name: a for a in APPS for name in APPS[a].get("django", ())}  # app label or label.Model -> app


class Switches:
    """One server's choice of apps and integrations; everything that depends on it, worked out once."""

    def __init__(self, off=()):
        self.off_requested = frozenset(off)
        self.apps = tuple(a for a in APPS if a not in self.off_requested)  # registry order
        self.integrations = tuple(i for i, spec in INTEGRATIONS.items()
                                  if i not in self.off_requested and all(r in self.apps for r in spec["requires"]))
        self.ids = frozenset(self.apps) | frozenset(self.integrations)
        # The core, then each app, then each integration: their routers, URLs and the rest, in this order.
        self.parts = (CORE, *(APPS[a] for a in self.apps), *(INTEGRATIONS[i] for i in self.integrations))

    def on(self, name):
        if name not in KNOWN:
            raise KeyError(f"{name!r} isn't an app or integration in Comptech/app_registry.json")
        return name in self.ids

    @property
    def everything(self):
        return len(self.ids) == len(KNOWN)

    def _collect(self, key):
        return [item for part in self.parts for item in part.get(key, {}).items()]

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
        return sorted({m.rpartition(".")[0] for part in self.parts for m in part.get("tasks", ())})

    @cached_property
    def beat(self):
        return frozenset(n for part in self.parts for n in part.get("beat", ()))

    @cached_property
    def feeds(self):
        """Kinds of private ICS feed (feeds.models.Feed.KINDS) that may be made and fetched."""
        return frozenset(k for part in self.parts for k in part.get("feeds", ()))

    @cached_property
    def off(self):
        """Everything off, apps and integrations, in registry order: the app learns it from index.html (spa.py)."""
        return [name for name in (*APPS, *INTEGRATIONS) if name not in self.ids]

    @cached_property
    def off_route(self):
        """Matches page paths of apps that are off (they 404), or None when every app is on."""
        routes = [r for a in APPS if a not in self.apps for r in APPS[a].get("routes", ())]
        return re.compile(r"^/(?:%s)(?:/|$)" % "|".join(map(re.escape, routes))) if routes else None

    def admin_hidden(self, model):
        """Whether a model's admin pages are hidden: its owner (app label, or label.Model for one model) is off.
        The most specific owner wins: scheduler.Todo is Tasks' while the rest of scheduler is Calendar's."""
        meta = model._meta
        owner = OWNERS.get(f"{meta.app_label}.{meta.object_name}") or OWNERS.get(meta.app_label)
        return owner is not None and owner not in self.apps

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
    return frozenset(n for part in (CORE, *APPS.values(), *INTEGRATIONS.values()) for n in part.get("beat", ()))


def read(path):
    """The names switched off in a switches file (missing file: none), and those the registry doesn't know."""
    path = Path(path)
    if not path.exists():
        return [], []
    try:
        off = json.loads(path.read_text()).get("off", [])
    except (ValueError, AttributeError) as e:
        raise ValueError(f"{path} is not valid JSON of the form {{\"off\": [...]}}: {e}") from None
    return [n for n in off if n in KNOWN], [n for n in off if n not in KNOWN]


def write(path, off):
    Path(path).write_text(json.dumps({"off": [n for n in (*APPS, *INTEGRATIONS) if n in set(off)]}, indent=2) + "\n")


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
