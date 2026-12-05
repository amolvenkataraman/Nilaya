import datetime
import os
import shutil
import tempfile
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from users.models import ComptechUser

from .models import Album, Album_Subscriber, Photo, ShareAlbum, ShareAlbum_Photo


class TimelineFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = ComptechUser.objects.create_user("pat", password="pw")
        album = Album.objects.create(name="Phone", owner=cls.user, location="/tmp/")
        Album_Subscriber.objects.create(album=album, user=cls.user, subscribe_type=0)

        def photo(day, **kw):
            when = timezone.make_aware(datetime.datetime(*day, 12, 0))
            return Photo.objects.create(owner=cls.user, album=album, filepath=f"{day}.jpg", orientation="",
                                        date_taken=when, **kw)

        cls.paris = photo((2024, 3, 10), location_city="Paris", location_country="France", latitude=48.85,
                          longitude=2.35, camera_make="Canon", camera_model="R6", size_total=300)
        cls.toronto = photo((2024, 3, 2), location_city="Toronto", location_country="Canada", latitude=43.65,
                            longitude=-79.38)
        cls.old = photo((2023, 1, 5))

    def ids(self, **q):
        self.client.force_login(self.user)
        r = self.client.get("/api/v2/photos/timeline", q)
        self.assertEqual(r.status_code, 200, r.content)
        return [p["id"] for p in r.json()["items"]]

    def test_free_text_camera_make_map_area_and_oldest_first(self):
        self.assertEqual(self.ids(q="paRI"), [str(self.paris.id)])
        self.assertEqual(self.ids(camera_make="can"), [str(self.paris.id)])
        self.assertEqual(self.ids(north=50, south=40, east=5, west=-90), [str(self.paris.id), str(self.toronto.id)])
        first = self.client.get("/api/v2/photos/timeline", {"order": "oldest", "limit": 2}).json()
        self.assertEqual([p["id"] for p in first["items"]], [str(self.old.id), str(self.toronto.id)])
        rest = self.ids(order="oldest", before=first["next_before"], before_id=first["next_before_id"])
        self.assertEqual(rest, [str(self.paris.id)])

    def test_have_reports_which_file_hashes_are_in_your_libraries(self):
        Photo.objects.filter(id=self.paris.id).update(md5_hash="a" * 32)
        stranger = ComptechUser.objects.create_user("sam", password="pw")
        for user, expected in ((self.user, {"a" * 32: str(self.paris.id)}), (stranger, {})):
            self.client.force_login(user)
            r = self.client.post("/api/v2/photos/have", {"md5": ["A" * 32, "b" * 32]}, content_type="application/json")
            self.assertEqual((r.status_code, r.json()), (200, expected))


class SuperlativesTests(TestCase):
    def test_rankings_count_an_imported_original_once_and_rank_days(self):
        user = ComptechUser.objects.create_user("sup", password="pw")
        album = Album.objects.create(name="Camera", owner=user, location="/tmp/")
        Album_Subscriber.objects.create(album=album, user=user, subscribe_type=0)
        day = timezone.make_aware(datetime.datetime(2024, 5, 1, 12))
        mk = lambda name, **kw: Photo.objects.create(owner=user, album=album, filepath=name, orientation="", date_taken=day, **kw)
        clip = mk("clip.mp4", video=True, length=90, size=1000, size_total=5000, orig_filepath="clip_orig.mov")
        mk("clip_orig.mov", video=True, length=90, size=4000, size_total=4000)  # the original, imported again
        raw = mk("p.jpg", size=200, size_total=900, raw_filepath="p.cr2", megapixels=24.0)
        mk("p.cr2", size=700, size_total=700)  # the RAW, imported again
        self.client.force_login(user)
        get = lambda cat: self.client.get(f"/api/v2/photos/superlatives/{cat}", {"limit": 20}).json()
        self.assertEqual([i["id"] for i in get("biggest-files")["items"]], [str(clip.id), str(raw.id)])
        self.assertEqual([i["id"] for i in get("biggest-orig-videos")["items"]], [str(clip.id)])
        self.assertEqual([i["id"] for i in get("biggest-raw")["items"]], [str(raw.id)])
        self.assertEqual(get("biggest-overhead")["summary"]["count"], 2)
        days = get("day-longest-video-time")["days"]
        self.assertEqual([(d["date"], d["videos"], d["length_s"]) for d in days], [("2024-05-01", 1, 90)])


