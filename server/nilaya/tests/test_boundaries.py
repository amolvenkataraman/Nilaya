"""Apps plug in through register(ctx) and services, never by importing each other, and the platform never imports an
app (docs/APPS.md, "Apps and each other"): so any built-in app can be switched off and everything else still works.

- An app's code (not its tests or migrations) imports only itself and the platform. Its integration modules may also
  import the apps their integration requires: the routers and URLs an integration lists in the manifest, and the
  modules an app loads with ctx.when. Imports inside functions and relative ones count too.
- The platform's code imports no app, except nilaya/port/ (copies v2's data into the apps' models) and seed_local
  (seeds demo data).
- Each app off, the others register without it; a register that fails skips its app (nilaya/sdk/context.py).
  test_apps.AppOffTests.test_each_app_off: the URL list, `manage.py app check` and the other apps' API with it off.
"""

import ast
import io
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from nilaya import registry
from nilaya.sdk import context, services

SERVER = Path(settings.BASE_DIR)
PLATFORM_MAY_IMPORT_APPS = ("nilaya/port/", "nilaya/management/commands/seed_local.py")
IMPORTERS = ("import_module", "import_string", "__import__")
SWITCHABLE_APPS = [a for a in registry.APPS if a in registry.SWITCHABLE]


def imports(path, root=SERVER):
    """(line, module) for every import in a Python file under root (server/), at any depth: relative ones resolved,
    `from apps import x` as apps.x, and import_module / import_string / __import__ of a literal name."""
    tree = ast.parse(path.read_text(), str(path))
    parts = list(path.relative_to(root).with_suffix("").parts)
    package = parts[:-1]  # what a relative import is relative to (an __init__ is in its own package)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            module = ".".join([*base, *([node.module] if node.module else [])])
            yield from ((node.lineno, f"{module}.{alias.name}" if module == "apps" else module) for alias in node.names)
        elif (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
              and isinstance(node.args[0].value, str)
              and getattr(node.func, "attr", getattr(node.func, "id", None)) in IMPORTERS):
            yield node.lineno, node.args[0].value.partition(":")[0]


def app_of(module):
    """The app a module belongs to ("apps.photos.models": photos), or None (the platform, a library)."""
    parts = module.split(".")
    return parts[1] if len(parts) > 1 and parts[0] == "apps" else None


def code(folder):
    """The Python files of a folder that run on a server: not tests, not migrations."""
    for path in sorted((SERVER / folder).rglob("*.py")):
        if not {"tests", "migrations"} & set(path.relative_to(SERVER).parts):
            yield path


def integration_modules():
    """{module: the apps it may import}: the routers and URLs integrations list in the manifests, and the modules
    apps load with ctx.when, each with the apps its integration requires."""
    found = {}
    for spec in registry.INTEGRATIONS.values():
        for key in ("api", "urls"):
            for target in spec.get(key, {}).values():
                found[target.rpartition(".")[0]] = set(spec["requires"])
    hooks, _ = context.collect(registry.Switches())
    for _, integration, module in hooks.when:
        found[module] = set(registry.INTEGRATIONS[integration]["requires"])
    return found


def boom(ctx):
    raise RuntimeError("the register broke")


