"""App switches (nilaya/registry.py, docs/APPS.md): the manifests and [apps] in nilaya.toml, every app switched off and every
app on alone (its URLs, API, guide, feeds, pages, files and admin 404, its scopes are refused, its beat entries and
tasks aren't scheduled, the rest still works), each cross-app integration switched off cleanly, the core apps always
on, and placewise on while an app that uses it is."""

import datetime
import io
import json
import re
import sys
import tempfile
import types
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib import admin
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import clear_url_caches
from django.utils import timezone

from nilaya import registry
from nilaya.config import Config, ConfigError
from nilaya.testing import built_app
from nilaya.users.models import User

ALL_APPS = [a for a in registry.APPS if a in registry.SWITCHABLE]  # Home and Notifications are core: always on
CORE_APPS = set(registry.APPS) - set(ALL_APPS)
# One cheap signed-in GET per app (200 for a new user), and the page it opens at.
SMOKE = {
    "calendar": "/api/v3/calendar/calendars",
    "tasks": "/api/v3/tasks/overview",
    "habits": "/api/v3/habits/",
    "contacts": "/api/v3/contacts/",
    "photos": "/api/v3/photos/summary",
    "places": "/api/v3/places/groups",
    "notifications": "/api/v3/notifications/unread-count",
}
_URLCONFS = {}


def config(folder, text):
    """A nilaya.toml with this text in a folder, read as start-up reads it."""
    path = Path(folder) / "nilaya.toml"
    path.write_text(text)
    return Config(path)


def urlconf(switches):
    """A URL module built for these switches (as nilaya/urls.py is at start-up), registered once per choice."""
    key = tuple(sorted(switches.off))
    if key not in _URLCONFS:
        from nilaya.urls import build
        name = f"nilaya._test_urls_{len(_URLCONFS)}"
        module = types.ModuleType(name)
        module.urlpatterns = build(switches)
        sys.modules[name] = module
        _URLCONFS[key] = name
    return _URLCONFS[key]


def page_apps(page):
    """What a page tells the app is on: its JSON block (nilaya/spa.py apps_json)."""
    m = re.search(r'<script id="nilaya-apps" type="application/json">(.*?)</script>', page)
    return json.loads(m[1])


@contextmanager
def switched(*off):
    """Run as a server would with `off` switched off: its URL list, and registry.active for every check."""
    switches = registry.Switches(off)
    urls = urlconf(switches)  # before the switch below: built as start-up builds it
    with mock.patch.object(registry, "active", switches), override_settings(ROOT_URLCONF=urls):
        clear_url_caches()
        try:
            yield switches
        finally:
            clear_url_caches()


