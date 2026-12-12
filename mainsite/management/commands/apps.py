"""Switch apps and cross-app integrations on and off (Comptech/registry.py, docs/APPS.md).

    manage.py apps                                 # what's on and off
    manage.py apps disable photos                  # switch an app off (or an integration: calendar.photos)
                                                   # Home and Notifications are core: they can't be switched off
    manage.py apps enable photos calendar.photos   # back on
    manage.py apps nginx                           # nginx rules for the apps that are off

The switches live in apps.json next to site.json. A restart (Daphne, the Celery worker and beat) applies a change.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from Comptech import registry

PATH = settings.SECRETS_DIR / "apps.json"


class Command(BaseCommand):
    help = "List, enable or disable apps and integrations; print nginx rules for the apps that are off"

    def add_arguments(self, parser):
        parser.add_argument("action", nargs="?", default="list", choices=["list", "enable", "disable", "nginx"])
        parser.add_argument("names", nargs="*", help="apps (photos) or integrations (calendar.photos)")

    def handle(self, *, action, names, **_):
        off, unknown = registry.read(PATH)
        if action in ("enable", "disable"):
            if not names:
                raise CommandError(f"Name what to {action}: an app ({', '.join(registry.APPS)}) or an integration")
            bad = [n for n in names if n not in registry.KNOWN]
            if bad:
                raise CommandError(f"Not an app or integration: {', '.join(bad)} (manage.py apps lists them)")
            for n in names:
                if n in registry.SHARED:
                    raise CommandError(f"{n} isn't switched by itself: it's on while an app that uses it is on "
                                       f"({', '.join(registry.SHARED[n]['used_by'])}).")
                if n not in registry.SWITCHABLE:
                    raise CommandError(f"{registry.APPS[n]['label']} is part of Nilaya's core: it can't be switched off.")
            before = registry.Switches(off)
            off = sorted(set(off) | set(names)) if action == "disable" else [n for n in off if n not in names]
            registry.write(PATH, off)
            after = registry.Switches(off)
            self.stdout.write(f"Wrote {PATH}. Restart Nilaya (Daphne, the Celery worker and beat) to apply it.")
            if after.nginx() != before.nginx():
                self.stdout.write("nginx serves some of Photos' files itself: update its rules too (manage.py apps nginx).")
        elif action == "nginx":
            rules = registry.Switches(off).nginx()
            self.stdout.write(rules or "# Every app that nginx serves files for is on: no extra rules needed.")
            return
        self._list(registry.Switches(off), unknown)

    def _list(self, switches, unknown):
        self.stdout.write("Apps:")
        for name, spec in registry.APPS.items():
            core = "  (core: always on)" if spec.get("core") else ""
            self.stdout.write(f"  {'on ' if switches.on(name) else 'off'}  {name:<15} {spec['label']}{core}")
        self.stdout.write("Integrations (on while the apps they need are on, unless switched off):")
        for name, spec in registry.INTEGRATIONS.items():
            missing = [a for a in spec["requires"] if not switches.on(a)]
            note = f"  [needs {', '.join(missing)}]" if missing else ""
            self.stdout.write(f"  {'on ' if switches.on(name) else 'off'}  {name:<19} {spec['label']}{note}")
        self.stdout.write("Shared services (on while an app that uses them is on):")
        for name, spec in registry.SHARED.items():
            self.stdout.write(f"  {'on ' if switches.on(name) else 'off'}  {name:<15} {spec['label']}"
                              f"  [used by {', '.join(spec['used_by'])}]")
        if unknown:
            self.stdout.write(f"Ignored (not in this version, or can't be switched off): {', '.join(unknown)}")
