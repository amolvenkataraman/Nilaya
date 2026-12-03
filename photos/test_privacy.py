"""Who sees and controls what."""

import datetime

from django.test import TestCase
from django.utils import timezone

from users.models import ComptechUser

from .models import Album, Album_Subscriber, Photo, ShareAlbum, ShareAlbum_Photo


class AlbumCoverTests(TestCase):
    def setUp(self):
        self.me = ComptechUser.objects.create_user("cora", password="pw")
        lib = Album.objects.create(name="Camera", owner=self.me, location="/x/")
        Album_Subscriber.objects.create(album=lib, user=self.me, subscribe_type=0)
        now = timezone.now()
        self.new, self.old = (Photo.objects.create(owner=self.me, album=lib, filepath=f"{n}.jpg", orientation="1",
                                                   date_taken=now - datetime.timedelta(days=d))
                              for n, d in (("new", 0), ("old", 3)))
        self.album = ShareAlbum.objects.create(owner=self.me, name="Trip", public=True, cover_photo=self.old)
        for p in (self.new, self.old):
            ShareAlbum_Photo.objects.create(sharealbum=self.album, photo=p)
        self.client.force_login(self.me)

    def covers(self):
        listed = {a["id"]: a["cover"]["id"] for a in self.client.get("/api/v2/photos/albums").json()}[str(self.album.id)]
        public = self.client.get(f"/api/v2/photos/public/albums/{self.album.id}").json()["cover_url"]
        return listed, public

    def test_removing_the_cover_falls_back_to_the_newest_photo(self):
        listed, public = self.covers()
        self.assertEqual(listed, str(self.old.id))
        self.assertIn(str(self.old.id), public)
        r = self.client.delete(f"/api/v2/photos/albums/{self.album.id}/photos", {"ids": [str(self.old.id)]},
                               content_type="application/json")
        self.assertEqual(r.json(), {"removed": 1})
        self.album.refresh_from_db()
        self.assertIsNone(self.album.cover_photo_id)
        listed, public = self.covers()
        self.assertEqual(listed, str(self.new.id))
        self.assertIn(str(self.new.id), public)

    def test_a_cover_no_longer_in_the_album_is_not_shown(self):
        """Albums whose cover left before the fix (or through another path) still read correctly."""
        ShareAlbum_Photo.objects.filter(photo=self.old).delete()
        listed, public = self.covers()
        self.assertEqual(listed, str(self.new.id))
        self.assertNotIn(str(self.old.id), public)

    def test_album_list_reads_every_cover_in_one_query(self):
        for i in range(4):
            a = ShareAlbum.objects.create(owner=self.me, name=f"A{i}")
            ShareAlbum_Photo.objects.create(sharealbum=a, photo=self.new)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.client.get("/api/v2/photos/albums")  # the session and user are loaded once
        with CaptureQueriesContext(connection) as few:
            self.client.get("/api/v2/photos/albums")
        ShareAlbum.objects.create(owner=self.me, name="More")
        with CaptureQueriesContext(connection) as more:
            self.client.get("/api/v2/photos/albums")
        self.assertEqual(len(few), len(more))

