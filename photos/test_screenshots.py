"""Screenshots arriving and moving: per-device Ingest folders, dates from names, routing out of photo ingest, the
review list, moves between kinds, and ingest not importing a routed or moved screenshot twice."""

import datetime
import os
from unittest import mock

from django.db.models import Value
from django.db.models.functions import Replace
from django.test import override_settings
from PIL import Image

from .models import Album, Album_Subscriber, Photo, ShareAlbum, ShareAlbum_Photo
from .screenshots import detect, moves
from .screenshots.ingest import device
from .screenshots.models import Screenshot, ScreenshotCandidate
from .test_ingest import IngestCase, jpeg

NOW = datetime.date.today()
THIS_MONTH = f"{NOW.year}/{NOW.month}/"  # files with no date in name or EXIF are dated by their mtime: now


def png(path, size=(1080, 2400), colour=(30, 30, 30), software=None):
    """A PNG like a phone's screenshot; `software` writes Android's camera-less EXIF."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    exif = Image.Exif()
    if software:
        exif[0x0131] = software
    Image.new("RGB", size, colour).save(path, "PNG", exif=exif.tobytes() if software else None)
    return path


class ScreenshotCase(IngestCase):
    def setUp(self):
        super().setUp()
        Album_Subscriber.objects.create(album=self.album, user=self.user, subscribe_type=0)
        self.shots_dir = os.path.join(self.dir, "screens") + "/"
        os.makedirs(self.shots_dir + "Ingest")
        self.screens = Album.objects.create(name="Screens", owner=self.user, location=self.shots_dir,
                                            kind="screenshots")
        Album_Subscriber.all_kinds.create(album=self.screens, user=self.user, subscribe_type=0)

    def ingest_screens(self, **settings):
        from .indeximg import photo_ingest_for_album
        with override_settings(**settings):
            return photo_ingest_for_album(self.screens, self.user, refresh_matviews=False)


class DetectTests(ScreenshotCase):
    def test_names_dates_and_apps(self):
        cases = {
            "Screenshot_20250409-014028.png": ("2025-04-09 01:40:28", ""),
            "Screenshot_20260806_144414_One UI Home.jpg": ("2026-08-06 14:44:14", "One UI Home"),
            "Screenshot from 2024-08-13 16-42-57.png": ("2024-08-13 16:42:57", ""),
            "Screenshot 2023-07-28 210831.png": ("2023-07-28 21:08:31", ""),
            "Screenshot_2024-08-04_at_11.32.56_PM.png": ("2024-08-04 23:32:56", ""),
            "Screen Shot 2019-09-19 at 12.29.34 AM.png": ("2019-09-19 00:29:34", ""),
            "Screenshot_2024-01-02-10-11-12-345_com.android.chrome.jpg": ("2024-01-02 10:11:12", "com.android.chrome"),
        }
        for name, (when, app) in cases.items():
            self.assertEqual(str(detect.date_from_name(name)), when, name)
            self.assertEqual(detect.app_from_name(name), app, name)
            self.assertTrue(detect.by_path(name).strong, name)
        self.assertIsNone(detect.date_from_name("Screenshot (12).png"))  # Windows Win+PrtSc: mtime only

    def test_signals(self):
        self.assertEqual(detect.by_path("DCIM/Screenshots/20220128_222435.jpg").reason, "folder")
        self.assertIsNone(detect.by_path("DCIM/Camera/IMG_1.jpg").strength)
        reason = lambda name, **kw: detect.classify(png(self.dir + "/" + name, **kw), name).reason  # noqa: E731
        self.assertEqual(reason("a.png", software="Android 14"), "android exif")
        self.assertEqual(reason("b.png"), "screen-sized png")
        self.assertEqual(reason("c.png", size=(100, 400)), "tall png")
        self.assertEqual(reason("d.png", size=(858, 858)), "")  # an app's share card
        self.assertEqual(detect.classify(png(self.dir + "/e.png", size=(858, 858)), "e.png", {(858, 858)}).reason,
                         "screen-sized png")  # the size of one of this owner's screenshots
        self.assertIsNone(detect.classify(jpeg(self.dir + "/f.jpg", make="Google", size=(1080, 2400)), "f.jpg").strength)
        self.assertIsNone(detect.classify(self.dir + "/missing.png", "missing.png").strength)

    def test_signals_never_decode_the_pixels(self):
        # A screen-sized PNG whose pixel data is cut off: only the header is read, so it is still recognised.
        path, android = png(self.dir + "/cut.png"), png(self.dir + "/x.png", software="Android 14")
        with open(path, "r+b") as f:
            f.truncate(200)
        with mock.patch.object(Image.Image, "load", side_effect=AssertionError("decoded")):
            self.assertEqual(detect.classify(path, "cut.png").reason, "screen-sized png")
            self.assertEqual(detect.classify(android, "x.png").reason, "android exif")


class ScreenshotIngestTests(ScreenshotCase):
    def test_one_folder_per_device_dated_by_name(self):
        png(self.shots_dir + "Ingest/Pixel 9/Screenshot_20250409-014028_Chrome.png", software="Android 14")
        png(self.shots_dir + "Ingest/Work laptop/Screenshot from 2024-08-13 16-42-57.png", size=(1920, 1080))
        png(self.shots_dir + "Ingest/loose.png", size=(400, 300))
        self.assertEqual(len(self.ingest_screens()), 3)
        shots = {s.filepath: s for s in Screenshot.objects.all()}
        self.assertEqual(set(shots), {"Pixel 9/2025/4/Screenshot_20250409-014028_Chrome.png",
                                      "Work laptop/2024/8/Screenshot from 2024-08-13 16-42-57.png",
                                      f"Unknown/{THIS_MONTH}loose.png"})
        pixel = shots["Pixel 9/2025/4/Screenshot_20250409-014028_Chrome.png"]
        self.assertEqual((device(pixel.filepath), detect.app_from_name(pixel.filepath), pixel.kind), ("Pixel 9", "Chrome", 1))
        self.assertEqual(pixel.thumbnail_height, 480)  # the taller screenshot box
        self.assertEqual(Photo.objects.count(), 0)
        self.assertEqual(self.ingest_screens(), [])  # known by content: nothing new

    def test_ingested_like_photos_whatever_the_format(self):
        jpeg(self.shots_dir + "Ingest/Galaxy/Screenshot_20260806_144414_One UI Home.jpg", model="SM-S908U")
        shot = self.ingest_screens()[0]
        self.assertEqual(shot.filepath, "Galaxy/2026/8/Screenshot_20260806_144414_One UI Home.jpg")
        self.assertEqual(shot.camera_model, "SM-S908U")  # its details are read as for any photo
        self.assertTrue(os.path.isfile(shot.get_filepath()))


class RoutingTests(ScreenshotCase):
    def test_strong_screenshots_in_photo_ingest_go_to_the_screenshot_library(self):
        png(self.ingest + "DCIM/Screenshots/20220128_222435.png", size=(540, 960))
        png(self.ingest + "Screenshot_20250409-014028.png")
        png(self.ingest + "IMG_0001.png", size=(1080, 2400), software="Android 13")
        jpeg(self.ingest + "IMG_1234.JPG", make="Google", model="Pixel 9")
        new = self.run_ingest()
        self.assertEqual([p.filepath for p in new], ["2024/5/IMG_1234.JPG"])
        self.assertEqual(sorted(Screenshot.objects.values_list("filepath", flat=True)), [
            "Phone/2022/1/20220128_222435.png", "Phone/2025/4/Screenshot_20250409-014028.png",
            f"Phone/{THIS_MONTH}IMG_0001.png"])
        self.assertEqual(self.run_ingest(), [])  # their Ingest copies are known now
        # Known wherever it was filed: the phone's folder in Screenshots was renamed since, it isn't routed again.
        os.rename(self.shots_dir + "Phone", self.shots_dir + "Pixel")
        Screenshot.objects.update(filepath=Replace("filepath", Value("Phone/"), Value("Pixel/")))
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual(Screenshot.objects.count(), 3)

    def test_one_imported_as_a_photo_before_stays_a_photo(self):
        # In the library already, from before routing, filed where its date read then (not where it reads now):
        # one found by name, one renamed since and found by its MD5. Neither is copied to Screenshots.
        from photos.AI.duplicates import md5_hash
        for name, filed, colour in (("Screenshot_20250409-014028.png", "2019/3/Screenshot_20250409-014028.png", 30),
                                    ("Screenshot_20250410-101010.png", "2019/3/renamed.png", 90)):
            png(self.ingest + name, colour=(colour,) * 3)
            os.makedirs(self.lib + "2019/3", exist_ok=True)
            os.link(self.ingest + name, self.lib + filed)
            Photo.objects.create(owner=self.user, album=self.album, filepath=filed, orientation="1",
                                 md5_hash=md5_hash(self.lib + filed) if "renamed" in filed else None)
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual((Photo.objects.count(), Screenshot.objects.count()), (2, 0))  # not duplicated

    def test_device_is_the_phone_its_photos_come_from_or_the_computer(self):
        Photo.objects.create(owner=self.user, album=self.album, filepath="a.jpg", orientation="1",
                             camera_model="Pixel 9 Pro")
        png(self.ingest + "Screenshot_20250409-014028.png")
        png(self.ingest + "Screenshot 2024-08-04 at 11.32.56 PM.png", size=(2880, 1800))
        self.run_ingest()
        self.assertEqual(sorted(device(p) for p in Screenshot.objects.values_list("filepath", flat=True)),
                         ["Mac", "Pixel 9 Pro"])
        # The screenshot library's own folder for that phone wins when one names it.
        os.rename(self.shots_dir + "Pixel 9 Pro", self.shots_dir + "Pixel 9")
        Screenshot.objects.update(filepath=Replace("filepath", Value("Pixel 9 Pro/"), Value("Pixel 9/")))
        png(self.ingest + "Screenshot_20250501-090000.png", colour=(1, 2, 3))
        self.run_ingest()
        self.assertEqual(device(Screenshot.objects.get(filepath__contains="20250501").filepath), "Pixel 9")

    def test_routing_waits_for_the_screenshot_librarys_lock(self):
        from .indeximg import ingest_lock
        png(self.ingest + "Screenshot_20250409-014028.png")
        with ingest_lock(self.screens.pk) as held:  # its own ingest or a move is running
            self.assertTrue(held)
            self.assertEqual(self.run_ingest(), [])
        self.assertEqual(Screenshot.objects.count(), 0)
        self.assertTrue(os.path.isfile(self.ingest + "Screenshot_20250409-014028.png"))
        self.run_ingest()
        self.assertEqual(Screenshot.objects.count(), 1)

    def test_without_a_screenshot_library_they_stay_in_ingest(self):
        self.screens.delete()
        png(self.ingest + "Screenshot_20250409-014028.png")
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual(Photo.all_kinds.count(), 0)
        self.assertTrue(os.path.isfile(self.ingest + "Screenshot_20250409-014028.png"))

    def test_medium_ones_are_photos_on_the_review_list(self):
        png(self.ingest + "wallpaper.png", size=(1080, 2400))
        photo = self.run_ingest()[0]
        self.assertEqual(photo.kind, 0)
        self.assertEqual(ScreenshotCandidate.objects.get().reason, "screen-sized png")


class MoveTests(ScreenshotCase):
    def test_move_to_screenshots_and_back(self):
        png(self.ingest + "wallpaper.png", size=(1080, 2400))
        photo = self.run_ingest()[0]
        album = ShareAlbum.objects.create(owner=self.user, name="Trip", cover_photo=photo)
        ShareAlbum_Photo.objects.create(sharealbum=album, photo=photo)
        moved, failed = moves.move_many([photo], self.screens)
        self.assertEqual((moved, failed), ([photo.id], {}))
        shot = Screenshot.objects.get()
        self.assertEqual((shot.id, shot.filepath), (photo.id, f"Phone/{THIS_MONTH}wallpaper.png"))
        self.assertTrue(os.path.isfile(shot.get_filepath()))
        self.assertFalse(os.path.exists(self.lib + photo.filepath))
        self.assertFalse(ShareAlbum_Photo.objects.exists())
        album.refresh_from_db()
        self.assertIsNone(album.cover_photo_id)
        self.assertEqual(ScreenshotCandidate.objects.get().verdict, 1)
        self.assertFalse(os.path.exists(self.ingest + "wallpaper.png"))  # its Ingest copy went with it
        self.assertEqual(self.run_ingest(), [])

        moved, _ = moves.move_many([Photo.all_kinds.get(id=photo.id)], self.album)
        back = Photo.objects.get()
        self.assertEqual((back.id, back.filepath, back.thumbnail_height <= 200), (photo.id, photo.filepath, True))
        self.assertEqual(self.ingest_screens(), [])

    def test_a_photo_with_a_raw_stays(self):
        jpeg(self.ingest + "IMG_1.JPG")
        photo = self.run_ingest()[0]
        Photo.objects.filter(id=photo.id).update(raw_filepath="2024/5/IMG_1.CR2")
        _, failed = moves.move_many([Photo.objects.get()], self.screens)
        self.assertIn("RAW", failed[str(photo.id)])


class FindTests(ScreenshotCase):
    def test_report_only_unless_asked_to_list(self):
        make = lambda name, **kw: Photo.objects.create(owner=self.user, album=self.album, filepath=name,  # noqa: E731
                                                       orientation="1", **kw)
        make("2024/1/Screenshot_20240101-101010.png")
        make("2024/1/x.png", width=1080, height=2400)
        make("2024/1/y.jpg", photo_exif_tags={"Software": "Android 14"})
        make("2024/1/z.png", width=1080, height=2400, camera_make="Google")
        found = moves.find_in_photo_libraries()
        self.assertEqual(found["by_reason"], {"strong: name": 1, "medium: screen-sized png": 1, "strong: android exif": 1})
        self.assertFalse(ScreenshotCandidate.objects.exists())
        moves.find_in_photo_libraries(list_them=True)
        self.assertEqual(sorted(ScreenshotCandidate.objects.values_list("reason", flat=True)),
                         ["android exif", "name", "screen-sized png"])  # as ingest lists them
        self.assertEqual(moves.find_in_photo_libraries()["found"], 0)  # listed once


class ApiTests(ScreenshotCase):
    def setUp(self):
        super().setUp()
        png(self.shots_dir + "Ingest/Pixel/Screenshot_20250409-014028_Chrome.png")
        png(self.shots_dir + "Ingest/Pixel/Screenshot_20250410-090000.png", colour=(1, 2, 3))
        png(self.shots_dir + "Ingest/Laptop/Screenshot from 2024-08-13 16-42-57.png", size=(1920, 1080))
        self.ingest_screens()
        self.client.force_login(self.user)

    def get(self, url="", **query):
        return self.client.get(f"/api/v2/photos/screenshots{url}", query).json()

    def post(self, url, body):
        return self.client.post(f"/api/v2/photos/screenshots{url}", body, content_type="application/json").json()

    def test_list_filter_page_and_summary(self):
        page = self.get(limit=2)
        self.assertEqual([i["device"] for i in page["items"]], ["Pixel", "Pixel"])
        rest = self.get(limit=2, before=page["next_before"], before_id=page["next_before_id"])
        self.assertEqual([i["device"] for i in rest["items"]], ["Laptop"])
        self.assertEqual(len(self.get(device="Laptop")["items"]), 1)
        self.assertEqual(len(self.get(start="2025-04-10", end="2025-04-10")["items"]), 1)
        self.assertEqual(self.get(q="chrome")["items"][0]["app"], "Chrome")  # in the name, the app or the device
        self.assertEqual(len(self.get(app="Chrome")["items"]), 1)
        self.assertEqual(len(self.get(q="lapt")["items"]), 1)
        self.assertEqual(len(self.get(q="20250410")["items"]), 1)
        s = self.get("/summary")
        self.assertEqual((s["count"], s["libraries"]), (3, 1))
        self.assertEqual({d["name"]: d["count"] for d in s["devices"]}, {"Pixel": 2, "Laptop": 1})
        self.assertEqual([(a["name"], a["count"]) for a in s["apps"]], [("Chrome", 1)])
        self.assertEqual([m["name"] for m in s["months"]], ["2025-04", "2024-08"])
        one = self.get(f"/{page['items'][0]['id']}")
        self.assertEqual((one["filename"], one["device"]), ("Screenshot_20250410-090000.png", "Pixel"))

    def test_the_one_ingest_brings_in_screenshots_too(self):
        from .tasks import ingest_all_photos
        png(self.shots_dir + "Ingest/Pixel/Screenshot_20250411-101010.png", colour=(9, 9, 9))
        jpeg(self.ingest + "IMG_20250411_101010.jpg")
        with mock.patch("photos.tasks.notify") as told, mock.patch("photos.tasks.refresh_photo_location_cache"):
            ingest_all_photos(self.user.id)  # what the sidebar's "Ingest new photos" runs
        self.assertEqual(len(self.get()["items"]), 4)
        self.assertEqual(told.call_args.args[1], "Ingest finished: 1 new photo and 1 new screenshot")
        # A user whose only library holds screenshots may start it.
        Album_Subscriber.objects.filter(user=self.user).delete()
        with mock.patch("photos.tasks.ingest_all_photos.delay") as delay:
            self.assertEqual(self.client.post("/api/v2/photos/ingest").status_code, 202)
        delay.assert_called_once()

    def test_hide_delete_and_no_api_keys(self):
        from apikeys.models import ApiKey
        ids = [i["id"] for i in self.get()["items"]]
        self.assertEqual(self.post("/hide", {"ids": ids[:1]}), {"changed": 1})
        self.assertEqual(len(self.get()["items"]), 2)
        path = Screenshot.objects.get(id=ids[1]).get_filepath()
        self.assertEqual(self.post("/delete", {"ids": ids[1:2]}), {"deleted": 1})
        self.assertFalse(os.path.exists(path))
        _, token = ApiKey.issue(self.user, "k", ["photos:read"])
        self.client.logout()
        r = self.client.get("/api/v2/photos/screenshots", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(r.status_code, 401)

    def test_review_move_and_keep(self):
        png(self.ingest + "a.png", size=(1080, 2400))
        png(self.ingest + "b.png", size=(1080, 2400), colour=(9, 9, 9))
        self.run_ingest()
        listed = self.client.get("/api/v2/photos/screenshots/review").json()
        self.assertEqual(len(listed), 2)
        a, b = listed
        self.assertEqual(self.post("/review/keep", {"ids": [a["id"]]}), {"kept": 1})
        self.assertEqual(self.post("/review/move", {"ids": [b["id"]]})["moved"], [b["id"]])
        self.assertEqual(self.client.get("/api/v2/photos/screenshots/review").json(), [])
        self.assertEqual(self.get("/summary")["count"], 4)
        back = self.post("/move-to-photos", {"ids": [b["id"]]})
        self.assertEqual(back["moved"], [b["id"]])
        self.assertTrue(Photo.objects.filter(id=b["id"]).exists())
