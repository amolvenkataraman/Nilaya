"""Colours: one normaliser (nilaya.colours), and the API taking #rrggbb only."""

from django.test import SimpleTestCase, TestCase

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
