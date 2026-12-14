"""Every app comes in through the same door: its manifest (docs/APPS.md).

- nilaya/platform.toml describes the platform: its version, the core, the parts that are always there (Home,
  Notifications), the shared services (placewise) and Home's integrations. A broken platform.toml is a hard error.
- apps/<id>/app.toml describes one app: its Django package, its register function (run once Django is ready:
  nilaya/sdk/context.py), API routers, other URLs, Celery task modules and beat entries, API-key scopes, feed kinds,
  page routes, menu entry, the paths nginx serves for it, the apps it requires and its integrations with other apps.
  A broken manifest skips that app (it isn't installed or mounted, and counts as off): the reason is logged and kept
  in Loaded.skipped (`manage.py app list` and `check` show it).
- Apps installed with `manage.py app install` (nilaya/installer.py) are <data>/apps/<id>/, outside the checkout,
  imported as nilaya_apps.<id> (mount()). They come in through the same door, with three more checks: their files
  match the checksums apps.lock recorded when they were installed (tampered()), every Python path in their
  manifest is inside nilaya_apps.<id>, and a [web] module and style, if they have them, are files in their web/
  folder.

load() reads them with tomllib, checks each manifest (its keys and their types, id = folder name, not a platform
name, the platform's version in its `nilaya` range, integrations named <id>.<something>), orders the apps by
`requires` (an app whose required app is missing or skipped is skipped), refuses an app that claims an API prefix,
scope, beat entry, page route or Django label another already has, and returns the parts in the shape
nilaya/registry.py derives everything from. No Django here: settings.py calls it for INSTALLED_APPS.
"""

import hashlib
import importlib.machinery
import json
import logging
import re
import sys
import tomllib
import types
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

SERVER_DIR = Path(__file__).resolve().parent.parent  # server/
PLATFORM_FILE = Path(__file__).with_name("platform.toml")
MANIFEST = "app.toml"
APP_DIRS = (SERVER_DIR / "apps",)  # folders whose subfolders are the built-in apps
# Installed apps: <data>/apps/<id>/ ([paths] data in nilaya.toml), importable as nilaya_apps.<id>, and the checksums
# of their files, <data>/apps.lock (JSON: {id: {"version": ..., "files": {path: sha256}}}).
INSTALLED, LOCK, PACKAGE = "apps", "apps.lock", "nilaya_apps"
# Files that may not appear in an installed app after it was installed: what Python imports or the loader reads.
CHECKED = frozenset({".py", ".pyc", ".so", ".toml", ".json"})

ID = re.compile(r"^[a-z][a-z0-9_]*$")
DOTTED = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
FUNCTION = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$")  # module:function
RESERVED = frozenset({"nilaya", "core", "platform", "settings", "admin", "api", "apps"})  # + the platform's parts

# Each manifest key and its type: str, [str] (a list of strings), {str} (a table of strings), or a dict of the keys
# its table may have. Keys left out are empty.
STR, LIST, TABLE = "str", "[str]", "{str}"
SERVER = {"package": STR, "register": STR, "django": LIST, "api": TABLE, "urls": TABLE, "local_files": TABLE,
          "nginx": LIST, "tasks": LIST, "beat": LIST, "scopes": TABLE, "feeds": LIST}
NAV = {"label": STR, "icon": STR, "group": STR, "key": STR, "hue": STR, "order": "int"}
WEB = {"routes": LIST, "nav": NAV, "module": STR, "style": STR}  # module, style: an installed app's web/ files
INTEGRATION = {"name": STR, "requires": LIST, "api": TABLE, "urls": TABLE, "tasks": LIST, "beat": LIST}
APP = {"id": STR, "name": STR, "version": STR, "nilaya": STR, "requires": LIST, "enhances": LIST, "federates": LIST,
       "server": SERVER, "web": WEB, "integrations": {}}
PART = {"name": STR, "server": SERVER, "web": WEB}
SHARED = {"name": STR, "used_by": LIST, "server": SERVER}
PLATFORM = {"version": STR, "core": PART, "parts": {}, "shared": {}, "integrations": {}}
APP_REQUIRED = ("id", "name", "version", "nilaya")
# What two apps can't both have (the platform's count too). A shared service may mount its router under the API
# prefix of an app that uses it, so shared services aren't counted.
CLAIMS = {"api": "API prefix", "scopes": "API-key scope", "beat": "beat entry", "routes": "page route",
          "django": "Django app label"}


