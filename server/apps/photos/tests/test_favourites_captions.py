"""Favourites (each person's own) and captions (one per photo, for everyone who sees it): who may set and see them,
what is read from files, and search."""

import datetime
import os

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from PIL import Image

from nilaya.users.models import User

from apps.photos import captions
from apps.photos.models import Album, AlbumMember, AlbumPhoto, Library, LibraryMember, Photo

from .test_ingest import IngestCase

XMP = """<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF
 xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/">
 <dc:description><rdf:Alt><rdf:li xml:lang="de">Der See</rdf:li><rdf:li xml:lang="x-default">{}</rdf:li></rdf:Alt>
 </dc:description></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>"""


class FavouriteAndCaptionTests(TestCase):
    def setUp(self):
        self.owner, self.viewer, self.friend, self.stranger = (
            User.objects.create_user(name, password="pw") for name in ("fay", "gus", "hal", "ida"))
        library = Library.objects.create(name="Camera", owner=self.owner, path="/tmp/photos/")
        LibraryMember.objects.create(library=library, user=self.owner, role="owner")
        LibraryMember.objects.create(library=library, user=self.viewer, role="viewer")
        base = timezone.now()
        self.photos = [Photo.objects.create(owner=self.owner, library=library, filepath=f"p{i}.jpg", orientation=1,
                                            date_taken=base - datetime.timedelta(hours=i)) for i in range(3)]
        # The first photo is in a public album `friend` was added to.
        self.album = Album.objects.create(owner=self.owner, name="Lake", public=True)
        AlbumPhoto.objects.create(album=self.album, photo=self.photos[0])
        AlbumMember.objects.create(album=self.album, user=self.friend, role="viewer")

    def post(self, user, path, body):
        self.client.force_login(user)
        return self.client.post(f"/api/v3/photos/{path}", body, content_type="application/json")

    def heart(self, user, *photos, on=True):
        return self.post(user, "favourite", {"ids": [str(p.id) for p in photos], "favourite": on}).json()["changed"]

    def listed(self, user, path="timeline?favourites=true"):
        self.client.force_login(user)
        return {p["id"]: p["favourite"] for p in self.client.get(f"/api/v3/photos/{path}").json()["items"]}

    def test_hearts_are_each_persons_own(self):
        a, b, _ = self.photos
        self.assertEqual((self.heart(self.owner, a, b), self.heart(self.owner, a)), (2, 0))
        self.assertEqual(self.heart(self.viewer, b), 1)
        self.assertEqual(self.heart(self.stranger, a), 0)  # can't see it
        self.assertEqual(self.listed(self.owner), {str(a.id): True, str(b.id): True})
        self.assertEqual(self.listed(self.viewer, "timeline"), {str(p.id): p == b for p in self.photos})
        self.heart(self.owner, a, on=False)
        self.assertEqual(self.listed(self.owner, "search?q=favourites"), {str(b.id): True})

    def test_a_shared_albums_photo_can_be_a_favourite_while_you_are_in_the_album(self):
        self.assertEqual(self.heart(self.friend, *self.photos), 1)
        self.assertEqual(self.listed(self.friend), {str(self.photos[0].id): True})
        AlbumMember.objects.all().delete()
        self.assertEqual(self.listed(self.friend), {})

    def test_a_page_reads_its_hearts_in_the_same_query(self):
        self.heart(self.owner, *self.photos)
        with CaptureQueriesContext(connection) as queries:
            self.assertTrue(all(self.listed(self.owner, "timeline").values()))
        self.assertEqual(sum("photos_favourite" in q["sql"] for q in queries), 1)

    def test_owners_and_editors_caption_and_a_public_album_shows_captions_but_no_hearts(self):
        a = self.photos[0]
        path = f"{a.id}/caption"
        self.assertEqual(self.post(self.viewer, path, {"caption": "No"}).status_code, 404)
        self.assertEqual(self.post(self.owner, path, {"caption": " Cold swim\r\nat dawn "}).json()["caption"], "Cold swim\nat dawn")
        self.heart(self.owner, a)
        for signed_in in (True, False):  # its owner, then anyone with the link
            if not signed_in:
                self.client.logout()
            shown = self.client.get(f"/api/v3/photos/public/albums/{self.album.id}/photos").json()["items"][0]
            self.assertEqual((shown["caption"], shown["favourite"]), ("Cold swim\nat dawn", False))

    def test_search_finds_captions(self):
        for p, text, tags in zip(self.photos, ("Mia's first dog, 5 weeks old", "Picnic by the lake", ""), ([], [], [92])):
            Photo.objects.filter(id=p.id).update(caption=text, ai_index_info={"objects": tags})
        a, b, c = (str(p.id) for p in self.photos)
        year = timezone.localtime().year
        for q, expected in (("dog", {a, c}),  # the words themselves, or what the detector saw
                            ("dog picnic", {a, c} & {b}), (f"picnic {year}", {b}), (f"picnic {year - 9}", set()),
                            ("first dog", {a}), ("icnic", set())):  # whole words, or their start
            with self.subTest(q=q):
                self.assertEqual(set(self.listed(self.owner, f"search?q={q}")), expected)


class CaptionFileTests(IngestCase):
    def photo(self, name, description=None, sidecar=None):
        exif = Image.Exif()
        exif.get_ifd(0x8769)[36867] = "2024:05:06 07:08:09"
        if description:
            exif[0x010E] = description.encode()  # UTF-8, as phones write it
        Image.new("RGB", (64, 48), (len(name), 90, 90)).save(self.ingest + name, "JPEG", exif=exif.tobytes())
        if sidecar:
            with open(self.ingest + name + ".xmp", "w", encoding="utf-8") as f:
                f.write(sidecar)

    def test_import_takes_the_files_caption_but_not_what_cameras_write(self):
        self.photo("said.jpg", "Café at the lake")
        self.photo("both.jpg", "In the file", XMP.format("In the sidecar"))
        self.photo("camera.jpg", "OLYMPUS DIGITAL CAMERA         ")
        self.photo("drone.jpg", "DCIM\\100MEDIA\\DJI_0001.JPG")
        self.photo("broken.jpg", None, "<x:xmpmeta")
        self.run_ingest()
        self.assertEqual({os.path.basename(p.filepath): p.caption for p in Photo.objects.all()},
                         {"said.jpg": "Café at the lake", "both.jpg": "In the sidecar", "camera.jpg": "", "drone.jpg": "",
                          "broken.jpg": ""})

    def test_reading_captions_later_leaves_written_and_cleared_ones(self):
        for name in ("old", "cleared", "gone"):
            self.photo(f"{name}.jpg", f"From {name}")
        self.run_ingest()
        old, cleared, gone = (Photo.objects.get(filepath__endswith=f"{name}.jpg") for name in ("old", "cleared", "gone"))
        Photo.objects.filter(id__in=[old.id, gone.id]).update(caption=None)  # imported before captions were read
        Photo.objects.filter(id=cleared.id).update(caption="")
        os.rename(gone.get_filepath(), gone.get_filepath() + ".away")
        self.assertEqual(captions.read_missing(), {"total": 2, "found": 1, "missing": 1})
        self.assertEqual([Photo.objects.get(id=p.id).caption for p in (old, cleared, gone)], ["From old", "", None])
        self.assertEqual(captions.read_missing()["total"], 1)  # only the one that wasn't there
