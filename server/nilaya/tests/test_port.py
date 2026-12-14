"""The copy from v2 (manage.py port_from_v2) on a small v2-final database of demo rows (testdata/v2-final.sql.gz:
seed_local's data plus a few rows in every table it leaves empty)."""

import datetime
import gzip
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.contacts.models import Contact
from apps.habits.models import Habit
from apps.places.models import GroupPreference, Place
from nilaya.feeds.models import Feed
from nilaya.users.models import User

DUMP = Path(__file__).parent / "testdata" / "v2-final.sql.gz"


def v2_database(folder):
    path = Path(folder) / "v2.sqlite3"
    with gzip.open(DUMP, "rt") as f, sqlite3.connect(path) as c:
        c.executescript(f.read())
    return path


class PortFromV2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.v2 = v2_database(cls.tmp.name)
        cls.out = io.StringIO()
        call_command("port_from_v2", str(cls.v2), stdout=cls.out)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.tmp.cleanup()

    def test_every_count_matches(self):
        self.assertIn("Copied.", self.out.getvalue())
        self.assertNotIn("**no**", self.out.getvalue())

    @unittest.expectedFailure  # until calendar.Todo becomes tasks.Task (its view_task permission)
    def test_accounts(self):
        amol = User.objects.get(username="amol")
        self.assertTrue(amol.is_superuser)
        self.assertEqual(amol.kind, User.Kind.MEMBER)
        self.assertTrue(amol.check_password("localdev"))  # the hash is copied as it was
        self.assertEqual(User.objects.get(username="alex").user_permissions.get().codename, "view_task")

    def test_rows_keep_their_values_and_times(self):
        v2 = sqlite3.connect(self.v2)
        ann = Contact.objects.get(first_name="Ann", nickname="")
        created, updated = v2.execute("select created_on, updated_on from contacts_person where first_name = 'Ann' "
                                      "and nickname = ''").fetchone()
        self.assertEqual(ann.created_at.isoformat(sep=" ")[:19], created[:19])  # not the time of the copy
        self.assertEqual(ann.updated_at.isoformat(sep=" ")[:19], updated[:19])
        self.assertEqual(ann.account.username, "alex")
        self.assertEqual(ann.anniversary_on, datetime.date(2015, 6, 1))
        self.assertEqual([t.name for t in ann.tags.all()], ["family"])  # tag ids became UUIDs, links follow
        self.assertEqual(ann.interactions.get().summary, "Caught up")
        run = Habit.objects.get(name="Run")
        self.assertEqual((run.owner.username, run.start_on, run.entries.count()), ("amol", datetime.date(2026, 1, 1), 5))
        for place in Place.objects.select_related("group"):
            v2_group = v2.execute("select g.name from map_location l join map_locationgroup g on g.id = l.group_id "
                                  "where l.id = ?", (place.id.hex,)).fetchone()[0]
            self.assertEqual(place.group.name, v2_group)
        self.assertFalse(GroupPreference.objects.get().visible)
        self.assertEqual(Feed.objects.get().fetches, 3)

    def test_refuses_a_database_with_accounts(self):
        with self.assertRaises(CommandError):
            call_command("port_from_v2", str(self.v2), stdout=io.StringIO())

    def test_refuses_an_older_v2(self):
        with tempfile.TemporaryDirectory() as d:
            path = v2_database(d)
            with sqlite3.connect(path) as c:
                c.execute("delete from django_migrations where app = 'users' and name = '0008_two_factor'")
            User.objects.all().delete()
            with self.assertRaisesMessage(CommandError, "isn't at v2-final"):
                call_command("port_from_v2", str(path), stdout=io.StringIO())
