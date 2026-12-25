"""Trash (photos/trash.py): deleting keeps everything for a while, who may see and empty it, what ingest makes of a
photo that's in it, and the daily clean-up. That no photo page shows what's in it is in test_screenshots_leak.py."""

import datetime
import os
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from nilaya.users.models import User

from apps.photos import ingest, trash
from apps.photos.ingest import Run, ingest_paths
from apps.photos.models import Album, AlbumPhoto, Library, LibraryMember, Photo
from apps.photos.tasks import empty_old_trash

from .test_ingest import IngestCase, jpeg


class TrashCase(IngestCase):
    def setUp(self):
        super().setUp()
        LibraryMember.objects.create(library=self.library, user=self.user, role="owner")
        self.source = jpeg(self.ingest + "IMG_1.JPG")
        self.run_ingest()
        self.photo = Photo.objects.get()
        self.file = self.photo.get_filepath()
        self.client.force_login(self.user)

    def post(self, path, **body):
        return self.client.post(f"/api/v3/photos/{path}", body, content_type="application/json")

    def listed(self):
        return [p["id"] for p in self.client.get("/api/v3/photos/trash").json()["items"]]

    def trashed(self, days_ago=0):
        trash.put([self.photo])
        if days_ago:
            Photo.all_kinds.update(trashed_at=timezone.now() - datetime.timedelta(days=days_ago))


class TrashTests(TrashCase):
    def test_delete_restore_and_delete_for_good(self):
        album = Album.objects.create(owner=self.user, name="Trip", cover_photo=self.photo)
        AlbumPhoto.objects.create(album=album, photo=self.photo)
        ids = [str(self.photo.id)]
        self.assertEqual(self.post("delete", ids=ids).json(), {"deleted": 1})
        self.assertTrue(os.path.isfile(self.file))
        self.assertEqual((self.listed(), Photo.objects.count()), (ids, 0))
        self.assertEqual(self.client.get("/api/v3/photos/sidebar").json()["trash"]["count"], 1)
        self.assertEqual(self.client.get("/api/v3/photos/albums").json()[0]["cover"], None)

        self.assertEqual(self.post("trash/restore", ids=ids).json(), {"restored": 1})
        shown = self.client.get("/api/v3/photos/albums").json()[0]
        self.assertEqual((shown["count"], shown["cover"]["id"]), (1, ids[0]))
        self.assertEqual(self.post("trash/delete", ids=ids).json(), {"deleted": 0, "left": 0})  # only from Trash

        self.post("delete", ids=ids)
        self.assertEqual(self.post("trash/delete").json(), {"deleted": 1, "left": 0})
        self.assertFalse(os.path.exists(self.file) or os.path.exists(self.source) or Photo.all_kinds.exists())

    def test_its_heart_and_caption_wait_with_it(self):
        self.post("favourite", ids=[str(self.photo.id)])
        self.post(f"{self.photo.id}/caption", caption="Picnic")

        def found():
            return [len(self.client.get(f"/api/v3/photos/{q}").json()["items"])
                    for q in ("timeline?favourites=true", "search?q=picnic", "search?q=favourites")]
        self.assertEqual(found(), [1, 1, 1])
        self.trashed()
        self.assertEqual(found(), [0, 0, 0])
        self.assertEqual(self.post("favourite", ids=[str(self.photo.id)]).json(), {"changed": 0})
        self.assertEqual(self.client.get("/api/v3/photos/trash").json()["items"][0]["caption"], "Picnic")
        trash.restore([self.photo])
        self.assertEqual(found(), [1, 1, 1])

    def test_only_owners_and_editors_see_it_and_hidden_photos_stay_hidden(self):
        self.trashed()
        viewer = User.objects.create_user("vic", password="pw")
        member = LibraryMember.objects.create(library=self.library, user=viewer, role="viewer")
        self.client.force_login(viewer)
        ids = [str(self.photo.id)]
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.post("trash/restore", ids=ids).json(), {"restored": 0})
        self.assertEqual(self.post("trash/delete", ids=ids).json(), {"deleted": 0, "left": 0})
        self.assertEqual(self.client.get(f"/api/v3/photos/{ids[0]}/details?trash=true").status_code, 404)
        member.role = "editor"
        member.save()
        self.assertEqual(self.listed(), ids)

        Photo.all_kinds.update(hidden=True)
        self.client.force_login(self.user)
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.post("trash/delete").json(), {"deleted": 0, "left": 0})
        self.post("hidden-mode", show=True)
        self.assertEqual(self.listed(), ids)

    def test_the_list_pages_without_a_query_per_photo(self):
        Photo.objects.bulk_create(Photo(owner=self.user, library=self.library, filepath=f"{n}.jpg") for n in range(5))
        trash.put(list(Photo.objects.all()))
        self.listed()  # the day's first call is counted with other queries than the next
        with CaptureQueriesContext(connection) as four:
            first = self.client.get("/api/v3/photos/trash?limit=4").json()
        with CaptureQueriesContext(connection) as two:
            rest = self.client.get(f"/api/v3/photos/trash?limit=4&offset={first['next_offset']}").json()
        self.assertEqual((len(rest["items"]), rest["next_offset"], len(four)), (2, None, len(two)))
        self.assertEqual(len({p["id"] for p in first["items"] + rest["items"]}), 6)