class ManifestError(ValueError):
    pass


@dataclass
class Loaded:
    """The platform and the apps that loaded, as nilaya/registry.py uses them. Every part is a flat dict: name, and
    whichever of SERVER's and WEB's keys it has (an app also: id, package, version, nilaya, requires, enhances,
    federates; the platform's parts: core = True; an integration: requires and app, the part it belongs to; a shared
    service: used_by)."""
    version: str
    core: dict
    apps: dict  # id -> app: the platform's parts first, then the apps in load order (requires first)
    integrations: dict  # name -> integration: the platform's, then each app's in load order
    shared: dict  # name -> shared service
    skipped: dict = field(default_factory=dict)  # id -> why its manifest wasn't loaded
    ignored: list = field(default_factory=list)  # installed apps whose id a built-in app has: why each isn't loaded

    @property
    def packages(self):
        """The Django packages of the apps that loaded, in load order (INSTALLED_APPS)."""
        return [spec["package"] for spec in self.apps.values() if "package" in spec]


def version_tuple(text):
    if not re.fullmatch(r"\d+(?:\.\d+){0,2}", text):
        raise ManifestError(f"{text!r} isn't a version (1, 1.2 or 1.2.3)")
    return tuple(int(n) for n in text.split(".")) + (0,) * (2 - text.count("."))


def satisfies(version, spec):
    """Whether a version ("3.0.0") is in a range (">=3.0, <4": comma-separated comparisons, all of which must hold)."""
    v = version_tuple(version)
    for clause in spec.split(","):
        m = re.fullmatch(r"\s*(>=|<=|==|!=|>|<)\s*([\d.]+)\s*", clause)
        if not m:
            raise ManifestError(f"nilaya = {spec!r}: {clause.strip()!r} isn't a comparison like >=3.0 or <4")
        op, bound = m[1], version_tuple(m[2])
        if not {">=": v >= bound, "<=": v <= bound, "==": v == bound, "!=": v != bound, ">": v > bound,
                "<": v < bound}[op]:
            return False
    return True


def _check(data, schema, where):
    """Each key known and of its type; returns a copy with tables of tables left as they are."""
    if not isinstance(data, dict):
        raise ManifestError(f"{where} must be a table")
    for key, value in data.items():
        kind = schema.get(key)
        if kind is None:
            raise ManifestError(f"{where}: unknown key {key!r} (known: {', '.join(schema)})")
        at = f"{where}.{key}" if where else key
        if isinstance(kind, dict):
            if kind:
                _check(value, kind, at)
            elif not isinstance(value, dict):
                raise ManifestError(f"{at} must be a table")
        elif kind == STR and not isinstance(value, str):
            raise ManifestError(f"{at} must be a string")
        elif kind == "int" and (not isinstance(value, int) or isinstance(value, bool)):
            raise ManifestError(f"{at} must be a whole number")
        elif kind == LIST and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            raise ManifestError(f"{at} must be a list of strings")
        elif kind == TABLE and not (isinstance(value, dict) and all(isinstance(v, str) for v in value.values())):
            raise ManifestError(f"{at} must be a table of strings")
    return data


def _dotted(spec, where):
    """Dotted Python paths where the parts name code: routers, views, task modules, the package."""
    for key in ("api", "urls", "local_files"):
        for prefix, target in spec.get(key, {}).items():
            if not DOTTED.match(target):
                raise ManifestError(f"{where} {key} {prefix!r}: {target!r} isn't a dotted Python path")
    for target in (*spec.get("tasks", ()), *([spec["package"]] if "package" in spec else ())):
        if not DOTTED.match(target):
            raise ManifestError(f"{where}: {target!r} isn't a dotted Python path")
    if "register" in spec and not FUNCTION.match(spec["register"]):
        raise ManifestError(f"{where} register: {spec['register']!r} isn't a module and function (apps.<id>.app:register)")


def _part(data, where, **extra):
    """A part's table (name, [server], [web]) as one flat dict."""
    spec = {"name": data["name"], **extra, **data.get("server", {}), **data.get("web", {})}
    _dotted(spec, where)
    return spec


