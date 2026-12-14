# SPDX-License-Identifier: MIT
"""Bookmarks' API. Run them once it's installed: manage.py test nilaya_apps.bookmarks.tests"""

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Bookmark

URL = "/api/v3/bookmarks/"


class BookmarksApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ann = get_user_model().objects.create_user("ann", password="pw")
        cls.bob = get_user_model().objects.create_user("bob", password="pw")

    def setUp(self):
        self.client.force_login(self.ann)

    def add(self, **body):
        return self.client.post(URL, body, content_type="application/json")

    def test_add_list_and_delete(self):
        r = self.add(url=" https://example.com/a ", title="A\x00 page", note="Read\r\nlater", tags=["Reading", "x"])
        self.assertEqual(r.status_code, 201, r.content)
        made = r.json()
        self.assertEqual((made["url"], made["title"], made["note"], made["tags"]),
                         ("https://example.com/a", "A page", "Read\nlater", ["reading", "x"]))
        self.assertEqual(self.add(url="http://example.org").json()["title"], "http://example.org")  # title: the URL
        self.assertEqual([b["url"] for b in self.client.get(URL).json()],
                         ["http://example.org", "https://example.com/a"])  # newest first
        self.assertEqual(self.client.delete(f"{URL}{made['id']}").status_code, 204)
        self.assertEqual([b["url"] for b in self.client.get(URL).json()], ["http://example.org"])

    def test_filter_by_tag(self):
        self.add(url="https://a.example", tags=["read_later"])
        self.add(url="https://b.example", tags=["reading", "work"])
        self.add(url="https://c.example", tags=["readlater"])  # a LIKE on read_later must not match this
        self.assertEqual([b["url"] for b in self.client.get(URL, {"tag": "read_later"}).json()], ["https://a.example"])
        self.assertEqual([b["url"] for b in self.client.get(URL, {"tag": "Work"}).json()], ["https://b.example"])
        self.assertEqual(self.client.get(URL, {"tag": "read"}).json(), [])
        self.assertEqual(self.client.get(URL, {"tag": 'a" or "'}).status_code, 400)

    def test_only_http_and_https_addresses(self):
        for bad in ("javascript:alert(1)", "ftp://example.com/f", "file:///etc/passwd", "example.com", ""):
            self.assertEqual(self.add(url=bad).status_code, 400, bad)
        self.assertEqual(self.add(url="https://example.com", tags=["no spaces"]).status_code, 400)
        self.assertEqual(Bookmark.objects.count(), 0)

    def test_only_the_owner_sees_or_deletes_them(self):
        theirs = Bookmark.objects.create(owner=self.bob, title="Bob's", url="https://bob.example")
        self.assertEqual(self.client.get(URL).json(), [])
        self.assertEqual(self.client.delete(f"{URL}{theirs.id}").status_code, 404)
        self.assertTrue(Bookmark.objects.filter(id=theirs.id).exists())
        self.client.logout()
        self.assertEqual(self.client.get(URL).status_code, 401)
