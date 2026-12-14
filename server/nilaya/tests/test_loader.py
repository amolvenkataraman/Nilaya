"""The app loader (nilaya/loader.py): manifests read and checked, a broken app skipped with its reason, the apps ordered
by requires, nothing claimed twice; and how the switches treat what it skipped (nilaya/registry.py)."""

import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from nilaya import loader, registry


def manifest(app_id, top="", server="", rest=""):
    return (f'id = "{app_id}"\nname = "{app_id.title()}"\nversion = "1.0.0"\nnilaya = ">=3.0, <4"\n{top}\n'
            f'[server]\npackage = "garden.{app_id}"\n{server}\n{rest}\n')


class LoaderTests(SimpleTestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def add(self, folder, text):
        (self.dir / folder).mkdir()
        (self.dir / folder / "app.toml").write_text(text)

    def load(self):
        with mock.patch.object(loader, "log"):  # test_the_skipped_are_logged
            return loader.load(dirs=(self.dir,))

    def test_the_apps_in_the_repo_all_load(self):
        loaded = loader.load()
        self.assertEqual(loaded.skipped, {})
        self.assertEqual(sorted(p.parent.name for p in loader.manifests()), sorted(a for a in loaded.apps
                                                                                   if "package" in loaded.apps[a]))
        self.assertEqual(loaded.packages, [a for a in settings.INSTALLED_APPS if a.startswith("apps.")])
        self.assertEqual(list(loaded.apps)[:2], ["home", "notifications"])  # the platform's parts come first

    def test_a_broken_manifest_is_skipped_with_its_reason(self):
        self.add("lawn", manifest("lawn"))
        self.add("pond", "id = 'pond\n")  # not TOML
        self.add("shed", manifest("hut"))
        self.add("beds", manifest("beds").replace('nilaya = ">=3.0, <4"', 'nilaya = ">=4.0"'))
        self.add("trees", manifest("trees").replace('name = "Trees"\n', ""))
        self.add("home", manifest("home"))
        self.add("vines", manifest("vines", rest='[integrations."lawn.vines"]\nname = "x"\nrequires = ["vines"]'))
        self.add("moss", manifest("moss", top="enhances = []", rest='[integrations."moss.lawn"]\nname = "x"\n'
                                                                     'requires = ["moss", "lawn"]'))
        self.add("ivy", manifest("ivy", top="colour = 'green'"))
        self.add("fern", manifest("fern", server='register = "garden.fern.app.register"'))  # needs module:function
        loaded = self.load()
        self.assertEqual(loaded.packages, ["garden.lawn"])
        reasons = {app: why.partition(": ")[2] for app, why in loaded.skipped.items()}
        self.assertIn("isn't valid TOML", reasons["pond"])
        self.assertIn("id = 'hut', but its folder is 'shed'", reasons["shed"])
        self.assertIn("works with Nilaya >=4.0, and this is Nilaya 3.0.0", reasons["beds"])
        self.assertIn("missing name", reasons["trees"])
        self.assertIn("a name of the platform's", reasons["home"])
        self.assertIn("vines.<name>", reasons["vines"])
        self.assertIn("enhances = [], but its integrations need ['lawn']", reasons["moss"])
        self.assertIn("unknown key 'colour'", reasons["ivy"])
        self.assertIn("isn't a module and function", reasons["fern"])
        self.assertTrue(loaded.skipped["pond"].startswith(str(self.dir / "pond" / "app.toml")))

    def test_the_skipped_are_logged(self):
        self.add("pond", "id = 'pond\n")
        with self.assertLogs("nilaya.loader", "WARNING") as logs:
            loader.load(dirs=(self.dir,))
        self.assertIn("App pond skipped", logs.output[0])

    def test_apps_load_after_the_apps_they_require(self):
        self.add("a_bed", manifest("a_bed", top='requires = ["seeds"]'))
        self.add("seeds", manifest("seeds"))
        self.add("bench", manifest("bench", top='requires = ["paint"]'))  # not installed
        self.add("egg", manifest("egg", top='requires = ["hen"]'))  # a circle
        self.add("hen", manifest("hen", top='requires = ["egg"]'))
        self.add("nest", manifest("nest", top='requires = ["pond"]'))  # skipped itself
        self.add("pond", manifest("pond", top='colour = 1'))
        loaded = self.load()
        self.assertEqual(loaded.packages, ["garden.seeds", "garden.a_bed"])
        self.assertEqual(loaded.skipped["bench"], "requires paint (not installed)")
        self.assertEqual(loaded.skipped["egg"], "requires hen (in a circle of requires)")
        self.assertEqual(loaded.skipped["nest"], "requires pond (skipped)")

    def test_nothing_is_claimed_twice(self):
        self.add("lawn", manifest("lawn", server='scopes = { lawn = "Lawn" }\nbeat = ["mow"]\napi = { "/lawn/" = "x.y" }'))
        self.add("mower", manifest("mower", server='beat = ["mow"]'))
        self.add("patio", manifest("patio", server='api = { "/lawn/" = "patio.api.router" }'))
        self.add("shop", manifest("shop", server='scopes = { me = "Me" }'))
        self.add("tiles", manifest("tiles", rest='[web]\nroutes = ["notifications"]'))
        self.add("wall", manifest("wall", server='django = ["lawn"]'))
        loaded = self.load()
        self.assertEqual(loaded.packages, ["garden.lawn"])
        self.assertEqual(loaded.skipped["mower"], "its beat entry 'mow' (already lawn's)")
        self.assertEqual(loaded.skipped["patio"], "its API prefix '/lawn/' (already lawn's)")
        self.assertEqual(loaded.skipped["shop"], "its API-key scope 'me' (already the platform's)")
        self.assertEqual(loaded.skipped["tiles"], "its page route 'notifications' (already the platform's)")
        self.assertEqual(loaded.skipped["wall"], "its Django app label 'lawn' (already lawn's)")

    def test_a_broken_platform_stops_the_start(self):
        broken = self.dir / "platform.toml"
        broken.write_text('version = "3.0.0"\n[core]\nname = "Nilaya"\n[shared.x]\nname = "X"\ncolour = 1\n')
        with self.assertRaisesMessage(loader.ManifestError, "unknown key 'colour'"):
            loader.load(dirs=(), platform_file=broken)
        broken.write_text('[core]\nname = "Nilaya"\n')
        with self.assertRaisesMessage(loader.ManifestError, "version and [core] are required"):
            loader.load(dirs=(), platform_file=broken)

    def test_version_ranges(self):
        for version, spec, ok in (("3.0.0", ">=3.0, <4", True), ("4.0.0", ">=3.0, <4", False), ("3.1", "==3.1.0", True),
                                  ("3.0.0", ">3", False), ("3.0.1", ">3, !=3.0.2", True)):
            self.assertEqual(loader.satisfies(version, spec), ok, (version, spec))
        with self.assertRaises(loader.ManifestError):
            loader.satisfies("3.0.0", "~3")


class SwitchesTests(SimpleTestCase):
    def test_a_skipped_app_is_known_and_off(self):
        with mock.patch.multiple(registry, SKIPPED={"garden": "broken"}, KNOWN=registry.KNOWN | {"garden"},
                                 SWITCHABLE=registry.SWITCHABLE | {"garden"}):
            s = registry.Switches()
            self.assertFalse(s.on("garden"))
            self.assertFalse(s.on("garden.photos"))  # its integrations too, though nobody could read them
            self.assertIn("garden", s.off)
            self.assertFalse(s.everything)
            self.assertEqual(registry.read(mock.Mock(data={"apps": {"off": ["garden"]}})), (["garden"], []))

    def test_an_app_is_off_while_an_app_it_requires_is(self):
        apps = {**registry.APPS, "seeds": {"name": "Seeds"}, "beds": {"name": "Beds", "requires": ["seeds"]}}
        with mock.patch.multiple(registry, APPS=apps, KNOWN=registry.KNOWN | {"seeds", "beds"},
                                 SWITCHABLE=registry.SWITCHABLE | {"seeds", "beds"}):
            self.assertTrue(registry.Switches().on("beds"))
            self.assertFalse(registry.Switches(["seeds"]).on("beds"))
            self.assertEqual(registry.Switches(["seeds"]).off, ["seeds", "beds"])