def _integrations(data, owner, where, parts):
    found = {}
    for name, item in data.get("integrations", {}).items():
        at = f"{where} integration {name!r}"
        if not name.startswith(owner + ".") or not ID.match(name.removeprefix(owner + ".")):
            raise ManifestError(f"{at}: an integration's name is its app's id, a dot and a name ({owner}.<name>)")
        _check(item, INTEGRATION, at)
        if "name" not in item:
            raise ManifestError(f"{at}: name is missing")
        requires = item.get("requires", [])
        if owner not in parts and owner not in requires:
            raise ManifestError(f"{at}: requires must list {owner!r} itself")
        bad = [r for r in requires if not ID.match(r)]
        if bad:
            raise ManifestError(f"{at}: requires {', '.join(map(repr, bad))}, which can't be an app's id")
        found[name] = {**item, "requires": requires, "app": owner}
        _dotted(found[name], at)
    return found


def read_platform(path=PLATFORM_FILE):
    """The platform (platform.toml): Loaded without apps. Raises ManifestError: the platform can't start without it."""
    try:
        data = tomllib.loads(Path(path).read_text())
        _check(data, PLATFORM, "")
        if "version" not in data or "core" not in data:
            raise ManifestError("version and [core] are required")
        version_tuple(data["version"])
        parts = {}
        for pid, part in data.get("parts", {}).items():
            if not ID.match(pid):
                raise ManifestError(f"[parts.{pid}]: a part's id is lower-case letters, digits and _")
            parts[pid] = _part(_check(part, PART, f"parts.{pid}"), f"[parts.{pid}]", core=True)
        shared = {}
        for sid, service in data.get("shared", {}).items():
            _check(service, SHARED, f"shared.{sid}")
            shared[sid] = _part(service, f"[shared.{sid}]", used_by=service.get("used_by", []))
        integrations = {}
        for name, item in data.get("integrations", {}).items():
            owner = name.partition(".")[0]
            if owner not in parts:
                raise ManifestError(f"integration {name!r}: the platform's integrations belong to one of its parts "
                                    f"({', '.join(parts)}); an app's go in its app.toml")
            integrations |= _integrations({"integrations": {name: item}}, owner, "platform.toml", parts)
        core = _part(_check(data["core"], PART, "core"), "[core]")
    except (OSError, tomllib.TOMLDecodeError, ManifestError, KeyError) as e:
        raise ManifestError(f"{path}: {e}") from None
    return Loaded(version=data["version"], core=core, apps=parts, integrations=integrations, shared=shared)


def read_app(path, platform, installed=False):
    """One app's manifest, checked on its own (not yet against the other apps); `installed`: an app installed into
    <data>/apps (its files' checksums are checked before this, in load()). Raises ManifestError."""
    try:
        data = tomllib.loads(Path(path).read_text())
    except (OSError, UnicodeDecodeError) as e:
        raise ManifestError(f"can't be read: {e}") from None
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"isn't valid TOML: {e}") from None
    _check(data, APP, "")
    missing = [k for k in APP_REQUIRED if k not in data] + ([] if "package" in data.get("server", {})
                                                            else ["server.package"])
    if missing:
        raise ManifestError(f"missing {', '.join(missing)}")
    app_id, folder = data["id"], Path(path).parent.name
    if app_id != folder:
        raise ManifestError(f"id = {app_id!r}, but its folder is {folder!r}: they must be the same")
    if not ID.match(app_id):
        raise ManifestError(f"id {app_id!r}: lower-case letters, digits and _, starting with a letter")
    if app_id in RESERVED or app_id in platform.apps or app_id in platform.shared:
        raise ManifestError(f"id {app_id!r} is a name of the platform's")
    version_tuple(data["version"])
    if not satisfies(platform.version, data["nilaya"]):
        raise ManifestError(f"works with Nilaya {data['nilaya']}, and this is Nilaya {platform.version}")
    server = data["server"]
    spec = _part(data, f"{app_id}:", id=app_id, version=data["version"], nilaya=data["nilaya"],
                 requires=data.get("requires", []), enhances=data.get("enhances", []),
                 federates=data.get("federates", []))
    if installed:
        _installed(spec, data, Path(path).parent)
    elif "module" in spec or "style" in spec:
        raise ManifestError("[web] module and style are for installed apps: a built-in app's pages are part of "
                            "frontend/")
    spec.setdefault("django", [server["package"].rpartition(".")[2]])
    if app_id in spec["requires"]:
        raise ManifestError("requires itself")
    integrations = _integrations(data, app_id, "", platform.apps)
    if installed:
        for name, item in integrations.items():
            _inside(item, spec["package"], f"integration {name!r}")
    needed = {r for i in integrations.values() for r in i["requires"]} - {app_id} - set(platform.apps)
    if set(spec["enhances"]) != needed:
        raise ManifestError(f"enhances = {sorted(spec['enhances'])}, but its integrations need {sorted(needed)}: "
                            "list exactly the other apps they require")
    return spec, integrations