class ImportTests(SimpleTestCase):
    def test_apps_import_only_themselves_and_the_platform(self):
        allowed, problems = integration_modules(), []
        for path in code("apps"):
            rel = path.relative_to(SERVER)
            if len(rel.parts) < 3:  # apps/__init__.py
                continue
            owner, module = rel.parts[1], ".".join(rel.with_suffix("").parts).removesuffix(".__init__")
            for line, name in imports(path):
                other = app_of(name)
                if other and other != owner and other not in allowed.get(module, ()):
                    problems.append(f"{rel}:{line} imports {name}")
        self.assertEqual(problems, [], "an app reaches another through services.get(...) or an integration module "
                                       "(docs/APPS.md, \"Apps and each other\")")

    def test_the_platform_imports_no_app(self):
        problems = [f"{path.relative_to(SERVER)}:{line} imports {name}" for path in code("nilaya")
                    if not str(path.relative_to(SERVER)).startswith(PLATFORM_MAY_IMPORT_APPS)
                    for line, name in imports(path) if name == "apps" or app_of(name)]
        self.assertEqual(problems, [], "the platform reaches the apps through what they register (ctx)")

    def test_the_scan_finds_every_kind_of_import(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "apps" / "garden" / "mod.py"
            path.parent.mkdir(parents=True)
            path.write_text("import apps.tasks.models\nfrom apps import photos\nfrom ..places import api_v2\n"
                            "def f():\n    from apps.contacts.service import X\n"
                            "    importlib.import_module('apps.habits.api')\n    import_string('apps.calendar.app:x')\n")
            found = {app_of(name) for _, name in imports(path, root=Path(d))}
        self.assertEqual(found, {"tasks", "photos", "places", "contacts", "habits", "calendar"})

    def test_integration_modules_are_known(self):
        found = integration_modules()
        self.assertEqual(found["apps.places.api_photos"], {"places", "photos"})
        self.assertEqual(found["apps.calendar.with_tasks"], {"calendar", "tasks"})


class RegisterTests(SimpleTestCase):
    def test_everything_on_registers_without_a_failure(self):
        hooks, failed = context.collect(registry.Switches())
        self.assertEqual(failed, {})
        self.assertEqual(set(hooks.guides), set(SWITCHABLE_APPS))
        self.assertEqual(set(hooks.feeds), registry.Switches().feeds)  # every feed kind has its builder
        self.assertEqual(hooks.services.keys(), context.HOOKS.services.keys())  # start() kept what they registered

    def test_an_app_off_still_keeps_its_rows_right(self):
        """Its tables are still there: references to places and contacts follow deletes and merges while it's off."""
        from nilaya.sdk import signals
        for app, expected in (("calendar", {signals.place_deleted, signals.contact_deleted, signals.contacts_merged}),
                              ("photos", {signals.contact_deleted, signals.contacts_merged})):
            with self.subTest(app=app):
                hooks, failed = context.collect(registry.Switches([app]))
                self.assertEqual(failed, {})
                kept = [(sig, receiver) for owner, sig, receiver, _ in hooks.kept if owner == app]
                self.assertEqual({sig for sig, _ in kept}, expected)  # and nothing else of the app's (photo cache etc.)
                self.assertNotIn(app, hooks.services)
        hooks, _ = context.collect(registry.Switches([]))
        self.assertEqual(hooks.kept, [])  # with everything on, they're ordinary receivers

    def test_each_app_off_registers_nothing_of_its_own_and_the_rest_register(self):
        for app in SWITCHABLE_APPS:
            with self.subTest(app=app):
                switches = registry.Switches([app])
                hooks, failed = context.collect(switches)
                self.assertEqual(failed, {})
                self.assertNotIn(app, hooks.guides)
                for name in (*hooks.services, *(j.app for j in hooks.jobs.values())):
                    self.assertTrue(switches.on(name), name)
                self.assertNotIn(app, {owner for owner, *_ in hooks.receivers})
                self.assertFalse(set(hooks.feeds) & set(registry.APPS[app].get("feeds", ())))
                with mock.patch.object(registry, "active", switches):
                    self.assertIsNone(services.get(app))
                    for name in registry.INTEGRATIONS:
                        if app in registry.INTEGRATIONS[name]["requires"]:
                            self.assertIsNone(services.get(name), name)

    def test_a_register_that_fails_skips_its_app_and_what_needs_it(self):
        with mock.patch.dict(registry.APPS["tasks"], register="nilaya.tests.test_boundaries:boom"), \
                self.assertLogs("nilaya.sdk.context", "ERROR") as logs:
            hooks, failed = context.collect(registry.Switches())
        self.assertIn("RuntimeError: the register broke", failed["tasks"])
        self.assertIn("App tasks", logs.output[0])
        self.assertNotIn("tasks", hooks.feeds)
        self.assertNotIn("calendar.tasks", hooks.services)  # its integration needs Tasks
        self.assertIn("calendar", hooks.services)  # the rest register

    def test_a_skipped_app_is_off_and_listed(self):
        with mock.patch.object(registry, "SKIPPED", {}), mock.patch.object(registry, "active", registry.Switches()), \
                override_settings(CELERY_BEAT_SCHEDULE=dict(settings.CELERY_BEAT_SCHEDULE)):
            registry.skip({"tasks": "its register (apps.tasks.app:register) failed: RuntimeError: no"})
            self.assertFalse(registry.on("tasks"))
            self.assertFalse(registry.on("calendar.tasks"))
            self.assertIn("tasks", registry.active.off)
            self.assertNotIn("task-reminders", settings.CELERY_BEAT_SCHEDULE)
            self.assertIsNone(services.get("tasks"))
            out = io.StringIO()
            call_command("app", "list", stdout=out)
        listed = out.getvalue()
        self.assertIn("off  tasks", listed)
        self.assertIn("tasks: its register (apps.tasks.app:register) failed", listed)
        self.assertEqual(listed.count("  tasks "), 1)

    def test_what_a_register_may_record(self):
        hooks = context.Hooks()
        ctx = context.Context("photos", hooks)
        with self.assertRaisesMessage(ValueError, "isn't in its manifest's"):
            ctx.feed("photos", lambda feed, request: "")
        with self.assertRaisesMessage(ValueError, "named after the app or one of its integrations"):
            ctx.service("contacts", object())
        with self.assertRaisesMessage(ValueError, "isn't one of its integrations"):
            ctx.when("calendar.photos", "apps.photos.with_calendar")
        ctx.service("photos.contacts", object())  # its own integration: fine
        with self.assertRaisesMessage(ValueError, "registers services another app has: photos.contacts"):
            context.Hooks(services={"photos.contacts": 1}).merge(hooks, "photos")
