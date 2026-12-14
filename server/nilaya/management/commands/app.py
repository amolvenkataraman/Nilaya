"""Apps: what's on and off, switching them, checking their manifests (nilaya/loader.py, nilaya/registry.py,
docs/APPS.md).

    manage.py app                                  # list: apps, integrations, shared services, skipped manifests
    manage.py app disable photos                   # switch an app off (or an integration: calendar.photos)
                                                   # Home and Notifications are the platform's: always on
    manage.py app enable photos calendar.photos    # back on
    manage.py app check                            # check every manifest, the code it names and its register, and
                                                   # installed apps' files against apps.lock; exit 1 on problems
    manage.py app nginx                            # nginx rules for the apps that are off
    manage.py app manifest                         # write frontend/src/lib/app-manifest.json (make api-types)
    manage.py app install examples/bookmarks       # install an app (a folder, or a .zip of one) into [paths] data
    manage.py app remove bookmarks [--purge]       # remove an installed app; --purge: drop its tables too

enable and disable change only the `off = [...]` line of [apps] in nilaya.toml (adding it, or the section, if it
isn't there); install and remove <data>/apps/<id>/ and its entry in <data>/apps.lock (nilaya/installer.py). A restart
(Daphne, the Celery worker and beat) applies a change.
"""

import json
import sys
from importlib import import_module
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.module_loading import import_string

from nilaya import installer, loader, registry
from nilaya.config import Config, set_apps_off
from nilaya.sdk import context

MANIFEST_JSON = Path(settings.REPO_DIR) / "frontend" / "src" / "lib" / "app-manifest.json"
RESTART = "Restart Nilaya (Daphne, the Celery worker and beat) to apply it."


def frontend_manifest(loaded=None):
    """What the React app is told about the built-in apps (frontend/src/lib/app-manifest.json): every app and
    platform part (name, routes, menu entry), integration (name, the apps it requires) and shared service. The same
    on every server: what's off reaches the app in index.html (nilaya/spa.py). Apps installed into [paths] data
    differ from server to server, so they aren't in it."""
    loaded = loaded or registry.LOADED
    builtin = {a: s for a, s in loaded.apps.items() if not s.get("installed")}
    return json.dumps({
        "apps": {a: {"name": s["name"], **({"core": True} if s.get("core") else {}), "routes": s.get("routes", []),
                     "nav": s.get("nav")} for a, s in builtin.items()},
        "integrations": {i: {"name": s["name"], "app": s["app"], "requires": s["requires"]}
                         for i, s in loaded.integrations.items() if s["app"] in builtin},
        "shared": {name: {"name": s["name"], "used_by": s["used_by"]} for name, s in loaded.shared.items()},
    }, indent=2, ensure_ascii=False) + "\n"


