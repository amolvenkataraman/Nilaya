"""Screenshots arriving and moving: dates from names, routing out of the photo libraries that name a screenshot
library (and none out of the others), the review list, moves between kinds, ingest not importing a routed or moved
screenshot twice, and making libraries in Photos › Libraries."""

import datetime
import io
import os
import shutil
import tempfile
from unittest import mock

from django.core.management import call_command
from django.test import override_settings
from PIL import Image

from nilaya.users.models import User

from apps.photos.models import (PHOTO, SCREENSHOT, Album, AlbumPhoto, Face, FaceAssignment, FacePerson, Library,
                                LibraryMember, Photo)
from apps.photos.screenshots import detect, moves, screens
from apps.photos.screenshots.models import Screenshot, ScreenshotCandidate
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


def monitors_png(path, layout):
    """A capture of several monitors side by side, as GNOME saves one: each monitor (width, height, top) a busy or a
    plain picture, transparent where no monitor is."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (sum(w for w, _, _ in layout), max(h + top for _, h, top in layout)), (0, 0, 0, 0))
    x = 0
    for i, (w, h, top) in enumerate(layout):
        screen = Image.new("RGBA", (w, h), (40 + 60 * i, 90, 160, 255))
        if i == 1:  # the busy one: stripes
            for y in range(0, h, 8):
                screen.paste((250, 250, 250, 255), (0, y, w, y + 3))
        img.paste(screen, (x, top))
        x += w
    img.save(path, "PNG")
    return path


class ScreenshotCase(IngestCase):
    def setUp(self):
        super().setUp()
        LibraryMember.objects.create(library=self.library, user=self.user, role="owner")
        self.shots_dir = os.path.join(self.dir, "screens") + "/"
        os.makedirs(self.shots_dir + "Ingest")
        self.screens = Library.objects.create(name="Screens", owner=self.user, path=self.shots_dir,
                                            kind="screenshots")
        LibraryMember.all_kinds.create(library=self.screens, user=self.user, role="owner")
        self.library.screenshots_to = self.screens  # the photo library sends its screenshots there
        self.library.save()

    def ingest_screens(self, **settings):
        from apps.photos.indeximg import photo_ingest_for_library
        with override_settings(**settings):
            return photo_ingest_for_library(self.screens, self.user, refresh_matviews=False)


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


class ScreensTests(ScreenshotCase):
    def test_devices(self):
        d = screens.device
        self.assertEqual([d(1080, 2400), d(1080, 9000), d(1640, 2360), d(2400, 1080, "Android 14")],
                         [screens.PHONE, screens.PHONE, screens.TABLET, screens.PHONE])
        self.assertEqual([d(1920, 1080), d(2400, 1080), d(613, 900), d(3840, 1080, monitors=2), d(None, None)],
                         [screens.COMPUTER, screens.COMPUTER, screens.COMPUTER, screens.COMPUTER, screens.UNKNOWN])

    def test_monitors_found_by_their_edges_or_split_by_screen_shape(self):
        offset = Image.open(monitors_png(self.dir + "/a.png", [(1366, 768, 300), (1920, 1080, 0), (1366, 768, 0)]))
        boxes = screens.find_monitors(offset)
        self.assertEqual(len(boxes), 3)
        w, h = offset.size
        self.assertEqual([(round(x * w / 10000), round(bw * w / 10000), round(bh * h / 10000)) for x, _, bw, bh in boxes],
                         [(0, 1366, 768), (1366, 1920, 1080), (3286, 1366, 768)])
        self.assertEqual(round(boxes[0][1] * h / 10000), 300)  # the left one sits lower
        self.assertEqual(screens.main_monitor(offset, boxes), 1)  # the biggest
        even = Image.open(monitors_png(self.dir + "/b.png", [(1920, 1080, 0), (1920, 1080, 0)]))
        boxes = screens.find_monitors(even)
        self.assertEqual(boxes, [[0, 0, 5000, 10000], [5000, 0, 5000, 10000]])
        self.assertEqual(screens.main_monitor(even, boxes), 1)  # as big as the other, and busier
        self.assertEqual(screens.find_monitors(Image.new("RGB", (2560, 1080))), [])  # an ultrawide: one screen
        self.assertIsNone(screens.read_monitors(Image.new("RGB", (1080, 2400))))
        self.assertEqual(screens.read_monitors(offset, {"boxes": [[0, 0, 1, 1]] * 3, "shown": 3})["shown"], 3)  # by hand

    def test_part_of_a_screen_is_never_several_monitors(self):
        found = lambda img, size=None: len(screens.find_monitors(img, size))  # noqa: E731
        plain = lambda *size: Image.new("RGB", size, (90, 90, 90))  # noqa: E731
        # A wide table on black, with a margin and a column after a gap: it looks like offset monitors.
        table = Image.new("RGB", (1878, 457))
        for box in ((15, 24, 1770, 445), (1786, 60, 1866, 400)):
            table.paste((0, 200, 0), box)
        self.assertEqual(found(table), 0)
        self.assertIsNone(screens.read_monitors(table))
        self.assertEqual([found(plain(*s)) for s in ((1878, 457), (2500, 700), (3000, 850), (3840, 300))], [0] * 4)
        # Whole screens still count, at fractional scaling, in other shapes and upright ones too.
        for one in ((1920, 1080), (2048, 1152), (2560, 1600), (1280, 720)):
            self.assertEqual(found(plain(one[0] * 2, one[1])), 2, one)
        upright = Image.open(monitors_png(self.dir + "/u.png", [(2560, 1440, 200), (1080, 1920, 0)]))
        self.assertEqual(found(upright.resize((1200, 633)), upright.size), 2)  # measured in the capture's own pixels
        self.assertEqual(found(plain(1200, 338), (1200, 338)), 0)
        # Black on a monitor (a letterboxed film, a terminal) doesn't end it.
        film = plain(3840, 1080)
        film.paste((0, 0, 0), (1920, 0, 3840, 90))
        film.paste((0, 0, 0), (1920, 990, 3840, 1080))
        self.assertEqual(screens.find_monitors(film), [[0, 0, 5000, 10000], [5000, 0, 5000, 10000]])
        film.paste((0, 0, 0), (2200, 0, 3000, 1080))
        self.assertEqual(screens.find_monitors(film), [[0, 0, 5000, 10000], [5000, 0, 5000, 10000]])

    def test_ingest_stores_app_device_and_monitors_and_sizes_the_thumbnail_for_them(self):
        png(self.shots_dir + "Ingest/Screenshot_20260806_144414_One UI Home.png", size=(1080, 2316), software="Android 14")
        monitors_png(self.shots_dir + "Ingest/Screenshot from 2026-05-01 01-54-14.png",
                     [(1366, 768, 300), (1920, 1080, 0), (1366, 768, 0)])
        self.ingest_screens()
        phone = Screenshot.objects.get(filepath__contains="One UI")
        self.assertEqual((phone.app, phone.device, phone.monitors), ("One UI Home", screens.PHONE, None))
        desk = Screenshot.objects.get(filepath__contains="from")
        self.assertEqual((desk.app, desk.device, len(desk.monitors["boxes"]), desk.monitors["shown"]),
                         ("", screens.COMPUTER, 3, 1))
        self.assertEqual((desk.thumbnail_width, desk.thumbnail_height), (1920, 446))  # 640 px a monitor (4652 x 1080)
        desk.app, desk.monitors = "Firefox", {**desk.monitors, "shown": 2}
        desk.save()
        desk.gen_thumbnail()  # made again: what was set by hand stays
        desk.refresh_from_db()
        self.assertEqual((desk.app, desk.monitors["shown"]), ("Firefox", 2))
        # Part of a screen, split by an older version: whole again once its thumbnail is made again.
        png(self.shots_dir + "Ingest/Screenshot from 2026-05-02 01-54-14.png", size=(1878, 457))
        self.ingest_screens()
        part = Screenshot.objects.get(width=1878)
        part.monitors = {"boxes": [[0, 0, 5000, 10000], [5000, 0, 5000, 10000]], "shown": 1}
        part.save()
        call_command("screenshot_thumbnails", stdout=io.StringIO())
        part.refresh_from_db()
        self.assertEqual((part.monitors, part.device), (None, screens.COMPUTER))
        phone.app = ""
        phone.save()
        phone.gen_thumbnail()  # an app taken off isn't read from the name again
        phone.refresh_from_db()
        self.assertEqual(phone.app, "")


class ScreenshotIngestTests(ScreenshotCase):
    def test_filed_by_year_and_month_dated_by_name(self):
        png(self.shots_dir + "Ingest/Pixel 9/Screenshot_20250409-014028_Chrome.png", software="Android 14")
        png(self.shots_dir + "Ingest/Work laptop/Screenshot from 2024-08-13 16-42-57.png", size=(1920, 1080))
        png(self.shots_dir + "Ingest/loose.png", size=(400, 300))
        self.assertEqual(len(self.ingest_screens()), 3)
        shots = {s.filepath: s for s in Screenshot.objects.all()}
        self.assertEqual(set(shots), {"2025/4/Screenshot_20250409-014028_Chrome.png",
                                      "2024/8/Screenshot from 2024-08-13 16-42-57.png", f"{THIS_MONTH}loose.png"})
        pixel = shots["2025/4/Screenshot_20250409-014028_Chrome.png"]
        self.assertEqual((detect.app_from_name(pixel.filepath), pixel.kind), ("Chrome", SCREENSHOT))
        self.assertEqual(pixel.thumbnail_height, 480)  # the taller screenshot box
        self.assertEqual(Photo.objects.count(), 0)
        self.assertEqual(self.ingest_screens(), [])  # known by content: nothing new

    def test_ingested_like_photos_whatever_the_format(self):
        jpeg(self.shots_dir + "Ingest/Galaxy/Screenshot_20260806_144414_One UI Home.jpg", model="SM-S908U")
        shot = self.ingest_screens()[0]
        self.assertEqual(shot.filepath, "2026/8/Screenshot_20260806_144414_One UI Home.jpg")
        self.assertEqual(shot.camera_model, "SM-S908U")  # its details are read as for any photo
        self.assertTrue(os.path.isfile(shot.get_filepath()))


class RoutingTests(ScreenshotCase):
    def test_strong_screenshots_in_photo_ingest_go_to_the_librarys_screenshot_library(self):
        png(self.ingest + "DCIM/Screenshots/20220128_222435.png", size=(540, 960))
        png(self.ingest + "Screenshot_20250409-014028.png")
        png(self.ingest + "IMG_0001.png", size=(1080, 2400), software="Android 13")
        jpeg(self.ingest + "IMG_1234.JPG", make="Google", model="Pixel 9")
        new = self.run_ingest()
        self.assertEqual([p.filepath for p in new], ["2024/5/IMG_1234.JPG"])
        self.assertEqual(sorted(Screenshot.objects.values_list("filepath", flat=True)), [
            "2022/1/20220128_222435.png", "2025/4/Screenshot_20250409-014028.png", f"{THIS_MONTH}IMG_0001.png"])
        self.assertEqual(self.run_ingest(), [])  # their Ingest copies are known now
        # Known wherever it was filed: one moved to another folder since isn't routed again.
        shot = Screenshot.objects.get(filepath__startswith="2022/")
        os.makedirs(self.shots_dir + "old")
        os.rename(shot.get_filepath(), self.shots_dir + "old/20220128_222435.png")
        Screenshot.objects.filter(id=shot.id).update(filepath="old/20220128_222435.png")
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual(Screenshot.objects.count(), 3)

    def test_one_imported_as_a_photo_before_stays_a_photo(self):
        # In the library already, from before routing, filed where its date read then (not where it reads now):
        # one found by name, one renamed since and found by its MD5. Neither is copied to Screenshots.
        from apps.photos.AI.duplicates import md5_hash
        for name, filed, colour in (("Screenshot_20250409-014028.png", "2019/3/Screenshot_20250409-014028.png", 30),
                                    ("Screenshot_20250410-101010.png", "2019/3/renamed.png", 90)):
            png(self.ingest + name, colour=(colour,) * 3)
            os.makedirs(self.lib + "2019/3", exist_ok=True)
            os.link(self.ingest + name, self.lib + filed)
            Photo.objects.create(owner=self.user, library=self.library, filepath=filed, orientation=1,
                                 md5_hash=md5_hash(self.lib + filed) if "renamed" in filed else None)
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual((Photo.objects.count(), Screenshot.objects.count()), (2, 0))  # not duplicated

    def test_routing_waits_for_the_screenshot_librarys_lock(self):
        from apps.photos.ingest import ingest_lock
        png(self.ingest + "Screenshot_20250409-014028.png")
        with ingest_lock(self.screens.pk) as held:  # its own ingest or a move is running
            self.assertTrue(held)
            self.assertEqual(self.run_ingest(), [])
        self.assertEqual(Screenshot.objects.count(), 0)
        self.assertTrue(os.path.isfile(self.ingest + "Screenshot_20250409-014028.png"))
        self.run_ingest()
        self.assertEqual(Screenshot.objects.count(), 1)

    def test_a_library_that_names_no_screenshot_library_routes_and_lists_nothing(self):
        self.library.screenshots_to = None
        self.library.save()
        png(self.ingest + "Screenshot_20250409-014028.png")
        png(self.ingest + "wallpaper.png", size=(1080, 2400), colour=(5, 5, 5))
        with mock.patch.object(detect, "classify") as classify:
            self.assertEqual(len(self.run_ingest()), 2)  # both plain photos, nothing even looked at
        classify.assert_not_called()
        self.assertEqual((Screenshot.objects.count(), ScreenshotCandidate.objects.count()), (0, 0))
        self.assertEqual(moves.find_in_photo_libraries()["checked"], 0)  # nor by the Find job

    def test_medium_ones_are_photos_on_the_review_list(self):
        png(self.ingest + "wallpaper.png", size=(1080, 2400))
        photo = self.run_ingest()[0]
        self.assertEqual(photo.kind, PHOTO)
        self.assertEqual(ScreenshotCandidate.objects.get().reason, "screen-sized png")


class MoveTests(ScreenshotCase):
    def test_move_to_screenshots_and_back(self):
        png(self.ingest + "wallpaper.png", size=(1080, 2400))
        photo = self.run_ingest()[0]
        album = Album.objects.create(owner=self.user, name="Trip", cover_photo=photo)
        AlbumPhoto.objects.create(album=album, photo=photo)
        moved, failed = moves.move_many([photo], self.screens)
        self.assertEqual((moved, failed), ([photo.id], {}))
        shot = Screenshot.objects.get()
        self.assertEqual((shot.id, shot.filepath), (photo.id, f"{THIS_MONTH}wallpaper.png"))
        self.assertTrue(os.path.isfile(shot.get_filepath()))
        self.assertFalse(os.path.exists(self.lib + photo.filepath))
        self.assertFalse(AlbumPhoto.objects.exists())
        album.refresh_from_db()
        self.assertIsNone(album.cover_photo_id)
        self.assertEqual(ScreenshotCandidate.objects.get().verdict, SCREENSHOT)
        self.assertFalse(os.path.exists(self.ingest + "wallpaper.png"))  # its Ingest copy went with it
        self.assertEqual(self.run_ingest(), [])

        moved, _ = moves.move_many([Photo.all_kinds.get(id=photo.id)], self.library)
        back = Photo.objects.get()
        self.assertEqual((back.id, back.filepath, back.thumbnail_height <= 200), (photo.id, photo.filepath, True))
        self.assertEqual(self.ingest_screens(), [])

    def test_a_photo_moved_to_screenshots_loses_its_faces(self):
        png(self.ingest + "selfie.png", size=(1080, 2400))
        photo = self.run_ingest()[0]
        Photo.objects.filter(id=photo.id).update(ai_index_info={"faces": 1, "blur_score": 9.0})
        face = Face.objects.create(photo=photo, x=0, y=0, w=10, h=10, score=900, model=1, embedding=bytes(512),
                                   quality=100)
        ann = FacePerson.objects.create(owner=self.user, name="Ann", centroid=bytes(512), cover=face)
        FaceAssignment.objects.create(user=self.user, face=face, person=ann, source=FaceAssignment.CONFIRMED)
        self.assertEqual(moves.move_many([Photo.objects.get(id=photo.id)], self.screens), ([photo.id], {}))
        self.assertFalse(Face.objects.exists())
        ann.refresh_from_db()  # named: kept, with no face to show
        self.assertIsNone(ann.cover_id)
        self.assertEqual(Photo.all_kinds.get(id=photo.id).ai_index_info, {"blur_score": 9.0})  # looked at again if back

    def test_moving_to_photos_deletes_the_copy_in_the_screenshot_librarys_ingest(self):
        png(self.shots_dir + "Ingest/Pixel/chart.png", size=(800, 600))
        shot = self.ingest_screens()[0]
        self.assertEqual(moves.move_many([shot], self.library), ([shot.id], {}))
        self.assertFalse(os.path.exists(self.shots_dir + "Ingest/Pixel/chart.png"))
        self.assertEqual(Photo.objects.get().filepath, f"{THIS_MONTH}chart.png")
        self.assertEqual(self.ingest_screens(), [])

    def test_a_photo_with_a_raw_stays(self):
        jpeg(self.ingest + "IMG_1.JPG")
        photo = self.run_ingest()[0]
        Photo.objects.filter(id=photo.id).update(raw_filepath="2024/5/IMG_1.CR2")
        _, failed = moves.move_many([Photo.objects.get()], self.screens)
        self.assertIn("RAW", failed[str(photo.id)])


class FindTests(ScreenshotCase):
    def test_report_only_unless_asked_to_list(self):
        make = lambda name, **kw: Photo.objects.create(owner=self.user, library=self.library, filepath=name,  # noqa: E731
                                                       orientation=1, **kw)
        make("2024/1/Screenshot_20240101-101010.png")
        make("2024/1/x.png", width=1080, height=2400)
        make("2024/1/y.jpg", exif={"Software": "Android 14"})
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
        return self.client.get(f"/api/v3/photos/screenshots{url}", query).json()

    def post(self, url, body):
        return self.client.post(f"/api/v3/photos/screenshots{url}", body, content_type="application/json").json()

    def test_list_filter_page_and_summary(self):
        page = self.get(limit=2)
        self.assertEqual([i["library"] for i in page["items"]], ["Screens", "Screens"])
        rest = self.get(limit=2, before=page["next_before"], before_id=page["next_before_id"])
        self.assertEqual(len(rest["items"]), 1)
        self.assertEqual(len(self.get(library=self.screens.id)["items"]), 3)
        self.assertEqual(len(self.get(start="2025-04-10", end="2025-04-10")["items"]), 1)
        self.assertEqual(self.get(q="chrome")["items"][0]["app"], "Chrome")  # in the name, with the app
        self.assertEqual(len(self.get(app="Chrome")["items"]), 1)
        self.assertEqual(len(self.get(q="20250410")["items"]), 1)
        s = self.get("/summary")
        self.assertEqual(s["count"], 3)
        self.assertEqual([(lib["id"], lib["count"]) for lib in s["libraries"]], [(self.screens.id, 3)])
        self.assertEqual([(a["name"], a["count"]) for a in s["apps"]], [("Chrome", 1)])
        self.assertEqual([m["name"] for m in s["months"]], ["2025-04", "2024-08"])
        one = self.get(f"/{page['items'][0]['id']}")
        self.assertEqual((one["filename"], one["library_id"]), ("Screenshot_20250410-090000.png", self.screens.id))

    def test_device_resolution_and_app_filters_naming_apps_and_picking_monitors(self):
        monitors_png(self.shots_dir + "Ingest/Screenshot from 2026-05-01 01-54-14.png",
                     [(1920, 1080, 0), (1920, 1080, 0)])
        self.ingest_screens()
        count = lambda **q: len(self.get(**q)["items"])  # noqa: E731
        self.assertEqual([count(device=d) for d in ("phone", "computer", "monitors", "tablet")], [2, 2, 1, 0])
        self.assertEqual((count(resolution="1080x2400"), count(resolution="3840x1080")), (2, 1))
        self.assertEqual((count(app="Chrome"), count(no_app=True)), (1, 3))
        s = self.get("/summary")
        self.assertEqual({d["name"]: d["count"] for d in s["devices"]}, {"phone": 2, "computer": 2, "monitors": 1})
        self.assertEqual(s["resolutions"][0], {"name": "1080x2400", "count": 2, "last": None})
        self.assertEqual((s["no_app"], s["libraries"][0]["editable"]), (3, True))

        untagged = [i["id"] for i in self.get(no_app=True)["items"]]
        self.assertEqual(self.post("/app", {"ids": untagged[:2], "app": "  Fire   fox "}), {"changed": 2, "app": "Fire fox"})
        self.assertEqual((count(app="Fire fox"), count(q="fire")), (2, 2))
        self.assertEqual([a["name"] for a in self.get("/summary")["apps"]], ["Fire fox", "Chrome"])
        self.assertEqual(self.post("/app", {"ids": untagged[:1], "app": ""})["changed"], 1)  # taken off
        self.assertEqual(self.post("/app", {"ids": untagged[:1], "app": "fire FOX"})["app"], "Fire fox")  # the one there is

        wide = self.get(device="monitors")["items"][0]
        self.assertEqual((len(wide["monitors"]), wide["monitor"]), (2, 1))
        self.assertEqual(self.post(f"/{wide['id']}/monitor", {"monitor": 2}), {"monitor": 2})  # all of it
        self.assertEqual(self.get(device="monitors")["items"][0]["monitor"], 2)
        r = self.client.post(f"/api/v3/photos/screenshots/{wide['id']}/monitor", {"monitor": 3},
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

        # Someone who only views the library can't name apps or pick monitors.
        viewer = User.objects.create_user("viewer", password="pw")
        LibraryMember.all_kinds.create(library=self.screens, user=viewer, role="viewer")
        self.client.force_login(viewer)
        self.assertEqual(self.post("/app", {"ids": untagged, "app": "X"}), {"changed": 0, "app": "X"})
        r = self.client.post(f"/api/v3/photos/screenshots/{wide['id']}/monitor", {"monitor": 0},
                             content_type="application/json")
        self.assertEqual(r.status_code, 404)
        self.assertFalse(self.get("/summary")["libraries"][0]["editable"])

    def test_the_one_ingest_brings_in_screenshots_too(self):
        from apps.photos.tasks import ingest_all_photos
        png(self.shots_dir + "Ingest/Pixel/Screenshot_20250411-101010.png", colour=(9, 9, 9))
        jpeg(self.ingest + "IMG_20250411_101010.jpg")
        with mock.patch("apps.photos.tasks.notify") as told, mock.patch("apps.photos.tasks.refresh_photo_matviews"):
            ingest_all_photos(self.user.id)  # what the sidebar's "Ingest new photos" runs
        self.assertEqual(len(self.get()["items"]), 4)
        self.assertEqual(told.call_args.args[1], "Ingest finished: 1 new photo and 1 new screenshot")
        # A user whose only library holds screenshots may start it.
        LibraryMember.objects.filter(user=self.user).delete()
        with mock.patch("apps.photos.tasks.ingest_all_photos.delay") as delay:
            self.assertEqual(self.client.post("/api/v3/photos/ingest").status_code, 202)
        delay.assert_called_once()

    def test_hide_and_delete(self):
        ids = [i["id"] for i in self.get()["items"]]
        self.assertEqual(self.post("/hide", {"ids": ids[:1]}), {"changed": 1})
        self.assertEqual(len(self.get()["items"]), 2)
        path = Screenshot.objects.get(id=ids[1]).get_filepath()
        self.assertEqual(self.post("/delete", {"ids": ids[1:2]}), {"deleted": 1})
        self.assertEqual(len(self.get()["items"]), 1)
        self.assertTrue(os.path.exists(path))  # in Trash (test_trash.py), with the deleted photos
        trash = self.client.get("/api/v3/photos/trash").json()["items"]
        self.assertEqual([(i["id"], i["kind"]) for i in trash], [(ids[1], "screenshot")])

    def test_api_keys_reach_them_with_the_photos_scope(self):
        from nilaya.apikeys.models import ApiKey
        _, reader = ApiKey.issue(self.user, "r", ["photos:read"])
        _, writer = ApiKey.issue(self.user, "w", ["photos:write"])
        _, other = ApiKey.issue(self.user, "t", ["tasks:write"])
        self.client.logout()
        call = lambda method, token, url="", **kw: getattr(self.client, method)(  # noqa: E731
            f"/api/v3/photos/screenshots{url}", HTTP_AUTHORIZATION=f"Bearer {token}", **kw).status_code
        self.assertEqual((call("get", reader), call("get", other)), (200, 403))
        hide = {"data": {"ids": [str(Screenshot.objects.first().id)]}, "content_type": "application/json"}
        self.assertEqual((call("post", reader, "/hide", **hide), call("post", writer, "/hide", **hide)), (403, 200))
        # Deleting files needs a signed-in browser, as for photos: not even a write key may.
        self.assertEqual(call("post", writer, "/delete", **hide), 403)
        self.assertEqual(Screenshot.objects.count(), 3)

    def test_review_move_and_keep(self):
        png(self.ingest + "a.png", size=(1080, 2400))
        png(self.ingest + "b.png", size=(1080, 2400), colour=(9, 9, 9))
        self.run_ingest()
        listed = self.client.get("/api/v3/photos/screenshots/review").json()
        self.assertEqual(len(listed), 2)
        a, b = listed
        self.assertEqual(self.post("/review/keep", {"ids": [a["id"]]}), {"kept": 1})
        # "Screenshot" moves it to the library its photo library names (not the user's first).
        os.makedirs(self.dir + "/other/Ingest")
        other = Library.objects.create(name="Other", owner=self.user, path=self.dir + "/other/", kind="screenshots")
        LibraryMember.all_kinds.create(library=other, user=self.user, role="editor")
        Library.objects.filter(id=self.library.id).update(screenshots_to=other)
        self.assertEqual(self.post("/review/move", {"ids": [b["id"]]})["moved"], [b["id"]])
        self.assertEqual(Screenshot.objects.get(id=b["id"]).library_id, other.id)
        self.assertEqual(self.client.get("/api/v3/photos/screenshots/review").json(), [])
        self.assertEqual(self.get("/summary")["count"], 4)
        # And back to the photo library that sends its screenshots there.
        back = self.post("/move-to-photos", {"ids": [b["id"]]})
        self.assertEqual(back["moved"], [b["id"]])
        self.assertEqual(Photo.objects.get(id=b["id"]).library_id, self.library.id)
        # A library that names none has no review list, and its photos can't be sent anywhere.
        Library.objects.filter(id=self.library.id).update(screenshots_to=None)
        ScreenshotCandidate.objects.update(verdict=None)
        self.assertEqual(self.client.get("/api/v3/photos/screenshots/review").json(), [])
        self.assertEqual(self.post("/review/move", {"ids": [a["id"]]})["moved"], [])


class LibraryTests(ScreenshotCase):
    """Photos › Libraries: the folder picker, making a library, and where a photo library's screenshots go."""

    def setUp(self):
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        os.makedirs(self.dir + "/family/kids")
        self.elsewhere = tempfile.mkdtemp()  # outside the base
        self.addCleanup(shutil.rmtree, self.elsewhere)
        os.symlink(self.elsewhere, self.dir + "/family/away")

    def folders(self, path=""):
        return self.client.get("/api/v3/photos/libraries/folders", {"path": path})

    def create(self, path, name="Kids", kind="photos", **more):
        return self.client.post("/api/v3/photos/libraries", {"name": name, "kind": kind, "path": path, **more},
                                content_type="application/json")

    def test_the_picker_lists_folders_under_the_base_only(self):
        top = self.folders().json()
        self.assertEqual(top["base"], self.dir + "/")
        self.assertEqual({f["name"]: f["library"] for f in top["folders"]},
                         {"family": None, "lib": "Phone", "screens": "Screens", "thumbs": None})
        self.assertIsNotNone(top["why_not"])  # the base itself can't be a library
        self.assertEqual([f["name"] for f in self.folders("family").json()["folders"]], ["kids"])  # no link
        self.assertIsNone(self.folders("family/kids").json()["why_not"])
        self.assertIn("uses this folder", self.folders("lib").json()["why_not"])
        self.assertIn("Inside Phone", self.folders("lib/Ingest").json()["why_not"])
        for bad in ("..", "family/../..", "family/away", "family/away/x", self.elsewhere, ".hidden", "nope"):
            self.assertEqual(self.folders(bad).status_code, 400, bad)

    def test_the_picker_says_why_a_folder_is_taken_and_what_it_holds(self):
        os.makedirs(self.dir + "/family/kids/2019/.cache")
        os.makedirs(self.dir + "/family/kids/Ingest")
        for name in ("2019/a.jpg", "2019/b.jpg", "c.jpg", ".hidden.jpg", "2019/.cache/d.jpg", "Ingest/new.jpg"):
            open(f"{self.dir}/family/kids/{name}", "w").close()
        os.symlink(self.elsewhere, self.dir + "/family/kids/link.jpg")
        kids = self.folders("family/kids").json()
        self.assertEqual((kids["files"], kids["files_more"]), (3, False))  # not hidden, in Ingest, or links
        with mock.patch("apps.photos.api_libraries.COUNTED", 2):
            self.assertEqual(self.folders("family/kids").json()["files"], 2)
            self.assertTrue(self.folders("family/kids").json()["files_more"])
        top = {f["name"]: f["why_not"] for f in self.folders().json()["folders"]}
        self.assertEqual((top["family"], top["thumbs"]), (None, None))
        self.assertIn("Phone uses", top["lib"])
        self.assertEqual(self.create("family/kids/2019").status_code, 201)
        self.assertIn("Holds Kids", {f["name"]: f["why_not"] for f in self.folders("family").json()["folders"]}["kids"])

    def test_making_a_library(self):
        r = self.create("family/kids/")
        self.assertEqual(r.status_code, 201)
        album = Library.objects.get(id=r.json()["id"])
        self.assertEqual((album.path, album.kind, r.json()["role"]), (self.dir + "/family/kids/", "photos", "owner"))
        self.assertTrue(os.path.isdir(self.dir + "/family/kids/Ingest"))
        self.assertTrue(LibraryMember.objects.filter(library=album, user=self.user, role="owner").exists())
        # A new last folder is made; one deeper isn't. None of the others may be used.
        self.assertEqual(self.create("family/Screens", kind="screenshots").status_code, 201)
        self.assertTrue(os.path.isdir(self.dir + "/family/Screens/Ingest"))
        for bad in ("family/kids", "family/kids/sub", "family", "", "family/a/b", "family/away", "family/away/new",
                    "../x", "lib/2024"):
            self.assertEqual(self.create(bad).status_code, 400, bad)
        self.assertFalse(os.path.exists(self.dir + "/family/a"))
        self.assertIn("Holds Kids", self.folders("family").json()["why_not"])
        self.assertEqual(os.listdir(self.elsewhere), [])

    def test_where_a_new_photo_librarys_screenshots_go(self):
        r = self.create("family/kids", screenshots_to=self.screens.id)
        self.assertEqual((r.status_code, r.json()["screenshots_to"]), (201, self.screens.id))
        self.assertEqual(self.create("family/a", kind="screenshots", screenshots_to=self.screens.id).status_code, 400)
        self.assertEqual(self.create("family/b", screenshots_to=self.library.id).status_code, 400)  # a photo library
        LibraryMember.all_kinds.filter(library=self.screens).update(role="viewer")
        self.assertEqual(self.create("family/c", screenshots_to=self.screens.id).status_code, 400)  # only viewed
        self.assertEqual(sorted(os.listdir(self.dir + "/family")), ["away", "kids"])  # nothing made for those refused

    def test_two_admins_adding_the_same_folder_at_once(self):
        self.assertEqual(self.create("family/kids").status_code, 201)
        with mock.patch("apps.photos.api_libraries._used", return_value={}):  # the second checked before the first saved
            r = self.create("family/kids", name="Kids again")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Library.objects.filter(path=self.dir + "/family/kids/").count(), 1)
        self.assertFalse(Library.objects.filter(name="Kids again").exists())

    def test_only_staff_and_only_in_a_browser(self):
        from nilaya.apikeys.models import ApiKey
        _, token = ApiKey.issue(self.user, "k", ["photos:write"])
        self.client.logout()
        r = self.client.post("/api/v3/photos/libraries", {"name": "X", "path": "family/x"},
                             content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(r.status_code, 401)  # it makes folders on the server: a signed-in browser only
        self.client.force_login(self.user)
        self.user.is_staff = False
        self.user.save()
        self.assertEqual(self.folders().status_code, 403)
        self.assertEqual(self.create("family/x").status_code, 403)
        self.assertIsNone(self.client.get("/api/v3/photos/libraries/manage").json()["base"])
        self.assertFalse(os.path.exists(self.dir + "/family/x"))

    def test_screenshots_go_to(self):
        url = f"/api/v3/photos/libraries/{self.library.id}/screenshots-to"
        put = lambda target, u=url: self.client.put(u, {"library_id": target}, content_type="application/json")  # noqa: E731
        self.assertEqual(put(None).json()["screenshots_to"], None)
        self.assertEqual(put(self.screens.id).json()["screenshots_to"], self.screens.id)
        listed = {lib["id"]: lib for lib in self.client.get("/api/v3/photos/libraries/manage").json()["libraries"]}
        self.assertEqual((listed[self.library.id]["screenshots_to"], listed[self.screens.id]["kind"]),
                         (self.screens.id, "screenshots"))
        self.assertEqual(put(self.library.id).status_code, 400)  # not a screenshot library
        LibraryMember.all_kinds.filter(library=self.screens).update(role="viewer")
        self.assertEqual(put(self.screens.id).status_code, 400)  # one they only view
        self.assertEqual(put(None, f"/api/v3/photos/libraries/{self.screens.id}/screenshots-to").status_code, 404)
        LibraryMember.objects.filter(library=self.library).update(role="editor")
        self.assertEqual(put(None).status_code, 404)  # an editor can't change it

    @override_settings(PHOTOS_INGEST_KEEP_DAYS={"photo": 90, "video": 30, "raw": 30})
    def test_keep_in_ingest(self):
        url = f"/api/v3/photos/libraries/{self.library.id}/keep-in-ingest"
        put = lambda body, u=url: self.client.put(u, body, content_type="application/json")  # noqa: E731
        listing = self.client.get("/api/v3/photos/libraries/manage").json()
        self.assertEqual(listing["keep_defaults"], {"photos": 90, "videos": 30, "raw": 30})
        mine = next(lib for lib in listing["libraries"] if lib["id"] == self.library.id)
        self.assertEqual(mine["keep_in_ingest"], {"photos": None, "videos": None, "raw": None})  # the server's
        r = put({"photos": 7, "videos": None, "raw": 0})
        self.assertEqual(r.json()["keep_in_ingest"], {"photos": 7, "videos": None, "raw": 0})
        self.library.refresh_from_db()
        self.assertEqual((self.library.keep_photos_days, self.library.keep_videos_days, self.library.keep_raw_days),
                         (7, None, 0))
        self.assertEqual(put({"photos": -1}).status_code, 422)
        self.assertEqual(put({}, f"/api/v3/photos/libraries/{self.screens.id}/keep-in-ingest").status_code, 200)
        LibraryMember.objects.filter(library=self.library).update(role="editor")
        self.assertEqual(put({"photos": 1}).status_code, 404)  # owners only
