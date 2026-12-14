"""Who sees and controls what: shared-album covers, hiding photos after leaving a library, API key scopes."""

import datetime

from django.test import TestCase
from django.utils import timezone

from nilaya.users.models import ComptechUser

from apps.photos.models import Album, Album_Subscriber, Photo, ShareAlbum, ShareAlbum_Photo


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


class HideAfterLeavingTests(TestCase):
    def setUp(self):
        self.owner = ComptechUser.objects.create_user("olga", password="pw")
        self.editor = ComptechUser.objects.create_user("eddie", password="pw")
        self.lib = Album.objects.create(name="Family", owner=self.owner, location="/f/")
        Album_Subscriber.objects.create(album=self.lib, user=self.owner, subscribe_type=0)
        self.sub = Album_Subscriber.objects.create(album=self.lib, user=self.editor, subscribe_type=1)
        self.photo = Photo.objects.create(owner=self.editor, album=self.lib, filepath="e.jpg", orientation="1",
                                          date_taken=timezone.now())

    def hide(self, user):
        self.client.force_login(user)
        return self.client.post("/api/v2/photos/hide", {"ids": [str(self.photo.id)], "hidden": True},
                                content_type="application/json").json()["changed"]

    def test_an_editor_can_hide_what_they_imported(self):
        self.assertEqual(self.hide(self.editor), 1)

    def test_after_leaving_or_becoming_a_viewer_they_cannot(self):
        self.sub.subscribe_type = 2
        self.sub.save()
        self.assertEqual(self.hide(self.editor), 0)
        self.sub.delete()
        self.assertEqual(self.hide(self.editor), 0)
        self.assertFalse(Photo.objects.get(id=self.photo.id).hidden)
        self.assertEqual(self.hide(self.owner), 1)  # the library's owner always can

    def test_mine_flag_follows_the_same_rule(self):
        from apps.photos import hidden
        self.assertTrue(hidden.can_control(self.photo, self.editor))
        self.sub.delete()
        self.assertFalse(hidden.can_control(self.photo, self.editor))
        self.assertTrue(hidden.can_control(self.photo, self.owner))
