"""Apps: what's on and off, switching them, checking their manifests (nilaya/loader.py, nilaya/registry.py,
docs/APPS.md).

    manage.py app                                  # list: apps, integrations, shared services, skipped manifests
    manage.py app disable photos                   # switch an app off (or an integration: calendar.photos)
                                                   # Home and Notifications are the platform's: always on
    manage.py app enable photos calendar.photos    # back on
    manage.py app check                            # check every manifest, the code it names and its register; exit 1
                                                   # on problems
    manage.py app nginx                            # nginx rules for the apps that are off
    manage.py app manifest                         # write frontend/src/lib/app-manifest.json (make api-types)

enable and disable change only the `off = [...]` line of [apps] in nilaya.toml (adding it, or the section, if it
isn't there). A restart (Daphne, the Celery worker and beat) applies a change.
"""

import json
import sys
from importlib import import_module
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.module_loading import import_string

from nilaya import loader, registry
from nilaya.config import Config, set_apps_off
from nilaya.sdk import context

MANIFEST_JSON = Path(settings.REPO_DIR) / "frontend" / "src" / "lib" / "app-manifest.json"


def frontend_manifest(loaded=None):
    """What the React app is told about the apps (frontend/src/lib/app-manifest.json): every app and platform part
    (name, routes, menu entry), integration (name, the apps it requires) and shared service. The same on every
    server: what's off reaches the app in index.html (nilaya/spa.py)."""
    loaded = loaded or registry.LOADED
    return json.dumps({
        "apps": {a: {"name": s["name"], **({"core": True} if s.get("core") else {}), "routes": s.get("routes", []),
                     "nav": s.get("nav")} for a, s in loaded.apps.items()},
        "integrations": {i: {"name": s["name"], "app": s["app"], "requires": s["requires"]}
                         for i, s in loaded.integrations.items()},
        "shared": {name: {"name": s["name"], "used_by": s["used_by"]} for name, s in loaded.shared.items()},
    }, indent=2, ensure_ascii=False) + "\n"


class Command(BaseCommand):
    help = "List, enable or disable apps and integrations, check their manifests, print nginx rules for apps that are off"

    def add_arguments(self, parser):
        parser.add_argument("action", nargs="?", default="list",
                            choices=["list", "enable", "disable", "check", "nginx", "manifest"])
        parser.add_argument("names", nargs="*", help="apps (photos) or integrations (calendar.photos)")
        parser.add_argument("-o", "--output", default=str(MANIFEST_JSON), help="manifest: where to write it ('-': print)")

    def handle(self, *, action, names, output, **_):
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
        self.stdout.write(f"Wrote [apps] off in {config.path}. Restart Nilaya (Daphne, the Celery worker and beat) "
                          "to apply it.")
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
        if ignored:
            self.stdout.write(f"Ignored in [apps] off (no such app or integration, or it can't be switched off): "
                              f"{', '.join(ignored)}")

    def _check(self, ignored):
        """Every manifest read afresh and checked, the code each part names imported, and every app's register run
        (with everything on, into a record of its own: nilaya/sdk/context.py)."""
        loaded = loader.load()
        problems = [f"{name}: {reason}" for name, reason in loaded.skipped.items()]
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
                self.stdout.write(f"  ok       {name:<15} {spec['version']:<8} (nilaya {spec['nilaya']})")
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
