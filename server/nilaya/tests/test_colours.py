"""Colours: one normaliser (nilaya.colours), the data migrations that use it, and the API taking #rrggbb only."""

import datetime as dt
from contextlib import redirect_stdout
from io import StringIO

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase

from nilaya.users.models import ComptechUser

from nilaya.colours import NAMES, to_hex


class ToHexTests(SimpleTestCase):
    def test_every_format_becomes_lowercase_rrggbb(self):
        for value, hex_ in (
            ("#aabbcc", "#aabbcc"), ("#AABBCC", "#aabbcc"), (" #AbC ", "#aabbcc"), ("#abcd", "#aabbcc"),
            ("#AABBCC80", "#aabbcc"), ("aabbcc", "#aabbcc"), ("red", "#ff0000"), ("RebeccaPurple", "#663399"),
            ("grey", "#808080"), ("DarkSlateGray", "#2f4f4f"), ("rgb(255, 136, 0)", "#ff8800"),
            ("rgba(0,128,255,0.5)", "#0080ff"), ("rgb(100% 0% 50% / 20%)", "#ff0080"), ("rgb(300, -5, 0)", "#ff0000"),
        ):
            self.assertEqual(to_hex(value), hex_, value)

    def test_anything_else_gives_the_default(self):
        for value in (None, "", "nonsense", "#abcde", "abc", "#ggg", "rgb(1, 2)", "rgb(a, b, c)", "hsl(0, 0%, 0%)",
                      "transparent"):
            self.assertEqual(to_hex(value, "#000000"), "#000000", value)
            self.assertIsNone(to_hex(value), value)

    def test_the_css_table_has_all_148_names_in_canonical_form(self):
        self.assertEqual(len(NAMES), 148)
        self.assertTrue(all(to_hex(v) == v for v in NAMES.values()))


class HexMigrationTests(TransactionTestCase):
    """Old values written at the migrations before the hex ones come out as #rrggbb, or the field's default.
    Each fits its old column (Postgres enforces the length), and the calendar's is too long for the new one."""
    BEFORE = {"scheduler": "0039_todo_list_indexes", "tasks": "0002_project_reminders", "habits": "0001_initial"}

    def migrate(self, before):
        ex = MigrationExecutor(connection)
        targets = [(app, self.BEFORE[app]) if before and app in self.BEFORE else (app, name)
                   for app, name in ex.loader.graph.leaf_nodes()]
        ex.migrate(targets)
        ex.loader.build_graph()
        return ex.loader.project_state(targets).apps

    def tearDown(self):
        self.migrate(before=False)

    def test_old_values_become_hex(self):
        apps = self.migrate(before=True)
        M = apps.get_model
        user = M("users", "ComptechUser").objects.create(username="ann")
        cal = M("scheduler", "Calendar").objects.create(name="C", owner=user, colour="rgb(255, 0, 0)")
        blank = M("scheduler", "Calendar").objects.create(name="B", owner=user, colour="")
        sub = M("scheduler", "Subscriber").objects.create(calendar=cal, user=user, colour="nonsense")
        none = M("scheduler", "Subscriber").objects.create(calendar=blank, user=user, colour=None)
        cat = M("scheduler", "EventCategory").objects.create(owner=user, name="Gym", colour="Green")
        ev = M("scheduler", "Event").objects.create(calendar=cal, name="E", colour="#AABBCC",
                                                    startdate=dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
        todo = M("scheduler", "Todo").objects.create(user=user, name="T", colour="#AbC")
        project = M("tasks", "Project").objects.create(owner=user, name="P", colour="junk")
        label = M("tasks", "Label").objects.create(owner=user, name="L", colour="Navy")
        habit = M("habits", "Habit").objects.create(user=user, name="H", colour="#1BAF7A",
                                                    start_date=dt.date(2026, 1, 1))
        with redirect_stdout(StringIO()) as out:
            apps = self.migrate(before=False)
        got = lambda app, model, row, field="colour": getattr(apps.get_model(app, model).objects.get(pk=row.pk), field)
        self.assertEqual(
            [got("scheduler", "Calendar", cal), got("scheduler", "Calendar", blank), got("scheduler", "Subscriber", sub),
             got("scheduler", "Subscriber", none), got("scheduler", "EventCategory", cat), got("scheduler", "Event", ev),
             got("scheduler", "Todo", todo), got("tasks", "Project", project), got("tasks", "Label", label),
             got("habits", "Habit", habit)],
            ["#ff0000", "#000000", None, None, "#008000", "#aabbcc", "#aabbcc", "", "#000080", "#1baf7a"])
        self.assertIn("'nonsense' isn't a colour, now None", out.getvalue())
        self.assertIn("scheduler: 4 colours converted to #rrggbb, 2 unparseable set to the default", out.getvalue())


class ApiTakesHexOnlyTests(TestCase):
    def setUp(self):
        self.client.force_login(ComptechUser.objects.create_user("ann", password="pw"))

    def post(self, path, body):
        return self.client.post(f"/api/v2/{path}", body, content_type="application/json")

    def test_non_hex_is_rejected_and_hex_is_stored_lowercase(self):
        for colour in ("red", "#abc", "rgb(1, 2, 3)", "#aabbccdd"):
            self.assertEqual(self.post("calendar/calendars", {"name": "C", "colour": colour}).status_code, 422, colour)
            self.assertEqual(self.post("calendar/categories", {"name": "G", "colour": colour}).status_code, 422, colour)
            self.assertEqual(self.post("tasks/labels", {"name": "L", "colour": colour}).status_code, 422, colour)
            self.assertEqual(self.post("habits/", {"name": "H", "colour": colour}).status_code, 422, colour)
        self.assertEqual(self.post("calendar/calendars", {"name": "C", "colour": "#ABCDEF"}).json()["colour"], "#abcdef")
        self.assertEqual(self.post("tasks/labels", {"name": "L", "colour": "#AABBCC"}).json()["colour"], "#aabbcc")