def _inside(spec, package, where):
    """Every Python path a part names is inside the installed app's package."""
    targets = [*(t for key in ("api", "urls", "local_files") for t in spec.get(key, {}).values()),
               *spec.get("tasks", ()), *([spec["register"].partition(":")[0]] if "register" in spec else ())]
    outside = [t for t in targets if not t.startswith(package + ".")]
    if outside:
        raise ManifestError(f"{where}: {', '.join(map(repr, outside))} outside {package}: an installed app names only "
                            "its own code")


def _installed(spec, data, folder):
    """What an installed app's manifest must also hold to: its package is nilaya_apps.<id>, everything it names is
    in there, no Django labels or beat entries of its own (3.0: the beat schedule is settings.py's), and its [web]
    module (and style) files in its web/ folder (served at /static/apps/<id>/)."""
    package = f"{PACKAGE}.{spec['id']}"
    if spec["package"] != package:
        raise ManifestError(f"package = {spec['package']!r}: an installed app's package is {package!r}")
    _inside(spec, package, "[server]")
    for key, why in (("django", "its Django app label is its id"),
                     ("beat", "installed apps can't add beat entries yet (the schedule is in settings.py)")):
        if key in data["server"]:
            raise ManifestError(f"[server] {key}: {why}")
    for key, kind, suffixes in (("module", ".js", (".js", ".mjs")), ("style", ".css", (".css",))):
        name = spec.get(key)
        if name is None:
            continue
        parts = Path(name).parts
        if (name.startswith("/") or "\\" in name or ".." in parts or len(parts) < 2 or parts[0] != "web"
                or not name.endswith(suffixes)):
            raise ManifestError(f"[web] {key} = {name!r}: a {kind} file in its web/ folder, like \"web/index{kind}\"")
        if not (folder / name).is_file():
            raise ManifestError(f"[web] {key} = {name!r}: there's no such file")
    if "style" in spec and "module" not in spec:
        raise ManifestError("[web] style needs a module: the shell loads the stylesheet with the app's module")
    spec["installed"], spec["folder"] = True, str(folder)


def mount(folder):
    """Make a folder of installed apps importable as nilaya_apps: nilaya_apps.bookmarks is <folder>/bookmarks/. A
    different folder (tests) drops the modules imported from the last one."""
    module = sys.modules.get(PACKAGE)
    if module is None:
        module = sys.modules[PACKAGE] = types.ModuleType(PACKAGE, "The apps installed into [paths] data (apps/).")
        module.__spec__ = importlib.machinery.ModuleSpec(PACKAGE, None, is_package=True)
    path = [str(Path(folder).resolve())]
    if getattr(module, "__path__", None) != path:
        for name in [n for n in sys.modules if n.startswith(PACKAGE + ".")]:
            del sys.modules[name]
        module.__path__ = module.__spec__.submodule_search_locations = path
        importlib.invalidate_caches()


def read_lock(data):
    """apps.lock in a data folder: {id: {"version": ..., "files": {path: sha256}}}; empty when there's none."""
    path = Path(data) / LOCK
    if not path.exists():
        return {}
    try:
        lock = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise ManifestError(f"{path} can't be read: {e}") from None
    if not isinstance(lock, dict):
        raise ManifestError(f"{path} isn't a table of apps")
    return lock


def checksums(folder):
    """{path inside the folder: sha256} of every file of an installed app, but what Python caches (__pycache__)."""
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.relative_to(folder).parts}