class YearToDateTests(TestCase):
    def test_ytd_starts_on_the_users_first_day_of_the_year_in_summer_too(self):
        import pytz
        user = ComptechUser.objects.create_user("ytd", password="pw")  # Canada/Eastern, days begin at 5 am
        album = Album.objects.create(name="Camera", owner=user, location="/tmp/")
        Album_Subscriber.objects.create(album=album, user=user, subscribe_type=0)
        tz = pytz.timezone("Canada/Eastern")
        for i, wall in enumerate(((2025, 12, 31, 23, 30), (2026, 1, 1, 3, 0),  # last year's days
                                  (2026, 1, 1, 6, 0), (2025, 1, 1, 6, 0), (2025, 7, 16, 9, 0))):
            Photo.objects.create(owner=user, album=album, filepath=f"{i}.jpg", orientation="",
                                 date_taken=tz.localize(datetime.datetime(*wall)))
        self.client.force_login(user)
        with mock.patch("photos.api_insights.timezone.now", return_value=tz.localize(datetime.datetime(2026, 7, 15, 12))):
            ytd = self.client.get("/api/v2/photos/stats").json()["periods"]["ytd"]
        # This year: 1 Jan 6 am only. Last year to 15 July: 1 Jan 2025 6 am, 31 Dec 23:30 isn't before 15 July.
        self.assertEqual(ytd, {"count": 1, "previous": 1})


class PublicAlbumTests(TestCase):
    """What signed-out visitors may use: public shared albums."""

    @classmethod
    def setUpTestData(cls):
        cls.owner = ComptechUser.objects.create_user("ann", password="pw", first_name="Ann")
        album = Album.objects.create(name="Camera", owner=cls.owner, location="/tmp/")
        when = timezone.make_aware(datetime.datetime(2024, 3, 10, 12))
        cls.shown = Photo.objects.create(owner=cls.owner, album=album, filepath="a.jpg", orientation="", date_taken=when)
        secret = Photo.objects.create(owner=cls.owner, album=album, filepath="b.jpg", orientation="", date_taken=when,
                                      hidden=True)
        cls.album = ShareAlbum.objects.create(owner=cls.owner, name="Trip", public=True, cover_photo=secret)
        for p in (cls.shown, secret):
            ShareAlbum_Photo.objects.create(sharealbum=cls.album, photo=p)

    def test_public_albums_show_without_hidden_photos_and_private_ones_only_to_members(self):
        info = self.client.get(f"/api/v2/photos/public/albums/{self.album.id}").json()
        self.assertEqual((info["name"], info["owner"], info["photos"], info["member"]), ("Trip", "Ann", 1, False))
        self.assertIn(str(self.shown.id), info["cover_url"])  # not the hidden cover
        items = self.client.get(f"/api/v2/photos/public/albums/{self.album.id}/photos").json()["items"]
        self.assertEqual([p["id"] for p in items], [str(self.shown.id)])
        ShareAlbum.objects.filter(id=self.album.id).update(public=False)
        self.assertEqual(self.client.get(f"/api/v2/photos/public/albums/{self.album.id}").status_code, 404)
        self.client.force_login(self.owner)
        self.assertTrue(self.client.get(f"/api/v2/photos/public/albums/{self.album.id}").json()["member"])