class TrashIngestTests(TrashCase):
    def test_a_copy_left_in_ingest_doesnt_bring_it_back_but_adding_it_again_does(self):
        self.trashed()
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual((Photo.all_kinds.count(), Photo.objects.count()), (1, 0))
        jpeg(self.ingest + "again/IMG_1.JPG")  # the same bytes, put there since
        self.assertEqual(self.run_ingest(), [self.photo])
        self.assertEqual(self.paths(), ["2024/5/IMG_1.JPG"])

        self.trashed()  # a file named by hand counts as adding it, however old it is
        self.assertEqual(ingest_paths(self.library, self.user, [self.source], Run(held="leave")), [self.photo])

    def test_a_raw_whose_photo_is_in_trash_waits_in_ingest(self):
        self.trashed()
        with open(self.ingest + "IMG_1.CR2", "wb") as f:
            f.write(b"raw")
        self.run_ingest()
        self.assertTrue(os.path.isfile(self.ingest + "IMG_1.CR2"))
        self.assertFalse(Photo.all_kinds.get().raw_filepath)

    def test_a_raw_in_trash(self):
        with open(self.ingest + "DSC_1.NEF", "wb") as f:
            f.write(b"raw")
        when = datetime.datetime(2024, 5, 6, 7, 8, 9)
        with mock.patch.object(ingest, "_extract_date_taken", return_value=when), \
                mock.patch.object(ingest.imaging, "raw_preview", return_value=(b"", 1)):
            raw, = self.run_ingest()
            trash.put([raw])
            self.assertEqual(self.run_ingest(), [])  # it was in Ingest all along
            jpeg(self.ingest + "DSC_1.JPG")  # its photo comes in on its own: with the RAW, it would go for good
            photo, = self.run_ingest()
            self.assertEqual((photo.filepath, photo.raw_filepath), ("2024/5/DSC_1.JPG", None))
            again = ingest_paths(self.library, self.user, [self.ingest + "DSC_1.NEF"], Run(held="leave"))
            self.assertEqual(again, [raw])
            self.assertEqual(Photo.objects.count(), 3)

    def test_a_raw_added_again_restores_its_photo(self):
        with open(self.ingest + "IMG_1.CR2", "wb") as f:
            f.write(b"raw")
        self.run_ingest()
        self.photo.refresh_from_db()
        self.assertTrue(self.photo.raw_filepath)
        self.trashed()
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual(ingest_paths(self.library, self.user, [self.ingest + "IMG_1.CR2"], Run(held="drop")), [self.photo])
        self.assertTrue(Photo.objects.filter(id=self.photo.id).exists())


class CleanUpTests(TrashCase):
    def test_goes_for_good_after_its_days_but_not_a_copy_added_since(self):
        self.trashed(29)
        empty_old_trash()
        self.assertTrue(os.path.isfile(self.file))
        self.trashed(31)  # the Ingest copy is from today: added again, not ingested yet
        empty_old_trash()
        self.assertFalse(os.path.exists(self.file) or Photo.all_kinds.exists())
        self.assertTrue(os.path.isfile(self.source))

    def test_waits_for_a_library_whose_disk_is_offline(self):
        self.trashed(31)
        os.rename(self.lib, self.dir + "/unmounted")
        with self.assertLogs("apps.photos.trash", "WARNING"):
            empty_old_trash()
        self.assertTrue(Photo.all_kinds.exists())
        os.rename(self.dir + "/unmounted", self.lib)
        empty_old_trash()
        self.assertFalse(Photo.all_kinds.exists())

    def test_an_originals_own_row_goes_and_comes_back_with_its_photo(self):
        original = Photo.objects.create(owner=self.user, library=self.library, filepath="IMG_1_orig.JPG")
        Photo.objects.filter(id=self.photo.id).update(orig_filepath=original.filepath)
        self.photo.refresh_from_db()
        trash.put([self.photo])
        self.assertEqual(Photo.objects.count(), 0)
        trash.restore([self.photo])
        self.assertEqual(Photo.objects.count(), 2)
