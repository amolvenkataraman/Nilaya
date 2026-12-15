"""Installed apps (nilaya/installer.py, nilaya/loader.py, docs/APPS.md "Installing an app"): the example app,
examples/bookmarks, installed into a data folder of its own, loaded as start-up loads it, skipped once its files
change, refused twice or from an unsafe zip, and removed with its tables."""

import io
import shutil
import stat
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase, override_settings

from nilaya import installer, loader, registry
from nilaya.tests.test_boundaries import imports

EXAMPLE = Path(settings.REPO_DIR) / "examples" / "bookmarks"


def run(*args):
    out = io.StringIO()
    call_command("app", *args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


def load(data):
    """The apps as start-up reads them with this data folder."""
    with mock.patch.object(loader, "log"):
        return loader.load(data=data)


@contextmanager
def booted(data):
    """A start with this data folder: its apps, and the switches worked out from them (everything on)."""
    loaded = load(data)
    apps = loaded.apps
    with mock.patch.multiple(registry, APPS=apps, INTEGRATIONS=loaded.integrations, SKIPPED=loaded.skipped,
                             KNOWN=frozenset(apps) | frozenset(loaded.integrations) | frozenset(loaded.shared),
                             SWITCHABLE=frozenset(a for a in apps if not apps[a].get("core"))):
        yield loaded, registry.Switches()


class InstallTests(TransactionTestCase):
    """One data folder for the class: the app's modules are imported from it once (each test leaves it empty)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.data = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.enterClassContext(override_settings(DATA_DIR=cls.data, STATIC_ROOT=str(cls.data / "static")))

    def tables(self):
        return [t for t in connection.introspection.table_names() if t.startswith("bookmarks_")]

    def test_install_load_tamper_and_purge(self):
        self.assertIn("Installed Bookmarks 1.0.0", run("install", str(EXAMPLE)))
        folder = self.data / "apps" / "bookmarks"
        self.assertEqual(self.tables(), ["bookmarks_bookmark"])
        recorded = loader.read_lock(self.data)["bookmarks"]
        self.assertEqual(recorded["version"], "1.0.0")
        self.assertIn("migrations/0001_initial.py", recorded["files"])
        self.assertFalse([f for f in recorded["files"] if "__pycache__" in f])

        # Start-up: mounted, routed and scoped like a built-in app.
        with booted(self.data) as (loaded, switches):
            self.assertEqual(loaded.skipped, {})
            self.assertEqual(loaded.packages[-1], "nilaya_apps.bookmarks")  # INSTALLED_APPS
            self.assertIn(("/bookmarks/", "nilaya_apps.bookmarks.api.router"), switches.routers)
            self.assertEqual(switches.scopes["bookmarks"], "Bookmarks")
            self.assertTrue(switches.on("bookmarks"))
            self.assertEqual(loaded.apps["bookmarks"]["folder"], str(folder))

        # A changed file, or a new one Python would import, and it's skipped; other new files don't matter.
        api = folder / "api.py"
        original = api.read_bytes()
        api.write_bytes(original + b"\nprint('hi')\n")
        self.assertIn("api.py changed", load(self.data).skipped["bookmarks"])
        api.write_bytes(original)
        (folder / "extra.py").write_text("")
        self.assertIn("extra.py added", load(self.data).skipped["bookmarks"])
        (folder / "extra.py").unlink()
        (folder / "notes.txt").write_text("")
        (folder / "__pycache__").mkdir(exist_ok=True)
        (folder / "__pycache__" / "api.cpython-312.pyc").write_bytes(b"")
        self.assertEqual(load(self.data).skipped, {})
        (folder / "notes.txt").unlink()

        # Twice, or with a built-in app's id: refused.
        with self.assertRaisesMessage(CommandError, "already installed"):
            run("install", str(EXAMPLE))
        habits = self.data / "src" / "habits"
        shutil.copytree(EXAMPLE, habits, ignore=shutil.ignore_patterns("__pycache__"))
        (habits / "app.toml").write_text((habits / "app.toml").read_text().replace('"bookmarks"', '"habits"'))
        with self.assertRaisesMessage(CommandError, "the id of an app built into Nilaya"):
            run("install", str(habits))
        with self.assertRaisesMessage(CommandError, "built into Nilaya: it can't be removed"):
            run("remove", "habits")

        # --purge: its tables, migration records and content types go, then its folder and apps.lock entry.
        self.assertIn("Its tables are gone", run("remove", "bookmarks", "--purge"))
        self.assertEqual(self.tables(), [])
        self.assertFalse(ContentType.objects.filter(app_label="bookmarks").exists())
        self.assertFalse(folder.exists())
        self.assertNotIn("bookmarks", loader.read_lock(self.data))
        self.assertNotIn("bookmarks", load(self.data).apps)

    def test_install_from_a_zip_and_remove_keeping_the_tables(self):
        archive = self.data / "bookmarks.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for path in sorted(EXAMPLE.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    z.write(path, f"bookmarks-1.0/{path.relative_to(EXAMPLE).as_posix()}")
        run("install", str(archive))
        self.assertEqual(load(self.data).skipped, {})
        self.assertIn("Its tables are kept", run("remove", "bookmarks"))
        self.assertEqual(self.tables(), ["bookmarks_bookmark"])
        self.assertFalse((self.data / "apps" / "bookmarks").exists())
        run("install", str(archive))  # its tables are there already: nothing to make
        run("remove", "bookmarks", "--purge")
        self.assertEqual(self.tables(), [])


class CopyTests(SimpleTestCase):
    def test_build_folders_stay_behind(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source, target = tmp / "src", tmp / "dst"
        for folder in ("web/node_modules/react", ".git", "web/src/__pycache__"):
            (source / folder).mkdir(parents=True)
            (source / folder / "x").write_text("x")
        (source / "web" / "node_modules" / ".bin").symlink_to(source / "web")  # npm's links don't stop the install
        (source / "web" / "index.js").write_text("export default {}")
        installer._copy(source, target)
        self.assertEqual(sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()),
                         ["web/index.js"])


class ZipTests(SimpleTestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def zipped(self, *entries):
        archive = self.data / "app.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for entry in entries:
                if isinstance(entry, zipfile.ZipInfo):
                    z.writestr(entry, "app.toml")
                else:
                    z.writestr(entry, (EXAMPLE / "app.toml").read_text() if entry.endswith("app.toml") else "")
        return archive

    def refused(self, archive, message):
        with self.assertRaisesMessage(installer.InstallError, message):
            installer.install(archive, self.data)
        self.assertFalse((self.data / "apps" / "bookmarks").exists())

    def test_unsafe_zips_are_refused(self):
        self.refused(self.zipped("bookmarks/app.toml", "bookmarks/../../evil.py"), "isn't a safe path")
        self.refused(self.zipped("bookmarks/app.toml", "/etc/evil.py"), "isn't a safe path")
        self.refused(self.zipped("bookmarks/app.toml", "other/x.py"), "a zip holds one folder")
        self.refused(self.zipped("bookmarks/app.toml", "evil.py"), "outside the app's folder")
        link = zipfile.ZipInfo("bookmarks/link.py")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.refused(self.zipped("bookmarks/app.toml", link), "symbolic link")
        self.assertFalse((self.data.parent / "evil.py").exists())


class ManifestTests(SimpleTestCase):
    """What an installed app's manifest may name, and its [web] module and style."""

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "bookmarks"
        shutil.copytree(EXAMPLE, self.folder, ignore=shutil.ignore_patterns("__pycache__"))
        self.platform = loader.read_platform()

    def read(self, find="", replace="", installed=True):
        manifest = self.folder / "app.toml"
        manifest.write_text((EXAMPLE / "app.toml").read_text().replace(find, replace))
        return loader.read_app(manifest, self.platform, installed=installed)[0]

    def test_an_installed_app_names_only_its_own_code(self):
        self.assertEqual(self.read()["package"], "nilaya_apps.bookmarks")
        for find, replace, message in (
                ('package = "nilaya_apps.bookmarks"', 'package = "apps.bookmarks"', "an installed app's package is"),
                ('"nilaya_apps.bookmarks.api.router"', '"nilaya.users.api.router"', "outside nilaya_apps.bookmarks"),
                ('register = "nilaya_apps.bookmarks.app:register"', 'register = "nilaya.apps:register"', "outside"),
                ("[web]", 'beat = ["x"]\n[web]', "can't add beat entries"),
                ("[web]", 'django = ["users"]\n[web]', "its Django app label is its id")):
            with self.subTest(replace), self.assertRaisesMessage(loader.ManifestError, message):
                self.read(find, replace)

    def test_web_module_and_style(self):
        spec = self.read()
        self.assertEqual((spec["module"], spec["style"]), ("web/index.js", "web/index.css"))
        for key, kind in (("module", ".js"), ("style", ".css")):
            line = f'{key} = "web/index{kind}"'
            for bad in (f"../index{kind}", "web/../app.py", f"/web/index{kind}", f"index{kind}", "web/README.md"):
                with self.subTest(bad), self.assertRaisesMessage(loader.ManifestError, f"a {kind} file in its web/ folder"):
                    self.read(line, f'{key} = "{bad}"')
            with self.subTest(key), self.assertRaisesMessage(loader.ManifestError, "there's no such file"):
                self.read(line, f'{key} = "web/gone{kind}"')
        with self.assertRaisesMessage(loader.ManifestError, "[web] style needs a module"):
            self.read('module = "web/index.js"', "")
        with self.assertRaisesMessage(loader.ManifestError, "[web] module and style are for installed apps"):
            self.read(installed=False)

    def test_an_installed_app_with_a_built_in_id_is_ignored(self):
        data = self.folder.parent / "data"
        shutil.copytree(EXAMPLE, data / "apps" / "habits")
        loaded = load(data)
        self.assertEqual(loaded.apps["habits"]["package"], "apps.habits")
        self.assertIn("a built-in app with the id 'habits'", loaded.ignored[0])

    def test_bookmarks_imports_only_the_sdk(self):
        names = {name for path in EXAMPLE.rglob("*.py") for _, name in imports(path, root=EXAMPLE.parent)}
        self.assertEqual({n for n in names if n.split(".")[0] in ("nilaya", "apps")},
                         {"nilaya.sdk.ids", "nilaya.sdk.models", "nilaya.sdk.text"})