class DeletePermissionTests(TestCase):
    """Deleting removes files from disk: only library owners/editors may, never viewers."""

    def setUp(self):
        self.owner = ComptechUser.objects.create_user("own", password="pw")
        self.viewer = ComptechUser.objects.create_user("vie", password="pw")
        self.album = Album.objects.create(name="Camera", owner=self.owner, location="/nonexistent/")
        Album_Subscriber.objects.create(album=self.album, user=self.owner, subscribe_type=0)
        Album_Subscriber.objects.create(album=self.album, user=self.viewer, subscribe_type=2)
        self.photo = Photo.objects.create(owner=self.owner, album=self.album, filepath="a.jpg", orientation="1",
                                          date_taken=timezone.now())

    def test_viewers_cannot_delete_but_owners_can(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.post(f"/api/v2/photos/{self.photo.id}/delete-original").status_code, 403)
        r = self.client.post("/api/v2/photos/delete", {"ids": [str(self.photo.id)]}, content_type="application/json")
        self.assertEqual(r.json(), {"deleted": 0})
        self.assertTrue(Photo.objects.filter(id=self.photo.id).exists())
        self.client.force_login(self.owner)
        r = self.client.post("/api/v2/photos/delete", {"ids": [str(self.photo.id)]}, content_type="application/json")
        self.assertEqual(r.json(), {"deleted": 1})
        self.assertFalse(Photo.objects.filter(id=self.photo.id).exists())

    def test_deletes_and_location_saves_refresh_the_summary_views(self):
        Photo.objects.filter(id=self.photo.id).update(latitude=48.85, longitude=2.35, location_city="Paris", location_country="FR")
        self.client.force_login(self.owner)
        with mock.patch("photos.cache.schedule_matview_refresh") as refresh, self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/api/v2/photos/{self.photo.id}/location", {"lat": None, "lng": None},
                             content_type="application/json")
            self.photo.refresh_from_db()
            self.assertEqual((self.photo.latitude, self.photo.location_city), (None, None))  # the place went too
            self.client.post("/api/v2/photos/delete", {"ids": [str(self.photo.id)]}, content_type="application/json")
        self.assertEqual([c.args for c in refresh.call_args_list], [(("photos_photo_location_cache",),), ()])

    def test_add_and_remove_from_a_shared_album(self):
        sa = ShareAlbum.objects.create(owner=self.owner, name="Best")
        self.client.force_login(self.viewer)  # not an editor of the album
        r = self.client.post(f"/api/v2/photos/albums/{sa.id}/photos", {"ids": [str(self.photo.id)]}, content_type="application/json")
        self.assertEqual(r.status_code, 404)
        self.client.force_login(self.owner)
        r = self.client.post(f"/api/v2/photos/albums/{sa.id}/photos", {"ids": [str(self.photo.id)]}, content_type="application/json")
        self.assertEqual(r.json(), {"added": [str(self.photo.id)]})
        r = self.client.delete(f"/api/v2/photos/albums/{sa.id}/photos", {"ids": [str(self.photo.id)]}, content_type="application/json")
        self.assertEqual(r.json(), {"removed": 1})



class GeoGamesTests(TestCase):
    """Geoguessr (guess where a photo was taken) and the location-entry tool (set locations for photos without one)."""

    def setUp(self):
        self.owner = ComptechUser.objects.create_user("geo1", password="pw")
        self.viewer = ComptechUser.objects.create_user("geo2", password="pw")
        album = Album.objects.create(name="Camera", owner=self.owner, location="/nonexistent/")
        Album_Subscriber.objects.create(album=album, user=self.owner, subscribe_type=0)
        Album_Subscriber.objects.create(album=album, user=self.viewer, subscribe_type=2)
        now = timezone.now()
        self.tagged = Photo.objects.create(owner=self.owner, album=album, filepath="t.jpg", orientation="1",
                                           date_taken=now, latitude=43.47, longitude=-80.54)
        self.untagged = Photo.objects.create(owner=self.owner, album=album, filepath="u.jpg", orientation="1", date_taken=now)

    def test_game_round_and_next_photo_to_locate(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get("/api/v2/photos/game/round").json()["id"], str(self.tagged.id))
        self.assertEqual(self.client.get("/api/v2/photos/locate/next").json()["id"], str(self.untagged.id))
        self.assertEqual(self.client.get(f"/api/v2/photos/locate/next?exclude={self.untagged.id}").status_code, 404)  # skipped
        broken = Photo.objects.create(owner=self.owner, album=self.tagged.album, filepath="b.jpg", orientation="1",
                                      date_taken=timezone.now(), latitude=43.46, longitude=0.0)  # phone GPS bug
        self.assertEqual(self.client.get("/api/v2/photos/locate/next?zero=true").json()["id"], str(broken.id))
        self.assertEqual(self.client.get("/api/v2/photos/points", {"south": 40, "west": -1, "north": 50, "east": 1}).json(), [])

    def test_only_owners_and_editors_can_set_a_location(self):
        body = {"lat": 48.85, "lng": 2.35}
        self.client.force_login(self.viewer)
        r = self.client.post(f"/api/v2/photos/{self.untagged.id}/location", body, content_type="application/json")
        self.assertEqual(r.status_code, 404)
        self.untagged.refresh_from_db()
        self.assertIsNone(self.untagged.latitude)
        self.client.force_login(self.owner)
        r = self.client.post(f"/api/v2/photos/{self.untagged.id}/location", body, content_type="application/json")
        self.assertEqual((r.status_code, round(r.json()["lat"], 2)), (200, 48.85))
        bad = self.client.post(f"/api/v2/photos/{self.untagged.id}/location", {"lat": 95, "lng": 0}, content_type="application/json")
        self.assertEqual(bad.status_code, 422)
        r = self.client.post(f"/api/v2/photos/{self.untagged.id}/location", {"lat": None, "lng": None}, content_type="application/json")
        self.assertEqual((r.status_code, r.json()["lat"]), (200, None))  # cleared


