"""The copy from v2 (manage.py port_from_v2) on a small v2-final database of demo rows (testdata/v2-final.sql.gz:
seed_local's data plus a few rows in every table it leaves empty)."""

import datetime
import gzip
import io
import sqlite3
import tempfile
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

    def test_calendar_and_tasks_mappings(self):
        from apps.calendar.models import Attendee, Calendar, Category, Event, Member
        from apps.tasks.models import Bucket, SavedView, Task
        v2 = sqlite3.connect(self.v2)
        for c in Calendar.objects.all():  # the v2 id stays for old links; every owner has an owner row
            self.assertEqual(v2.execute("select name from scheduler_calendar where id = ?", (c.legacy_id,)).fetchone()[0],
                             c.name)
            self.assertEqual(Member.objects.get(calendar=c, user=c.owner).role, "owner")
        self.assertEqual(Member.objects.filter(role="viewer").count(),
                         v2.execute("select count(*) from scheduler_subscriber where subscribe_type = 2").fetchone()[0])
        amol = User.objects.get(username="amol")
        self.assertEqual(Category.objects.get(owner=amol, key="uncategorized").name, "Uncategorized")
        ev = Event.objects.filter(attendees__isnull=False).distinct().get()
        self.assertEqual(ev.priority, 15)  # v2's custom_info.legacy_priority
        v2_priorities = sorted(p for (p,) in v2.execute(
            "select json_extract(custom_info, '$.legacy_priority') from scheduler_event "
            "where json_extract(custom_info, '$.legacy_priority') not in (10)"))
        self.assertEqual(sorted(Event.objects.exclude(priority=10).values_list("priority", flat=True)), v2_priorities)
        self.assertFalse(any(k.startswith("legacy_") for k in ev.custom_info))
        self.assertEqual(Attendee.objects.filter(event=ev).exclude(contact_ref=None).count(), 1)
        linked = Task.objects.exclude(event_ref="").get()
        self.assertEqual(linked.event_ref, str(ev.id))
        self.assertEqual(Task.objects.filter(repeat="after_due", repeat_every_s=7 * 86400).count(), 1)
        bucket = SavedView.objects.get(name="Bucket view").filters["bucket"]
        self.assertTrue(Bucket.objects.filter(id=bucket).exists())  # v2's integer id became the bucket's UUID
        errands = SavedView.objects.get(name="Errands").filters["labels"]
        self.assertEqual(Task.objects.filter(labels__id__in=errands).count(), 2)

    def test_refuses_a_database_with_accounts(self):
        with self.assertRaises(CommandError):
            call_command("port_from_v2", str(self.v2), stdout=io.StringIO())



class RefusalTests(TestCase):
    def test_refuses_an_older_v2(self):
        with tempfile.TemporaryDirectory() as d:
            path = v2_database(d)
            with sqlite3.connect(path) as c:
                c.execute("delete from django_migrations where app = 'users' and name = '0008_two_factor'")
            with self.assertRaisesMessage(CommandError, "isn't at v2-final"):
                call_command("port_from_v2", str(path), stdout=io.StringIO())


class FailedCheckTests(TestCase):
    """A value check that differs rolls the copy back, unless --keep-despite-checks; then every difference is listed."""

    def failing(self, port):
        from nilaya.port.checks import Check
        return [Check("Photo files, hashes and times", 9, [f"p{i}: v2 'a', 3.0 'b'" for i in range(7)])]

    def test_rolled_back_unless_kept_on_purpose(self):
        from unittest import mock

        from django.contrib.auth import get_user_model
        with tempfile.TemporaryDirectory() as d, mock.patch("nilaya.port.checks.run", self.failing):
            path = v2_database(d)
            with self.assertRaisesMessage(CommandError, "nothing was kept"):
                call_command("port_from_v2", str(path), stdout=io.StringIO())
            self.assertFalse(get_user_model().objects.exists())
            out = io.StringIO()
            call_command("port_from_v2", str(path), "--keep-despite-checks", stdout=out)
        self.assertTrue(get_user_model().objects.exists())
        self.assertIn("all differences", out.getvalue())
        self.assertIn("p6: v2", out.getvalue())  # past the usual five
        self.assertIn("--keep-despite-checks", out.getvalue())


class EscapedTextTests(TestCase):
    """v2 stored typed text HTML-escaped (bleach); the copy gives back what was typed."""

    def test_typed_text_is_decoded_once(self):
        with tempfile.TemporaryDirectory() as d:
            path = v2_database(d)
            with sqlite3.connect(path) as c:
                c.execute("update scheduler_todo set name = 'Tom &amp; Jerry &lt;3', description = 'a &amp;amp; b'")
                c.execute("update scheduler_event set description = '<p>Join <a href=\"https://x.org/m\">here</a></p>'")
            call_command("port_from_v2", str(path), stdout=io.StringIO())
        from apps.calendar.models import Event
        from apps.tasks.models import Task
        self.assertEqual(set(Task.objects.values_list("title", "description")), {("Tom & Jerry <3", "a &amp; b")})
        self.assertEqual(set(Event.objects.values_list("description", flat=True)), {"Join here (https://x.org/m)"})
