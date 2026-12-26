"""Files that can't be opened stay in Ingest and are listed with the reason (photos/broken.py); a cut-off photo that
still mostly shows comes in."""

import os
from io import BytesIO
from unittest import mock

from PIL import Image

from apps.photos import broken
from apps.photos.models import LibraryMember, Photo
from apps.photos.tasks import ingest_all_photos

from .test_ingest import IngestCase


def picture(fmt="JPEG"):
    """A photo with something in every part of it, as bytes."""
    out = BytesIO()
    Image.effect_noise((600, 450), 90).convert("RGB").save(out, fmt)
    return out.getvalue()


class BrokenFileTests(IngestCase):
    def put(self, name, data):
        os.makedirs(os.path.dirname(self.ingest + name), exist_ok=True)
        with open(self.ingest + name, "wb") as f:
            f.write(data)

    def listed(self):
        data = self.client.get("/api/v3/photos/libraries/manage").json()["libraries"][0]["refused"]
        return {f["name"]: f["why"] for f in data}

    def test_they_stay_in_ingest_and_their_owner_is_told_why(self):
        whole = picture()
        self.put("Trip/empty.jpg", b"")
        self.put("notes.jpg", b"Milk, eggs, bread")
        self.put("barely.jpg", whole[:len(whole) // 10])
        self.put("half.png", picture("PNG")[:200])
        self.put("scan.tif", picture("TIFF")[:2000])
        self.put("whole.webp", picture("WEBP"))
        self.put("talk.mp4", b"not a video at all, only words")
        self.put("mostly.jpg", whole[:len(whole) * 7 // 10])
        self.put("whole.jpg", whole)
        LibraryMember.objects.get_or_create(library=self.library, user=self.user, defaults={"role": "owner"})
        self.client.force_login(self.user)
        with mock.patch("apps.photos.tasks.notify") as notify:
            ingest_all_photos()
            self.assertIn("6 files can't be opened", notify.call_args.args[2])
            ingest_all_photos()  # nothing new to say
            self.assertEqual(notify.call_count, 1)
        self.assertEqual(sorted(os.path.basename(p) for p in self.paths()), ["mostly.jpg", "whole.jpg", "whole.webp"])
        cut = Photo.objects.get(filepath__endswith="mostly.jpg")
        self.assertTrue(os.path.isfile(cut.get_thumb_filepath()) and cut.thumbnail_width)
        why = self.listed()
        self.assertEqual(why["Trip/empty.jpg"], "The file is empty")
        self.assertIn("isn't a photo", why["notes.jpg"])
        self.assertIn("% of the picture", why["barely.jpg"])
        self.assertEqual(set(why), {"Trip/empty.jpg", "notes.jpg", "barely.jpg", "half.png", "scan.tif", "talk.mp4"})
        self.assertTrue(all(os.path.isfile(self.ingest + name) for name in why))

        self.put("barely.jpg", picture())  # the copy finished
        os.remove(self.ingest + "notes.jpg")
        self.assertNotIn("notes.jpg", self.listed())  # gone at once, before the next ingest
        self.run_ingest()
        self.assertEqual(set(self.listed()), {"Trip/empty.jpg", "half.png", "scan.tif", "talk.mp4"})

        LibraryMember.objects.filter(user=self.user).update(role="viewer")
        self.assertEqual(self.listed(), {})

    def test_an_error_of_the_disk_says_nothing_about_the_file(self):
        self.put("fine.jpg", picture())
        with mock.patch("apps.photos.imaging.Image.open", side_effect=OSError(5, "Input/output error")):
            with self.assertRaises(OSError):
                broken.refuse(self.ingest + "fine.jpg")

    def test_an_upload_that_cant_be_opened_waits_in_ingest(self):
        LibraryMember.objects.get_or_create(library=self.library, user=self.user, defaults={"role": "owner"})
        self.client.force_login(self.user)
        r = self.client.post(f"/api/v3/photos/libraries/{self.library.id}/upload?name=notes.jpg", b"Milk, eggs",
                             content_type="application/octet-stream")
        self.assertEqual((r.status_code, r.json()["status"]), (202, "broken"), r.content)
        self.assertIn("isn't a photo", r.json()["message"])
        self.assertIn("Uploads/notes.jpg", self.listed())