def tampered(folder, entry):
    """Why an installed app's files aren't the ones apps.lock recorded (None when they are): a recorded file changed
    or missing, or a file Python or the loader would read that wasn't there when it was installed."""
    recorded = entry.get("files") if isinstance(entry, dict) else None
    if not isinstance(recorded, dict):
        return "it isn't in apps.lock: install apps with manage.py app install"
    found = checksums(folder)
    changes = [*(f"{f} changed" for f in recorded if f in found and found[f] != recorded[f]),
               *(f"{f} missing" for f in recorded if f not in found),
               *(f"{f} added" for f in found if f not in recorded and Path(f).suffix in CHECKED)]
    if changes:
        return f"its files don't match apps.lock ({', '.join(changes)}): reinstall it (manage.py app remove, install)"
    return None


def _claims(*specs):
    """(kind, value) pairs a part holds that no other app may hold."""
    return {(kind, value) for spec in specs for kind in CLAIMS for value in spec.get(kind, ())}


def manifests(dirs=APP_DIRS):
    """Every app manifest found: apps/<id>/app.toml, in folder-name order."""
    return sorted((p for d in dirs if Path(d).is_dir() for p in Path(d).glob(f"*/{MANIFEST}")),
                  key=lambda p: (p.parent.name, str(p)))


def load(dirs=APP_DIRS, platform_file=PLATFORM_FILE, data=None):
    """The platform and the apps whose manifests are good, in load order: the built-in apps (in `dirs`) and, given
    a data folder ([paths] data), the apps installed there. Broken ones are skipped and logged."""
    loaded = read_platform(platform_file)
    skipped, candidates, ignored = {}, {}, []
    for path in manifests(dirs):
        app_id = path.parent.name
        if app_id in candidates or app_id in skipped:
            skipped[app_id] = f"{path}: a second app with the id {app_id!r}"
            candidates.pop(app_id, None)
            continue
        try:
            candidates[app_id] = read_app(path, loaded)
        except ManifestError as e:
            skipped[app_id] = f"{path}: {e}"
    if data is not None:
        mount(Path(data) / INSTALLED)
        try:
            lock, unreadable = read_lock(data), None
        except ManifestError as e:  # every installed app is skipped, not the start stopped
            lock, unreadable = {}, str(e)
        for path in manifests((Path(data) / INSTALLED,)):
            app_id = path.parent.name
            if app_id in candidates or app_id in skipped:
                ignored.append(f"{path.parent}: Nilaya has a built-in app with the id {app_id!r}")
                continue
            try:
                why = unreadable or tampered(path.parent, lock.get(app_id))
                if why:
                    raise ManifestError(why)
                candidates[app_id] = read_app(path, loaded, installed=True)
            except ManifestError as e:
                skipped[app_id] = f"{path}: {e}"

    # The claims of the platform (not its shared services), then of each app as it loads, requires first.
    owners = {claim: "the platform's" for claim in _claims(loaded.core, *loaded.apps.values(),
                                                           *loaded.integrations.values())}
    apps, integrations = {}, {}
    while True:
        ready = [a for a in candidates if all(r in apps or r in loaded.apps for r in candidates[a][0]["requires"])]
        if not ready:
            break
        app_id = ready[0]  # folder-name order among the apps whose requirements are in
        spec, its_integrations = candidates.pop(app_id)
        taken = sorted(f"{CLAIMS[kind]} {value!r} (already {owners[kind, value]})"
                       for kind, value in _claims(spec, *its_integrations.values()) if (kind, value) in owners)
        if taken:
            skipped[app_id] = f"its {'; '.join(taken)}"
            continue
        owners |= {claim: f"{app_id}'s" for claim in _claims(spec, *its_integrations.values())}
        apps[app_id], integrations = spec, integrations | its_integrations
    for app_id, (spec, _) in candidates.items():  # requirements missing, skipped or going round in a circle
        why = [f"{r} ({'skipped' if r in skipped else 'in a circle of requires' if r in candidates else 'not installed'})"
               for r in spec["requires"] if r not in apps and r not in loaded.apps]
        skipped[app_id] = f"requires {', '.join(why)}"

    for app_id, reason in skipped.items():
        log.warning("App %s skipped: %s", app_id, reason)
    for reason in ignored:
        log.warning("Installed app ignored: %s", reason)
    loaded.apps = {**loaded.apps, **apps}
    loaded.integrations = {**loaded.integrations, **integrations}
    loaded.skipped = dict(sorted(skipped.items()))
    loaded.ignored = ignored
    return loaded