class SignedMediaUrlTests(TestCase):
    def test_encoded_urls_verify_for_awkward_names_and_carry_the_thumbnail_version(self):
        """The signature covers the percent-encoded path and ?v= as sent, like nginx's secure_link_secret."""
        user = ComptechUser.objects.create_user("lee", password="pw")
        with tempfile.TemporaryDirectory() as root, override_settings(PHOTOS_ROOT=root + "/", PRIVATE_ROOT=root + "/"):
            name = "Trip 2024/a #1?b%c ü.jpg"
            files = {name: b"photo", "photo_cache/thumbnail/{id}.webp": b"thumb"}
            album = Album.objects.create(name="Phone", owner=user, location=root + "/")
            Album_Subscriber.objects.create(album=album, user=user, subscribe_type=0)
            photo = Photo.objects.create(owner=user, album=album, filepath=name, orientation="", thumb_version=2,
                                         date_taken=timezone.now())
            for path, body in files.items():
                path = os.path.join(root, path.format(id=photo.id))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:
                    f.write(body)
            self.client.force_login(user)
            item = self.client.get("/api/v2/photos/timeline").json()["items"][0]
            self.assertTrue(item["thumb_url"].endswith(".webp?v=2"))
            self.assertNotIn(" ", item["url"])
            for url, body in ((item["url"], b"photo"), (item["thumb_url"], b"thumb")):
                r = self.client.get(url)
                self.assertEqual((r.status_code, b"".join(r.streaming_content)), (200, body), url)
            self.assertEqual(self.client.get(item["thumb_url"].replace("v=2", "v=3")).status_code, 404)

    def test_stored_hashes_sign_the_raw_path_and_the_unversioned_thumbnail(self):
        """photo_hash/thumbnail_hash are what clients outside Nilaya build links from (raw path, no ?v=): pinned to
        md5(path + SALT) so moving code around can't change them under those links."""
        import hashlib

        from django.conf import settings
        user = ComptechUser.objects.create_user("kim", password="pw")
        album = Album.objects.create(name="Phone", owner=user, location=settings.PHOTOS_ROOT + "Camera/")
        photo = Photo(owner=user, album=album, filepath="2026/7/20260723_000439(1).jpg", thumb_version=3)
        photo.save()
        photo.regen_hashes()
        md5 = lambda s: hashlib.md5((s + settings.SALT).encode()).hexdigest()  # noqa: E731, S324
        self.assertEqual(photo.photo_hash, md5("Camera/2026/7/20260723_000439(1).jpg"))
        self.assertEqual(photo.thumbnail_hash, md5(f"photo_cache/thumbnail/{photo.id}.webp"))