class Command(BaseCommand):
    help = ("List, enable or disable apps and integrations, install or remove apps, check their manifests, print "
            "nginx rules for apps that are off")

    def add_arguments(self, parser):
        parser.add_argument("action", nargs="?", default="list",
                            choices=["list", "enable", "disable", "check", "nginx", "manifest", "install", "remove"])
        parser.add_argument("names", nargs="*", help="apps (photos) or integrations (calendar.photos); install: the "
                                                     "app's folder or .zip; remove: an installed app's id")
        parser.add_argument("-o", "--output", default=str(MANIFEST_JSON), help="manifest: where to write it ('-': print)")
        parser.add_argument("--purge", action="store_true", help="remove: drop the app's tables too (its data is gone)")

    def handle(self, *, action, names, output, purge, **_):
        if action in ("install", "remove"):
            if len(names) != 1:
                raise CommandError(f"manage.py app {action} takes one "
                                   f"{'folder or .zip' if action == 'install' else 'installed app id'}")
            return self._install(names[0]) if action == "install" else self._remove(names[0], purge)
        if purge:
            raise CommandError("--purge goes with remove")
        config = Config(settings.CONFIG.path)  # as the file is now, not as it was at start-up
        off, ignored = registry.read(config)
        if action in ("enable", "disable"):
            self._switch(config, action, names, off)
            config = Config(config.path)
            off, ignored = registry.read(config)
        elif action == "nginx":
            rules = registry.Switches(off).nginx()
            self.stdout.write(rules or "# Every app that nginx serves files for is on: no extra rules needed.")
            return
        elif action == "check":
            return self._check(ignored)
        elif action == "manifest":
            text = frontend_manifest()
            if output == "-":
                sys.stdout.write(text)
            else:
                Path(output).write_text(text)
                self.stdout.write(f"Wrote {output}")
            return
        self._list(registry.Switches(off), ignored)

    def _switch(self, config, action, names, off):
        if not names:
            raise CommandError(f"Name what to {action}: an app ({', '.join(registry.SWITCHABLE & set(registry.APPS))}) "
                               "or an integration")
        bad = [n for n in names if n not in registry.KNOWN]
        if bad:
            raise CommandError(f"Not an app or integration: {', '.join(bad)} (manage.py app lists them)")
        for n in names:
            if n in registry.SHARED:
                raise CommandError(f"{n} isn't switched by itself: it's on while an app that uses it is on "
                                   f"({', '.join(registry.SHARED[n]['used_by'])}).")
            if n not in registry.SWITCHABLE:
                raise CommandError(f"{registry.APPS[n]['name']} is part of Nilaya's platform: it can't be switched off.")
        listed = config.data.get("apps", {}).get("off", [])  # as written, names this version ignores included
        new = ([*listed, *(n for n in dict.fromkeys(names) if n not in listed)] if action == "disable"
               else [n for n in listed if n not in names])
        if new == listed:
            self.stdout.write(f"Nothing to change: {', '.join(names)} {'is' if len(names) == 1 else 'are'} already "
                              f"{'off' if action == 'disable' else 'on'} in {config.path}.")
            return
        set_apps_off(config.path, new)
        self.stdout.write(f"Wrote [apps] off in {config.path}. {RESTART}")
        if registry.Switches(new).nginx() != registry.Switches(off).nginx():
            self.stdout.write("nginx serves some of these files itself: update its rules too (manage.py app nginx).")
        for n in names:
            if action == "enable" and n in registry.SKIPPED:
                self.stdout.write(f"{n} stays off while its manifest is skipped: {registry.SKIPPED[n]}")

    def _list(self, switches, ignored):
        self.stdout.write("Apps:")
        for name, spec in registry.APPS.items():
            if name in registry.SKIPPED:  # its register failed: listed with the skipped manifests below
                continue
            missing = [a for a in spec.get("requires", ()) if not switches.on(a)]
            note = ("  (platform: always on)" if spec.get("core") else
                    f"  [needs {', '.join(missing)}]" if missing and name not in switches.off_requested else "")
            note += f"  (installed {spec['version']}: {spec['folder']})" if spec.get("installed") else ""
            self.stdout.write(f"  {'on ' if switches.on(name) else 'off'}  {name:<15} {spec['name']}{note}")
        for name in registry.SKIPPED:
            self.stdout.write(f"  off  {name:<15} (skipped: see below)")
        self.stdout.write("Integrations (on while the apps they need are on, unless switched off):")
        for name, spec in registry.INTEGRATIONS.items():
            missing = [a for a in spec["requires"] if not switches.on(a)]
            note = f"  [needs {', '.join(missing)}]" if missing else ""
            self.stdout.write(f"  {'on ' if switches.on(name) else 'off'}  {name:<19} {spec['name']}{note}")
        self.stdout.write("Shared services (on while an app that uses them is on):")
        for name, spec in registry.SHARED.items():
            self.stdout.write(f"  {'on ' if switches.on(name) else 'off'}  {name:<15} {spec['name']}"
                              f"  [used by {', '.join(spec['used_by'])}]")
        if registry.SKIPPED:
            self.stdout.write("Skipped (a problem in the manifest or the register; manage.py app check):")
            for name, reason in registry.SKIPPED.items():
                self.stdout.write(f"  {name}: {reason}")
        for reason in registry.LOADED.ignored:
            self.stdout.write(f"Installed, but not loaded: {reason}")
        if ignored:
            self.stdout.write(f"Ignored in [apps] off (no such app or integration, or it can't be switched off): "
                              f"{', '.join(ignored)}")

    def _install(self, source):
        data = Path(settings.DATA_DIR)
        try:
            spec = installer.install(source, data)
            self.stdout.write(f"Installed {spec['name']} {spec['version']} into {spec['folder']} (recorded in "
                              f"{data / loader.LOCK}).")
        except installer.InstallError as e:
            raise CommandError(str(e)) from None
        try:
            installer.migrate(spec["id"], data, stdout=self.stdout)
        except Exception as e:
            raise CommandError(f"{spec['id']} is installed, but its tables couldn't be made ({type(e).__name__}: {e}). "
                               f"Fix that and run manage.py migrate {spec['id']}, or manage.py app remove "
                               f"{spec['id']} --purge.") from None
        self.stdout.write(RESTART)
        if "module" in spec:
            self.stdout.write(f"Then run manage.py collectstatic for its web files (/static/apps/{spec['id']}/).")

    def _remove(self, app_id, purge):
        data = Path(settings.DATA_DIR)
        try:
            installer.remove(app_id, data, purge=purge, stdout=self.stdout)
        except installer.InstallError as e:
            raise CommandError(str(e)) from None
        self.stdout.write(f"Removed {app_id} from {data / loader.INSTALLED}. " + (
            "Its tables are gone." if purge else
            "Its tables are kept, with its data: installing it again brings them back (to drop them, install it again "
            "and remove it with --purge)."))
        self.stdout.write(RESTART)

    def _check(self, ignored):
        """Every manifest read afresh and checked, the code each part names imported, and every app's register run
        (with everything on, into a record of its own: nilaya/sdk/context.py)."""
        data = Path(settings.DATA_DIR) if registry.INSTALLED_TOO else None  # as start-up reads them (registry.py)
        loaded = loader.load(data=data)
        problems = [f"{name}: {reason}" for name, reason in loaded.skipped.items()]
        problems += [f"installed, but not loaded: {reason}" for reason in loaded.ignored]
        try:
            problems += [f"{name}: apps.lock lists it, but {data / loader.INSTALLED / name} is gone "
                         f"(manage.py app remove {name})" for name in (loader.read_lock(data) if data else ())
                         if not (data / loader.INSTALLED / name).is_dir()]
        except loader.ManifestError as e:
            problems.append(str(e))
        parts = {"the core": loaded.core, **loaded.apps, **loaded.shared, **loaded.integrations}
        for name, spec in parts.items():
            modules = [*spec.get("tasks", ()), *([spec["package"]] if "package" in spec else ())]
            objects = [target for key in ("api", "urls", "local_files") for target in spec.get(key, {}).values()]
            if "register" in spec:
                objects.append(spec["register"].replace(":", "."))
            for target, load in (*((m, import_module) for m in modules), *((o, import_string) for o in objects)):
                try:
                    load(target)
                except Exception as e:  # anything that stops it loading: ImportError, SyntaxError, ...
                    problems.append(f"{name}: {target} can't be imported ({type(e).__name__}: {e})")
        _, failed = context.collect(registry.Switches())
        problems += [f"{name}: {reason}" for name, reason in failed.items()]
        self.stdout.write(f"Platform {loaded.version} (nilaya/platform.toml): ok")
        for name, spec in loaded.apps.items():
            if not spec.get("core"):
                where = "  installed, files match apps.lock" if spec.get("installed") else ""
                self.stdout.write(f"  ok       {name:<15} {spec['version']:<8} (nilaya {spec['nilaya']}){where}")
        for name in loaded.skipped:
            self.stdout.write(f"  skipped  {name}")
        if ignored:
            self.stdout.write(f"Note: [apps] off in {settings.CONFIG.path} names what isn't here or can't be switched "
                              f"off, and is ignored: {', '.join(ignored)}")
        if problems:
            for p in problems:
                self.stderr.write(f"Problem: {p}")
            raise CommandError(f"{len(problems)} problem{'s' if len(problems) > 1 else ''} in the app manifests")
        self.stdout.write("Every manifest is good.")