class RegistryTests(SimpleTestCase):
    def test_every_part_points_at_real_code(self):
        from django.utils.module_loading import import_string
        everything = registry.Switches()
        for _, dotted in (*everything.routers, *everything.urls, *everything.local_files):
            import_string(dotted)
        for package in everything.task_packages:
            __import__(f"{package}.tasks")
        for spec in registry.INTEGRATIONS.values():
            self.assertTrue(set(spec["requires"]) <= set(registry.APPS), spec)
        from nilaya.feeds.models import Feed
        self.assertEqual(everything.feeds, {kind for kind, _ in Feed.KINDS})

    def test_every_django_app_belongs_to_the_core_or_an_app(self):
        from django.apps import apps
        owned = set(registry.CORE["django"]) | {name for spec in registry.APPS.values() for name in spec.get("django", ())}
        ours = {c.label for c in apps.get_app_configs()
                if Path(c.path).is_relative_to(settings.BASE_DIR) and "site-packages" not in Path(c.path).parts}
        self.assertLessEqual(ours, owned)

    def test_every_beat_entry_belongs_to_a_part(self):
        self.assertEqual(set(settings.CELERY_BEAT_SCHEDULE), registry.beat_names())  # a test run has everything on
        with self.assertRaisesMessage(ValueError, "new-thing"):
            registry.Switches().schedule({"new-thing": {}})

    def test_everything_is_on_by_default_and_in_tests(self):
        self.assertTrue(registry.active.everything)
        self.assertEqual(registry.active.off, [])
        self.assertIsNone(registry.active.off_route)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(registry.read(config(d, '[site]\ndebug = true\n')), ([], []))  # no [apps]: all on

    def test_read_the_switches_from_nilaya_toml(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(registry, "active"):  # load() sets it
            c = config(d, '[apps]\noff = ["photos", "faces"]\n')
            with self.assertLogs("nilaya.registry", "WARNING") as logs:
                self.assertEqual(registry.read(c), (["photos"], ["faces"]))  # unknown names are ignored, not fatal
                with mock.patch.object(sys, "argv", ["manage.py", "runserver"]):
                    self.assertEqual(registry.load(c, Path(d)).off[0], "photos")
            self.assertIn("faces", logs.output[0])
            with mock.patch.object(sys, "argv", ["manage.py", "test"]):
                self.assertTrue(registry.load(c, Path(d)).everything)
            with self.assertRaises(ConfigError):
                registry.read(config(d, '[apps]\noff = "photos"\n'))

    def test_an_old_apps_json_stops_the_start_until_its_list_is_in_nilaya_toml(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(registry, "active"):
            (Path(d) / "apps.json").write_text('{"off": ["photos"]}')
            with self.assertRaisesMessage(ConfigError, "Move its list there"):
                registry.load(config(d, "[site]\n"), Path(d))
            with mock.patch.object(sys, "argv", ["manage.py", "runserver"]):  # once moved, apps.json is ignored
                self.assertEqual(registry.load(config(d, '[apps]\noff = ["tasks"]\n'), Path(d)).off[0], "tasks")

    def test_integrations_follow_the_apps_they_need(self):
        s = registry.Switches(["photos"])
        self.assertFalse(s.on("photos"))
        self.assertFalse(s.on("calendar.photos"))
        self.assertFalse(s.on("places.photos"))
        self.assertFalse(s.on("photos.contacts"))
        self.assertTrue(s.on("calendar.tasks"))
        self.assertEqual(s.off, ["photos", "calendar.photos", "photos.contacts", "places.photos"])  # load order
        s = registry.Switches(["calendar.photos"])
        self.assertTrue(s.on("photos"))
        self.assertFalse(s.on("calendar.photos"))
        with self.assertRaises(KeyError):
            s.on("faces")

    def test_derived_lists(self):
        s = registry.Switches(["photos"])
        self.assertNotIn("photos", s.scopes)
        self.assertIn("me", s.scopes)
        self.assertNotIn("photos", s.task_packages)
        reminders = ["calendar.reminders", "tasks.reminders"]
        self.assertNotIn("calendar-reminders", registry.Switches([*reminders, "calendar.tasks"]).beat)
        self.assertIn("calendar-reminders", registry.Switches(reminders).beat)  # deadlines still become tasks
        self.assertTrue(s.off_route.match("/photos"))
        self.assertTrue(s.off_route.match("/shared/album/x"))
        self.assertFalse(s.off_route.match("/photosynthesis"))
        self.assertFalse(s.off_route.match("/calendar"))

    def test_nginx_rules_and_local_files_refuse_the_same(self):
        self.assertEqual(registry.Switches().nginx(), "")
        self.assertIsNone(registry.Switches().off_files)
        s = registry.Switches(["photos"])
        for pattern in registry.APPS["photos"]["nginx"]:
            self.assertIn(f'location ~ "{pattern}" {{ return 404; }}', s.nginx())
        self.assertTrue(s.off_files.match(f"{settings.MEDIA_URL}photos/album/1/a.jpg"))
        self.assertFalse(s.off_files.match(f"{settings.MEDIA_URL}users/profile_pictures/a.jpg"))

    def test_core_apps_are_always_on(self):
        s = registry.Switches(["home", "notifications", "photos"])
        self.assertTrue(s.on("home") and s.on("notifications"))
        self.assertEqual(s.off_requested, {"photos"})
        with tempfile.TemporaryDirectory() as d:
            c = config(d, '[apps]\noff = ["notifications", "photos", "placewise"]\n')
            self.assertEqual(registry.read(c), (["photos"], ["notifications", "placewise"]))

    def test_placewise_is_on_while_an_app_that_uses_it_is(self):
        self.assertEqual(registry.SHARED["placewise"]["used_by"], ["places", "photos"])
        for off, on in (([], True), (["places"], True), (["photos"], True), (["places", "photos"], False)):
            s = registry.Switches(off)
            self.assertEqual(s.on("placewise"), on, off)
            self.assertEqual("placewise" in s.off, not on, off)
            self.assertEqual(("/places/", "nilaya.geo.api.router") in s.routers, on, off)

    def test_admin_owners(self):
        from apps.habits.models import Habit
        from apps.calendar.models import Event
        from apps.tasks.models import Task
        tasks_off = registry.Switches(["tasks"])
        self.assertTrue(tasks_off.admin_hidden(Task))
        self.assertFalse(tasks_off.admin_hidden(Event))
        self.assertTrue(registry.Switches(["calendar"]).admin_hidden(Event))
        self.assertFalse(registry.Switches(["calendar"]).admin_hidden(Task))
        self.assertFalse(tasks_off.admin_hidden(Habit))
        self.assertFalse(tasks_off.admin_hidden(User))


NILAYA_TOML = """\
# This server's settings.
[site]
url = "https://example.org"   # keep me

[apps]   # switches
# What's off:
off = [
  "habits",  # not used here
]  # see docs/APPS.md
other = 1

[photos]
index_on_ingest = false
"""


class CommandTests(SimpleTestCase):
    def run_command(self, path, *args):
        out = io.StringIO()
        with override_settings(CONFIG=Config(path)):
            call_command("app", *args, stdout=out, stderr=io.StringIO())
        return out.getvalue()

    def test_list_enable_disable_nginx(self):
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as d:
            path = config(d, "[site]\ndebug = true\n").path
            self.assertIn("on   photos", self.run_command(path))
            self.assertEqual(path.read_text(), "[site]\ndebug = true\n")
            out = self.run_command(path, "disable", "photos", "calendar.tasks")
            self.assertIn("manage.py app nginx", out)
            self.assertIn("off  photos", out)
            self.assertIn("[needs photos]", out)
            self.assertEqual(path.read_text(), '[site]\ndebug = true\n\n[apps]\noff = ["photos", "calendar.tasks"]\n')
            self.assertIn("return 404", self.run_command(path, "nginx"))
            self.run_command(path, "enable", "photos")
            self.assertEqual(Config(path).data["apps"]["off"], ["calendar.tasks"])
            with self.assertRaises(CommandError):
                self.run_command(path, "disable", "faces")
            with self.assertRaisesMessage(CommandError, "Notifications is part of Nilaya's platform"):
                self.run_command(path, "disable", "notifications")
            with self.assertRaisesMessage(CommandError, "Home is part of Nilaya's platform"):
                self.run_command(path, "disable", "home")
            with self.assertRaisesMessage(CommandError, "on while an app that uses it is on (places, photos)"):
                self.run_command(path, "disable", "placewise")
            self.assertEqual(Config(path).data["apps"]["off"], ["calendar.tasks"])
            with self.assertRaises(CommandError):
                self.run_command(path, "disable")

    def test_enable_and_disable_change_only_the_off_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = config(d, NILAYA_TOML).path
            self.run_command(path, "disable", "photos", "calendar.photos")
            off_line = 'off = ["habits", "photos", "calendar.photos"]  # see docs/APPS.md\n'
            start, end = NILAYA_TOML.index("off = ["), NILAYA_TOML.index("other = 1")
            self.assertEqual(path.read_text(), NILAYA_TOML[:start] + off_line + NILAYA_TOML[end:])
            self.run_command(path, "enable", "habits", "photos", "calendar.photos")
            self.assertEqual(path.read_text(), NILAYA_TOML[:start] + "off = []  # see docs/APPS.md\n" + NILAYA_TOML[end:])
            self.assertEqual(Config(path).data["apps"], {"off": [], "other": 1})
            # A section without the line gets it under its header; names this version doesn't know are kept.
            path.write_text("[apps]\nother = 1\n[site]\n")
            self.run_command(path, "disable", "tasks")
            self.assertEqual(path.read_text(), '[apps]\noff = ["tasks"]\nother = 1\n[site]\n')
            path.write_text('[apps]\noff = ["faces"]\n')
            self.run_command(path, "disable", "tasks")
            self.assertEqual(path.read_text(), '[apps]\noff = ["faces", "tasks"]\n')

    def test_check(self):
        out = self.run_command(settings.CONFIG.path, "check")
        self.assertIn("Every manifest is good.", out)
        self.assertIn("ok       calendar", out)
        from django.core.management.base import CommandError
        from nilaya import loader
        broken = loader.Loaded(version="3.0.0", core={}, apps={}, integrations={}, shared={},
                               skipped={"habits": "apps/habits/app.toml: missing name"})
        with mock.patch.object(loader, "load", return_value=broken), \
                self.assertRaisesMessage(CommandError, "1 problem in the app manifests"):
            self.run_command(settings.CONFIG.path, "check")

    def test_the_apps_manifest_the_react_app_reads_is_current(self):
        from nilaya.management.commands.app import MANIFEST_JSON, frontend_manifest
        self.assertEqual(MANIFEST_JSON.read_text(), frontend_manifest(), f"{MANIFEST_JSON} is stale: run `make api-types`")


class SignedIn(TestCase):
    def setUp(self):
        self.enterContext(built_app())
        self.user = User.objects.create_user("kim", password="pw", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)

    def get(self, path, **kw):
        return self.client.get(path, **kw)

    def post(self, path, body):
        return self.client.post(path, body, content_type="application/json")


class AppOffTests(SignedIn):
    def assert_gone(self, app, switches):
        spec = registry.APPS[app]
        if app in SMOKE:
            self.assertEqual(self.get(SMOKE[app]).status_code, 404, app)
            self.assertEqual(self.get(f"/api/v3/{app}/guide.md").status_code, 404, app)
        for route in spec.get("routes", ()):
            self.assertEqual(self.get(f"/{route}").status_code, 404, route)
            self.assertEqual(self.get(f"/{route}/anything").status_code, 404, route)
        for scope in spec.get("scopes", ()):
            r = self.post("/api/v3/keys/", {"name": "k", "scopes": [f"{scope}:read"]})
            self.assertEqual(r.status_code, 400, scope)
            self.assertNotIn(scope, {a["app"] for a in self.get("/api/v3/keys/apps").json()})
        for name in spec.get("beat", ()):
            self.assertNotIn(name, switches.schedule(settings.CELERY_BEAT_SCHEDULE))
        for kind in spec.get("feeds", ()):
            self.assertEqual(self.post("/api/v3/feeds/", {"kind": kind, "name": "x"}).status_code, 404)
        owned = [m for m in admin.site._registry if registry.owner(m) == app]
        for model in owned:
            self.assertEqual(self.get(f"/admin/{model._meta.app_label}/{model._meta.model_name}/").status_code, 404, model)
        for route in spec.get("urls", ()):
            self.assertEqual(self.get("/" + route.split("<")[0] + "x/y.jpg").status_code, 404, route)

    def test_each_app_off(self):
        """Any app can be switched off and everything else still works (nilaya/tests/test_boundaries.py: no app
        imports another, and the others register without it)."""
        for app in ALL_APPS:
            with self.subTest(app=app), switched(app) as switches:
                self.assert_gone(app, switches)
                call_command("app", "check", stdout=io.StringIO())  # raises CommandError on a problem
                page = self.get("/settings").content.decode()
                on = page_apps(page)
                self.assertEqual([a["id"] for a in on["apps"]], list(switches.apps))
                self.assertNotIn(app, [a["id"] for a in on["apps"]])
                self.assertEqual(on["integrations"], list(switches.integrations))
                self.assertEqual(on["shared"], list(switches.shared))
                for other in SMOKE:
                    if other != app:
                        self.assertEqual(self.get(SMOKE[other]).status_code, 200, f"{other} with {app} off")
                self.assertEqual(self.get("/api/v3/me").status_code, 200)
                self.assertEqual(self.get("/admin/").status_code, 200)

    def test_an_app_switched_off_in_nilaya_toml_is_unmounted(self):
        """The whole way, as a server starts: [apps] off in nilaya.toml, registry.load(), the URL list."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sys, "argv", ["manage.py", "runserver"]), \
                mock.patch.object(registry, "active"):
            switches = registry.load(config(d, '[apps]\noff = ["photos"]\n'), Path(d))
            self.assertIs(registry.active, switches)
            with override_settings(ROOT_URLCONF=urlconf(switches)):
                clear_url_caches()
                self.assert_gone("photos", switches)
                self.assertEqual(self.get(SMOKE["calendar"]).status_code, 200)
                on = page_apps(self.get("/settings").content.decode())
                self.assertNotIn("photos", [a["id"] for a in on["apps"]])
                for gone in ("calendar.photos", "photos.contacts", "places.photos"):
                    self.assertNotIn(gone, on["integrations"])
            clear_url_caches()

    def test_only_one_app_on(self):
        for app in ALL_APPS:
            others = [a for a in ALL_APPS if a != app]
            with self.subTest(app=app), switched(*others) as switches:
                if app in SMOKE:
                    self.assertEqual(self.get(SMOKE[app]).status_code, 200, app)
                for route in registry.APPS[app].get("routes", ()):
                    self.assertEqual(self.get(f"/{route}").status_code, 200, route)
                for other in others:
                    self.assert_gone(other, switches)
                for i in switches.integrations:  # only those between the core apps and this one
                    self.assertLessEqual(set(registry.INTEGRATIONS[i]["requires"]), CORE_APPS | {app}, i)
                self.assertEqual(self.get("/").status_code, 200)
                self.assertEqual(self.get("/api/v3/me").status_code, 200)
                self.assertEqual(self.get("/api/v3/openapi.json").status_code, 200)

    def test_all_on_lists_everything_and_everything_answers(self):
        on = page_apps(self.get("/settings").content.decode())
        self.assertEqual({a["id"] for a in on["apps"]}, set(registry.APPS))
        self.assertEqual(set(on["integrations"]), set(registry.INTEGRATIONS))
        self.assertEqual(set(on["shared"]), set(registry.SHARED))
        for path in SMOKE.values():
            self.assertEqual(self.get(path).status_code, 200, path)

    def test_a_key_for_an_app_that_is_switched_off_grants_nothing(self):
        r = self.post("/api/v3/keys/", {"name": "k", "scopes": ["photos:read", "tasks:read"]})
        token = r.json()["token"]
        key_id = r.json()["key"]["id"]
        self.client.logout()
        auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
        self.assertEqual(self.get("/api/v3/photos/summary", **auth).status_code, 200)
        with switched("photos"):
            self.assertEqual(self.get("/api/v3/photos/summary", **auth).status_code, 404)
            self.assertEqual(self.get("/api/v3/tasks/overview", **auth).status_code, 200)
            self.client.force_login(self.user)
            # Editing the key keeps its scope for when Photos is back.
            r = self.client.patch(f"/api/v3/keys/{key_id}", {"name": "renamed", "scopes": ["tasks:write"]},
                                  content_type="application/json")
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(sorted(r.json()["scopes"]), ["photos:read", "tasks:write"])

    def test_a_feed_of_an_app_that_is_off_is_gone(self):
        r = self.post("/api/v3/feeds/", {"kind": "tasks", "name": "Phone"})
        path = "/" + r.json()["url"].split("://", 1)[-1].split("/", 1)[1]
        self.assertEqual(self.get(path).status_code, 200)
        with switched("tasks"):
            self.assertEqual(self.get(path).status_code, 404)
            self.assertEqual(self.get("/api/v3/feeds/").json(), [])
        with switched("calendar", "tasks"):
            self.assertEqual(self.get(path).status_code, 404)  # no feed app on: /feeds/ isn't mounted at all

    def test_photo_files_are_not_served(self):
        with switched("photos"):
            for p in ("/photo_view/abc/x.heic", "/photo_clip/abc/x.jpg", "/photo_cdn/abc/x.jpg", "/private/abc/photo_cache/x.jpg"):
                self.assertEqual(self.get(p).status_code, 404, p)

    def test_the_dev_server_serves_no_uploads_of_an_app_that_is_off(self):
        from nilaya.urls import build
        album, picture = "photos/album/1/cover.jpg", "users/profile_pictures/kim.jpg"
        with tempfile.TemporaryDirectory() as media:
            for name in (album, picture):
                (Path(media) / name).parent.mkdir(parents=True)
                (Path(media) / name).write_bytes(b"x")
            for off, photo in (((), 200), (("photos",), 404)):
                module = types.ModuleType(f"nilaya._test_media_{photo}")
                with override_settings(DEBUG=True, MEDIA_ROOT=media):  # static() mounts uploads only with DEBUG
                    module.urlpatterns = build(registry.Switches(off))
                sys.modules[module.__name__] = module
                with override_settings(ROOT_URLCONF=module.__name__, MEDIA_ROOT=media):
                    clear_url_caches()
                    self.assertEqual(self.get(settings.MEDIA_URL + album).status_code, photo, off)
                    for sneaky in ("/" + album, "users/../" + album):  # serve() normalises: so does the check
                        self.assertEqual(self.get(settings.MEDIA_URL + sneaky).status_code, photo, (off, sneaky))
                    self.assertEqual(self.get(settings.MEDIA_URL + picture).status_code, 200, off)
            clear_url_caches()

    def test_place_search_while_an_app_that_uses_placewise_is_on(self):
        from nilaya.geo import service
        search = "/api/v3/places/geocode?q=Toronto"
        with mock.patch.object(service, "_client") as client:
            client.return_value.find.return_value = []
            for off in ((), ("places",), ("photos",)):
                with switched(*off):
                    self.assertEqual(self.get(search).status_code, 200, off)
            with switched("places", "photos"):
                self.assertEqual(self.get(search).status_code, 404)
                self.assertNotIn("placewise", self.get("/api/v3/maintenance/jobs").json()["services"])
                calls = client.call_count
                with self.assertRaises(service.Unavailable):
                    service.lookup(43.6, -79.4)
                self.assertEqual(client.call_count, calls)  # never contacted


class IntegrationTests(SignedIn):
    def setUp(self):
        super().setUp()
        self.cal = self.post("/api/v3/calendar/calendars", {"name": "Home"}).json()["id"]
        start = timezone.now() + datetime.timedelta(hours=2)
        self.event_body = {"calendar_id": self.cal, "name": "Dentist", "start_at": start.isoformat(),
                           "end_at": (start + datetime.timedelta(hours=1)).isoformat()}

    def test_calendar_tasks(self):
        from apps.tasks.models import Task
        Task.objects.create(owner=self.user, title="Pay rent", due_at=timezone.now() + datetime.timedelta(hours=3))
        event = self.post("/api/v3/calendar/events", self.event_body).json()
        kinds = {i["kind"] for i in self.get("/api/v3/calendar/agenda?include_overdue=true").json()}
        self.assertIn("task", kinds)
        self.assertIsNotNone(self.get("/api/v3/calendar/insights").json()["tasks"])
        with switched("calendar.tasks"):
            kinds = {i["kind"] for i in self.get("/api/v3/calendar/agenda?include_overdue=true").json()}
            self.assertNotIn("task", kinds)
            self.assertIsNone(self.get("/api/v3/calendar/insights").json()["tasks"])
            self.assertEqual(self.client.post(f"/api/v3/tasks/from-event/{event['id']}").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v3/tasks/from-event/{event['id']}").status_code, 201)

    def test_calendar_photos(self):
        self.assertIsNotNone(self.get("/api/v3/calendar/insights").json()["photos"])
        with switched("calendar.photos"):
            self.assertIsNone(self.get("/api/v3/calendar/insights").json()["photos"])
        with switched("photos"):
            self.assertIsNone(self.get("/api/v3/calendar/insights").json()["photos"])

    def test_calendar_places(self):
        group = self.post("/api/v3/places/groups", {"name": "Mine"}).json()["id"]
        place = self.post("/api/v3/places/", {"group_id": group, "name": "Clinic", "latitude": 43.4,
                                             "longitude": -80.5}).json()["id"]
        made = self.post("/api/v3/calendar/events", {**self.event_body, "place_ref": place}).json()
        self.assertEqual(made["place"]["name"], "Clinic")
        with switched("places"):
            shown = self.get(f"/api/v3/calendar/events/{made['id']}").json()
            self.assertIsNone(shown["place"])
            other = self.post("/api/v3/calendar/events", {**self.event_body, "place_ref": place})
            self.assertEqual(other.status_code, 201)
            self.assertIsNone(other.json()["place"])

    def test_calendar_contacts(self):
        from apps.contacts.models import Contact
        person = Contact.objects.create(owner=self.user, first_name="Ana")
        event = self.post("/api/v3/calendar/events", self.event_body).json()
        url = f"/api/v3/calendar/events/{event['id']}/attendees"
        self.assertEqual(self.post(url, {"contact_ref": str(person.id)}).status_code, 201)
        with switched("calendar.contacts"):
            self.assertEqual(self.post(url, {"contact_ref": str(person.id)}).status_code, 400)
            self.assertEqual(self.post(url, {"name": "Bo", "email": "bo@example.com"}).status_code, 201)

    def test_merging_contacts_keeps_their_calendar_attendance(self):
        from apps.calendar.models import Attendee
        from apps.contacts.models import Contact
        keep = Contact.objects.create(owner=self.user, first_name="Ana")
        dup = Contact.objects.create(owner=self.user, first_name="Ana", nickname="dup")
        event = self.post("/api/v3/calendar/events", self.event_body).json()
        url = f"/api/v3/calendar/events/{event['id']}/attendees"
        self.assertEqual(self.post(url, {"contact_ref": str(dup.id)}).status_code, 201)
        r = self.post("/api/v3/contacts/merge", {"keep_id": str(keep.id), "other_id": str(dup.id), "fields": {}})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Attendee.objects.get().contact_ref, keep.id)  # moved by calendar's contacts_merged receiver
        self.client.delete(f"/api/v3/contacts/{keep.id}")
        self.assertIsNone(Attendee.objects.get().contact_ref)  # and cleared when the contact goes

    def test_merging_or_deleting_contacts_moves_or_clears_photo_people(self):
        from apps.contacts.models import Contact
        from apps.photos.models import FacePerson
        keep = Contact.objects.create(owner=self.user, first_name="Ana")
        dup = Contact.objects.create(owner=self.user, first_name="Ana", nickname="dup")
        person = FacePerson.objects.create(owner=self.user, name="A", contact_ref=dup.id, centroid=bytes(512))
        r = self.post("/api/v3/contacts/merge", {"keep_id": str(keep.id), "other_id": str(dup.id), "fields": {}})
        self.assertEqual(r.status_code, 200, r.content)
        person.refresh_from_db()
        self.assertEqual(person.contact_ref, keep.id)  # moved by photos' contacts_merged receiver
        self.client.delete(f"/api/v3/contacts/{keep.id}")
        person.refresh_from_db()
        self.assertEqual((person.contact_ref, person.label), (None, "A"))  # cleared when the contact goes

    def test_photos_contacts(self):
        from apps.contacts.models import Contact
        from apps.photos.models import FacePerson
        contact = Contact.objects.create(owner=self.user, first_name="Ana")
        person = FacePerson.objects.create(owner=self.user, name="A", contact_ref=contact.id, centroid=bytes(512))
        url = f"/api/v3/photos/people/{person.id}"
        self.assertEqual(person.label, contact.name)
        with switched("photos.contacts"):
            self.assertIsNone(person.linked)
            self.assertEqual(person.label, "A")  # the link is kept, not shown
            r = self.client.patch(url, {"contact_ref": str(contact.id)}, content_type="application/json")
            self.assertEqual(r.status_code, 404)
        r = self.client.patch(url, {"contact_ref": str(contact.id)}, content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_places_photos(self):
        near = "/api/v3/places/photos-near?latitude=43.4&longitude=-80.5"
        self.assertEqual(self.get(near).status_code, 200)
        with switched("photos"):
            self.assertEqual(self.get(near).status_code, 404)
            self.assertEqual(self.get("/api/v3/places/suggestions").status_code, 404)
            stats = self.get("/api/v3/places/stats")
            self.assertEqual(stats.status_code, 200)
            self.assertEqual(stats.json()["most_visited"], [])

    def test_a_places_key_gets_places_stats_with_or_without_photos(self):
        token = self.post("/api/v3/keys/", {"name": "Map", "scopes": ["places:read"]}).json()["token"]
        self.client.logout()
        auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
        r = self.get("/api/v3/places/stats", **auth)
        self.assertEqual((r.status_code, r.json()["most_visited"]), (200, []))  # most visited needs photos:read
        with switched("places.photos"):
            self.assertEqual(self.get("/api/v3/places/stats", **auth).status_code, 200)

    def test_automatic_reminders_run_only_their_parts(self):
        from apps.calendar import reminders
        from apps.tasks import tasks
        at = timezone.now().replace(minute=10)
        self.assertEqual(set(reminders.run(at)), {"events", "agendas", "deadline_tasks"})
        with switched("calendar.reminders"):
            self.assertEqual(set(reminders.run(at)), {"deadline_tasks"})
        with switched("tasks"):
            self.assertEqual(set(reminders.run(at)), {"events", "agendas"})
        self.assertEqual(tasks.send_auto_reminders(), 0)
        with switched("tasks.reminders"):
            self.assertIsNone(tasks.send_auto_reminders())

    def test_tasks_keep_working_without_calendar(self):
        with switched("calendar"):
            r = self.post("/api/v3/tasks/quick", {"text": "Buy milk tomorrow"})
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(self.get("/api/v3/tasks/overview").status_code, 200)