@override_settings(PHOTOS_ROOT=tempfile.gettempdir() + "/")
class HeifTests(TestCase):
    """HEIF photos (photos/imaging.py): ingest reads their date, camera and location; browsers get a JPEG."""

    @classmethod
    def setUpTestData(cls):
        from PIL import Image, TiffImagePlugin

        from . import imaging
        imaging.register()
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        cls.user = ComptechUser.objects.create_user("hana", password="pw")
        cls.album = Album.objects.create(name="iPhone", owner=cls.user, location=cls.dir + "/")
        exif = Image.Exif()
        exif[0x010F], exif[0x0110] = "Apple", "iPhone 15"
        exif.get_ifd(0x8769)[36867] = "2024:05:06 07:08:09"  # DateTimeOriginal
        r = TiffImagePlugin.IFDRational
        exif.get_ifd(0x8825).update({1: "N", 2: (r(43), r(28), r(12)), 3: "W", 4: (r(80), r(32), r(24)),
                                     5: b"\x00", 6: r(331)})
        # Upright 300x200 (wide) picture, as a phone stores it: sideways pixels plus an orientation to turn them.
        img = Image.new("RGB", (300, 200), (200, 40, 40))
        img.paste((40, 40, 200), (0, 0, 150, 200))
        exif[0x0112] = 6
        img.transpose(Image.Transpose.ROTATE_90).save(f"{cls.dir}/IMG_0001.HEIC", quality=90, exif=exif.tobytes())
        cls.photo = Photo.objects.create(owner=cls.user, album=cls.album, filepath="IMG_0001.HEIC", orientation="")

    def test_date_camera_location_and_size(self):
        from .indeximg import _extract_date_taken
        self.assertEqual(_extract_date_taken(self.photo.get_filepath()), datetime.datetime(2024, 5, 6, 7, 8, 9))
        p = self.photo
        p.update_info_photo()
        self.assertEqual((p.camera_make, p.camera_model), ("Apple", "iPhone 15"))
        self.assertAlmostEqual(p.latitude, 43 + 28 / 60 + 12 / 3600, places=5)
        self.assertAlmostEqual(p.longitude, -(80 + 32 / 60 + 24 / 3600), places=5)
        self.assertAlmostEqual(p.altitude, 331)
        self.assertEqual((p.width, p.height), (300, 200))  # turned once, not twice

    def test_thumbnail_and_blur(self):
        from .AI.quality import blur_score
        with tempfile.TemporaryDirectory() as thumbs, override_settings(THUMBNAIL_DIR=thumbs + "/"):
            self.photo.gen_thumbnail()
            self.assertEqual((self.photo.thumbnail_width, self.photo.thumbnail_height), (300, 200))
        self.assertIsNotNone(blur_score(self.photo.get_filepath()))

    def test_browsers_get_a_jpeg_and_downloads_the_original(self):
        from io import BytesIO

        from PIL import Image

        from . import signed
        url = signed.view_url(self.photo)
        self.assertTrue(url.startswith("/photo_view/"), url)
        self.assertEqual(signed.file_url(self.photo).split("/", 3)[3], url.split("/", 3)[3])
        r = self.client.get(url)  # no sign-in: the signature is the permission, as for /photo_cdn/
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        self.assertIn("immutable", r["Cache-Control"])
        with Image.open(BytesIO(r.content)) as jpeg:
            self.assertEqual(jpeg.size, (300, 200))
            self.assertFalse(jpeg.getexif())  # no location or camera details
            left, right = jpeg.getpixel((20, 100)), jpeg.getpixel((280, 100))
            self.assertGreater(left[2], left[0])   # blue half on the left: upright
            self.assertGreater(right[0], right[2])

    def test_view_refuses_bad_signatures_other_files_and_escapes(self):
        from . import signed
        path = signed.view_url(self.photo).split("/", 3)[3]
        self.assertEqual(self.client.get(f"/photo_view/{'0' * 32}/{path}").status_code, 404)
        jpg = signed.signed_url("photo_view", self.photo.get_path().replace(".HEIC", ".jpg"))
        self.assertEqual(self.client.get(jpg).status_code, 404)  # only HEIF is converted
        escape = signed.signed_url("photo_view", "../etc/x.heic")
        self.assertEqual(self.client.get(escape).status_code, 404)
        from PIL import Image
        Image.new("RGB", (8, 8)).save(f"{self.dir}/fake.heic", "PNG")  # not HEIF inside: refused, not decoded
        fake = Photo(album=self.album, filepath="fake.heic")
        self.assertEqual(self.client.get(signed.view_url(fake)).status_code, 404)

    def test_other_photos_are_shown_as_they_are(self):
        from . import signed
        jpeg = Photo(album=self.album, filepath="2024/5/a.jpg")
        self.assertEqual(signed.view_url(jpeg), signed.file_url(jpeg))
