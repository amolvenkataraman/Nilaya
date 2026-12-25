"""manage.py init (nilaya/init.py): config and secrets made once, never overwritten."""

import os
import shutil
import stat
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from nilaya import init


class InitTests(SimpleTestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.toml = self.dir / "conf" / "nilaya.toml"
        env = mock.patch.dict(os.environ, {"NILAYA_CONFIG": str(self.toml)})
        env.start()
        self.addCleanup(env.stop)

    def run_init(self, *args):
        lines = []
        return init.run(list(args), lines.append), "\n".join(lines)

    def test_a_new_server_gets_the_example_config_and_its_secrets(self):
        code, out = self.run_init()
        self.assertEqual(code, 0)
        self.assertEqual(self.toml.read_text(), init.EXAMPLE.read_text())
        folder = self.dir / "conf" / "secrets"
        self.assertEqual(sorted(os.listdir(folder)), ["salt.txt", "secret.txt", "totp_key.txt"])
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        values = set()
        for name in init.SECRETS:
            self.assertEqual(stat.S_IMODE((folder / name).stat().st_mode), 0o600)
            values.add((folder / name).read_text().strip())
        self.assertEqual(len(values), 3)
        self.assertTrue(all(len(v) >= 60 for v in values))
        self.assertIn("createsuperuser", out)

    def test_nothing_that_exists_is_overwritten(self):
        keys = self.dir / "conf" / "keys"
        keys.mkdir(parents=True)
        self.toml.write_text('[paths]\nsecrets = "keys"\n')
        (keys / "salt.txt").write_text("old salt\n")
        code, out = self.run_init("--db-password")
        self.assertEqual(code, 0)
        self.assertEqual(self.toml.read_text(), '[paths]\nsecrets = "keys"\n')
        self.assertEqual((keys / "salt.txt").read_text(), "old salt\n")
        self.assertIn("kept", out)
        self.assertEqual(sorted(os.listdir(keys)), ["db_password.txt", "salt.txt", "secret.txt", "totp_key.txt"])
        before = {n: (keys / n).read_text() for n in os.listdir(keys)}
        self.run_init("--db-password")
        self.assertEqual(before, {n: (keys / n).read_text() for n in before})

    def test_db_password_only_when_asked_and_unknown_options_refused(self):
        self.run_init()
        self.assertFalse((self.dir / "conf" / "secrets" / "db_password.txt").exists())
        self.assertEqual(self.run_init("--force")[0], 2)
