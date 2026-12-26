import base64
import datetime
import io
import os
import shutil
import struct
import tempfile
import zlib
from unittest import mock

from django.test import TestCase, override_settings
from PIL import Image

from nilaya.users.models import User

from apps.photos import imaging, indeximg, ingest, photofile
from apps.photos.indeximg import delete_photos
from apps.photos.models import Library, Photo
from apps.photos.photofile import read_exiftool


def jpeg(path, colour=(200, 40, 40), taken="2024:05:06 07:08:09", make=None, model=None, size=(64, 48)):
    """A small JPEG with an EXIF date (so dating it needs no exiftool) and optional camera."""
    exif = Image.Exif()
    exif.get_ifd(0x8769)[36867] = taken
    if make:
        exif[0x010F] = make
    if model:
        exif[0x0110] = model
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", size, colour).save(path, "JPEG", exif=exif.tobytes())
    return path


KEEP = {"photo": 365, "video": 365, "raw": 365}


class IngestCase(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        thumbs = os.path.join(self.dir, "thumbs") + "/"
        os.makedirs(thumbs)
        settings = override_settings(PHOTOS_ROOT=self.dir + "/", THUMBNAIL_DIR=thumbs, PHOTOS_INGEST_HARDLINK=False,
                                     PHOTOS_INGEST_KEEP_DAYS=KEEP)
        settings.enable()
        self.addCleanup(settings.disable)
        self.user = User.objects.create_user("ivy", password="pw")
        self.lib = os.path.join(self.dir, "lib") + "/"
        self.ingest = self.lib + "Ingest/"
        os.makedirs(self.ingest)
        self.library = Library.objects.create(name="Phone", owner=self.user, path=self.lib)

    def run_ingest(self, **settings):
        with override_settings(**settings):
            return indeximg.photo_ingest_for_library(self.library, self.user, refresh_matviews=False)

    def paths(self):
        return sorted(Photo.objects.values_list("filepath", flat=True))


class DedupeByContentTests(IngestCase):
    def test_a_second_camera_with_the_same_name_is_imported_under_a_numbered_one(self):
        jpeg(self.ingest + "cam1/IMG_1234.JPG", (200, 0, 0))
        jpeg(self.ingest + "cam2/IMG_1234.JPG", (0, 0, 200))
        self.assertEqual(len(self.run_ingest()), 2)
        self.assertEqual(self.paths(), ["2024/5/IMG_1234.JPG", "2024/5/IMG_1234_2.JPG"])
        # Again: both are recognised by content, nothing new, and both stay in Ingest (recent).
        self.assertEqual(self.run_ingest(), [])
        self.assertEqual(Photo.objects.count(), 2)
        self.assertTrue(os.path.isfile(self.ingest + "cam2/IMG_1234.JPG"))

    def test_only_files_proven_identical_leave_ingest(self):
        jpeg(self.ingest + "IMG_1.JPG", (10, 10, 10))
        self.run_ingest()
        # Same name and size, other bytes (what an MD5 collision would look like to a hash check): never a copy.
        same = self.lib + "2024/5/IMG_1.JPG"
        with open(same, "rb") as f:
            data = bytearray(f.read())
        data[-3] ^= 0xFF
        other = self.ingest + "other/IMG_1.JPG"
        os.makedirs(os.path.dirname(other))
        with open(other, "wb") as f:
            f.write(data)
        self.assertEqual(len(self.run_ingest(PHOTOS_INGEST_KEEP_DAYS=dict(KEEP, photo=0))), 1)
        self.assertTrue(os.path.isfile(other))  # imported as IMG_1_2.JPG, kept
        self.assertFalse(os.path.exists(self.ingest + "IMG_1.JPG"))  # proven copy, past retention: gone
        self.assertEqual(self.paths(), ["2024/5/IMG_1.JPG", "2024/5/IMG_1_2.JPG"])

    def test_retention_counts_from_arrival_not_a_wrong_camera_clock(self):
        jpeg(self.ingest + "OLD.JPG", taken="2001:01:01 00:00:00")
        self.run_ingest()
        self.run_ingest()  # taken 25 years "ago", but it only just arrived: stays
        self.assertTrue(os.path.isfile(self.ingest + "OLD.JPG"))

    def test_a_library_file_that_cant_be_read_is_not_taken_for_a_copy_or_replaced(self):
        jpeg(self.ingest + "IMG_9.JPG")
        Photo.objects.create(owner=self.user, library=self.library, filepath="2024/5/IMG_9.JPG")
        self.assertEqual(self.run_ingest(PHOTOS_INGEST_KEEP_DAYS=dict(KEEP, photo=0)), [])
        self.assertTrue(os.path.isfile(self.ingest + "IMG_9.JPG"))
        self.assertEqual(Photo.objects.count(), 1)

    def test_raw_files_pair_with_the_numbered_photo_and_ones_with_nothing_to_show_stay(self):
        jpeg(self.ingest + "a/IMG_7777.JPG", (200, 0, 0), taken="2024:05:06 07:00:00")
        jpeg(self.ingest + "b/IMG_7777.JPG", (0, 200, 0), taken="2024:05:20 07:00:00")
        self.run_ingest()
        for folder, body in (("a", b"raw one"), ("b", b"raw two")):
            with open(self.ingest + f"{folder}/IMG_7777.CR2", "wb") as f:
                f.write(body)
        with open(self.ingest + "LONELY.CR2", "wb") as f:
            f.write(b"no jpeg")
        when = {"a": datetime.datetime(2024, 5, 6, 7), "b": datetime.datetime(2024, 5, 20, 7)}
        with mock.patch.object(ingest, "_extract_date_taken",
                               side_effect=lambda p: when.get(os.path.basename(os.path.dirname(p)), when["a"])):
            self.run_ingest(PHOTOS_INGEST_KEEP_DAYS=dict(KEEP, raw=0))
        raws = dict(Photo.objects.values_list("filepath", "raw_filepath"))
        self.assertEqual(raws, {"2024/5/IMG_7777.JPG": "2024/5/IMG_7777.CR2", "2024/5/IMG_7777_2.JPG": "2024/5/IMG_7777_2.CR2"})
        with open(self.lib + "2024/5/IMG_7777_2.CR2", "rb") as f:
            self.assertEqual(f.read(), b"raw two")
        self.assertTrue(os.path.isfile(self.ingest + "LONELY.CR2"))  # may be the only copy: never deleted

    def test_long_names_are_shortened_to_fit_the_column(self):
        name = "X" * 140 + ".JPG"
        jpeg(self.ingest + name)
        # A file name is at most 255 bytes, so only a narrower column than filepath's 512 can be overrun.
        with mock.patch.object(Photo._meta.get_field("filepath"), "max_length", 128):
            self.run_ingest()
        path = Photo.objects.get().filepath
        self.assertEqual(len(path), 128)
        self.assertTrue(path.endswith("X.JPG") and os.path.isfile(self.lib + path))


class DeleteTests(IngestCase):
    def test_delete_removes_only_identical_ingest_copies_with_one_walk(self):
        jpeg(self.ingest + "c1/IMG_5.JPG", (200, 0, 0))
        jpeg(self.ingest + "c2/IMG_5.JPG", (0, 200, 0))
        jpeg(self.ingest + "IMG_6.JPG", (0, 0, 200))
        self.run_ingest()
        jpeg(self.ingest + "c3/IMG_5.JPG", (90, 90, 90))  # same name, never imported: must survive
        first = Photo.objects.get(filepath="2024/5/IMG_5.JPG")
        numbered = Photo.objects.get(filepath="2024/5/IMG_5_2.JPG")
        with mock.patch.object(indeximg, "ingest_files", wraps=indeximg.ingest_files) as walk:
            delete_photos(list(Photo.objects.filter(id__in=[first.id, numbered.id]).select_related("library")))
        self.assertEqual(walk.call_count, 1)
        self.assertFalse(os.path.exists(self.ingest + "c1/IMG_5.JPG"))
        self.assertFalse(os.path.exists(self.ingest + "c2/IMG_5.JPG"))  # found by content, not name
        self.assertTrue(os.path.isfile(self.ingest + "c3/IMG_5.JPG"))
        self.assertTrue(os.path.isfile(self.ingest + "IMG_6.JPG"))
        self.assertEqual(self.paths(), ["2024/5/IMG_6.JPG"])


class FormatTests(IngestCase):
    def preview(self, size=(800, 600), turned=1):
        """What raw_preview gives for any RAW file: a JPEG of `size`, and the RAW's orientation."""
        path = jpeg(os.path.join(self.dir, "preview.jpg"), size=size)
        with open(path, "rb") as f:
            return mock.patch.object(imaging, "raw_preview", return_value=(f.read(), turned))

    def raw(self, name):
        with open(self.ingest + name, "wb") as f:
            f.write(name.encode())

    def test_webp_avif_and_tiff_come_in_with_date_size_and_thumbnail(self):
        exif = Image.Exif()
        exif.get_ifd(0x8769)[36867] = "2024:05:06 07:08:09"
        for name, mode in (("A.webp", "RGB"), ("B.avif", "RGB"), ("C.tiff", "RGB"), ("D.tif", "I;16")):
            im = Image.new(mode, (64, 48), 40000 if mode == "I;16" else (200, 40, 40))
            im.save(self.ingest + name, exif=exif.tobytes())
        self.run_ingest()
        self.assertEqual(self.paths(), ["2024/5/A.webp", "2024/5/B.avif", "2024/5/C.tiff", "2024/5/D.tif"])
        for p in Photo.objects.all():
            self.assertEqual((p.width, p.height), (64, 48), p.filepath)
            self.assertTrue(os.path.isfile(p.get_thumb_filepath()), p.filepath)
        # Browsers show WebP and AVIF themselves; TIFF as a JPEG. 16 bits are scaled, not cut off to white.
        self.assertEqual([imaging.needs_jpeg(p) for p in self.paths()], [False, False, True, True])
        with Image.open(io.BytesIO(imaging.display_jpeg(self.lib + "2024/5/D.tif"))) as im:
            self.assertAlmostEqual(im.getpixel((5, 5))[0], 40000 // 256, delta=2)

    def test_a_lone_raw_is_a_photo_by_its_preview_upright(self):
        self.raw("DSC_1.NEF")
        with self.preview(turned=6), mock.patch.object(ingest, "_extract_date_taken", return_value=datetime.datetime(2024, 5, 6, 7)):
            self.run_ingest()
        p = Photo.objects.get()
        self.assertEqual((p.filepath, p.raw_filepath, p.video), ("2024/5/DSC_1.NEF", None, False))
        self.assertGreater(p.thumbnail_height, p.thumbnail_width)

    def test_two_raws_with_a_reused_name_are_two_photos(self):
        when = {"a": datetime.datetime(2023, 5, 6), "b": datetime.datetime(2024, 5, 6)}
        for folder in when:
            os.makedirs(self.ingest + folder)
            self.raw(f"{folder}/DSC_1.NEF")
        with self.preview() as preview, mock.patch.object(
                ingest, "_extract_date_taken", side_effect=lambda p: when[os.path.basename(os.path.dirname(p))]):
            self.run_ingest()
            looked = preview.call_count
            self.assertEqual(self.run_ingest(), [])
            self.assertEqual(preview.call_count, looked)  # held already: not looked into again
        self.assertEqual(dict(Photo.objects.values_list("filepath", "raw_filepath")),
                         {"2023/5/DSC_1.NEF": None, "2024/5/DSC_1.NEF": None})

    def test_its_photo_coming_later_takes_over_the_same_row(self):
        self.raw("DSC_1.NEF")
        when = mock.patch.object(ingest, "_extract_date_taken", return_value=datetime.datetime(2024, 5, 6, 7, 8, 9))
        with self.preview(), when:
            self.run_ingest()
        first = Photo.objects.get()
        jpeg(self.ingest + "DSC_1.JPG")
        jpeg(self.ingest + "DSC_10.JPG")  # another photo: DSC_1 is only the start of its name
        with when:
            self.run_ingest()
        p = Photo.objects.get(id=first.id)
        self.assertEqual((p.filepath, p.raw_filepath), ("2024/5/DSC_1.JPG", "2024/5/DSC_1.NEF"))
        self.assertEqual(Photo.objects.count(), 2)


class VideoTimeTests(IngestCase):
    """A video dated in UTC gets the clock time of the place it knows, as photos have; else the server's."""

    def date(self, **gps):
        meta = {"QuickTime:CreateDate": "2026:07:02 08:40:06", **{f"Composite:GPS{k.capitalize()}": v for k, v in gps.items()}}
        with mock.patch.object(photofile, "read_exiftool", return_value=meta):
            return photofile._extract_date_taken("/x/VID.mp4")

    def test_the_places_clock(self):
        for place, gps, hour in (("Munich", (48.137, 11.575), 10), ("Tokyo", (35.68, 139.76), 17),
                                 ("Honolulu, the day before", (21.28, -157.83), 22), ("Kathmandu", (27.7, 85.3), 14)):
            self.assertEqual(self.date(latitude=gps[0], longitude=gps[1]).hour, hour, place)
        self.assertEqual(self.date().hour, 4)  # nowhere known: Toronto's clock
        self.assertEqual(self.date(latitude=0, longitude=0).hour, 4)  # broken GPS

    def test_fix_video_times_changes_the_first_guess_only(self):
        from django.core.management import call_command
        from django.utils import timezone
        meta = {"QuickTime:CreateDate": "2026:07:02 08:40:06"}
        guess, by_hand = datetime.datetime(2026, 7, 2, 4, 40, 6), datetime.datetime(2026, 7, 1, 12)
        for name, when in (("a.mp4", guess), ("b.mp4", by_hand)):
            Photo.objects.create(owner=self.user, library=self.library, filepath=name, video=True, latitude=48.137,
                                 longitude=11.575, date_taken=timezone.make_aware(when))
        from apps.photos.management.commands import fix_video_times
        for _ in range(2):  # the second run finds nothing to do
            with mock.patch.object(fix_video_times, "read_exiftool", return_value=meta):
                call_command("fix_video_times", stdout=io.StringIO())
        dates = dict(Photo.objects.values_list("filepath", "date_taken"))
        self.assertEqual({k: photofile.make_naive(v) for k, v in dates.items()},
                         {"a.mp4": datetime.datetime(2026, 7, 2, 10, 40, 6), "b.mp4": by_hand})


class HostileFileTests(IngestCase):
    def test_line_breaks_in_names_are_skipped_and_never_given_to_exiftool(self):
        jpeg(self.ingest + "a\n-if\nsystem('touch pwned')\nz.jpg")
        with mock.patch("exiftool.ExifToolHelper") as et:
            self.assertEqual(self.run_ingest(), [])
            self.assertIsNone(read_exiftool(self.ingest + "a\n-ver\nz.mp4"))
            self.assertIsNone(read_exiftool("relative.mp4"))
        et.assert_not_called()

    def test_symlinks_are_not_followed_or_imported(self):
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside)
        jpeg(outside + "/secret.jpg")
        jpeg(outside + "/folder/inner.jpg")
        os.symlink(outside + "/secret.jpg", self.ingest + "link.jpg")
        os.symlink(outside + "/folder", self.ingest + "linked_folder")
        jpeg(self.ingest + "real.jpg")
        self.run_ingest(PHOTOS_INGEST_KEEP_DAYS=dict(KEEP, photo=0))
        self.assertEqual(self.paths(), ["2024/5/real.jpg"])
        self.assertTrue(os.path.isfile(outside + "/secret.jpg") and os.path.isfile(outside + "/folder/inner.jpg"))

    def test_a_symlink_swapped_in_is_not_copied_through(self):
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside)
        jpeg(outside + "/secret.jpg")
        os.symlink(outside + "/secret.jpg", self.ingest + "late.jpg")
        for hardlink in (False, True):
            with override_settings(PHOTOS_INGEST_HARDLINK=hardlink), self.assertRaises(OSError):
                ingest.place(self.ingest + "late.jpg", self.lib + "copy.jpg")
            self.assertFalse(os.path.lexists(self.lib + "copy.jpg"))

    def test_postscript_named_jpg_never_reaches_ghostscript(self):
        from PIL import EpsImagePlugin, UnidentifiedImageError
        eps = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\nshowpage\n"
        with open(self.ingest + "evil.jpg", "wb") as f:
            f.write(eps)
        jpeg(self.ingest + "fine.jpg")
        self.assertIs(EpsImagePlugin.gs_binary, False)  # imaging.register, at start-up
        with mock.patch.object(EpsImagePlugin, "subprocess") as gs:
            with self.assertRaises(UnidentifiedImageError):
                imaging.open_image(self.ingest + "evil.jpg")
            with self.assertRaises(OSError):  # even code that opens it unrestricted: no Ghostscript
                with Image.open(self.ingest + "evil.jpg") as img:
                    img.load()
            self.run_ingest()
            self.client.force_login(self.user)
            r = self.client.post("/api/v3/me/picture", {"data_url": "data:image/jpeg;base64," + base64.b64encode(eps).decode()},
                                 content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(gs.mock_calls)
        self.assertEqual(self.paths(), ["2024/5/fine.jpg"])  # the EPS stays in Ingest (photos/broken.py)

    def test_big_phone_shots_open(self):
        # A PNG header claiming 16320 x 12240 (a 200 MP phone): over Pillow's default limit, within Nilaya's.
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16320, 12240, 8, 2, 0, 0, 0)) + chunk(b"IEND", b"")
        path = self.dir + "/big.png"
        with open(path, "wb") as f:
            f.write(png)
        with imaging.open_image(path) as img:
            self.assertEqual(img.size, (16320, 12240))


class RobustnessTests(IngestCase):
    def test_one_bad_file_doesnt_stop_the_rest_and_long_text_is_cut(self):
        jpeg(self.ingest + "A.JPG", make="Some Camera Maker With A Very Long Name Inc.", model="M" * 40)
        jpeg(self.ingest + "B.JPG", (0, 90, 0))
        real = Photo.gen_thumbnail

        def thumbnail(photo, *a, **kw):
            if photo.filepath.endswith("A.JPG"):
                raise RuntimeError("decoder crashed")
            return real(photo, *a, **kw)

        with mock.patch.object(Photo, "gen_thumbnail", thumbnail):
            new = self.run_ingest()
        self.assertEqual(len(new), 2)
        a = Photo.objects.get(filepath="2024/5/A.JPG")
        self.assertEqual((len(a.camera_make), a.camera_model), (32, "M" * 32))
        self.assertIsNotNone(a.photo_hash)  # later steps still ran
        self.assertIsNotNone(Photo.objects.get(filepath="2024/5/B.JPG").thumbnail_width)

    def test_a_failure_before_the_photo_is_saved_leaves_no_file_behind(self):
        jpeg(self.ingest + "C.JPG")
        with mock.patch.object(Photo, "save", side_effect=RuntimeError("db down")):
            self.assertEqual(self.run_ingest(), [])
        self.assertFalse(os.path.exists(self.lib + "2024/5/C.JPG"))
        self.assertEqual(len(self.run_ingest()), 1)  # and the next ingest imports it

    def test_a_second_ingest_of_the_album_is_skipped_while_one_runs(self):
        from nilaya.utils import cache_lock
        jpeg(self.ingest + "D.JPG")
        with cache_lock(f"photos:ingest:{self.library.pk}", 60) as held:
            self.assertTrue(held)
            self.assertIsNone(self.run_ingest())
        self.assertEqual(Photo.objects.count(), 0)
        self.assertEqual(len(self.run_ingest()), 1)

    def test_overlapping_ingests_never_delete_each_others_photo(self):
        # The lock lets every run through while the cache is down, so another run can put its photo at the name this
        # one was given, between the look (library_slot) and the copy or link.
        for hardlink in (False, True):
            with self.subTest(hardlink=hardlink):
                name = f"E{int(hardlink)}.JPG"
                jpeg(self.ingest + name)
                theirs = self.lib + f"2024/5/{name}"
                real = ingest.library_slot

                def slot(*args):
                    found = real(*args)
                    if args[0] == self.ingest + name:
                        jpeg(theirs, (1, 2, 3))
                    return found

                with mock.patch.object(ingest, "library_slot", slot):
                    self.assertEqual(self.run_ingest(PHOTOS_INGEST_HARDLINK=hardlink), [])
                with Image.open(theirs) as im:
                    self.assertLess(im.getpixel((5, 5))[0], 50)  # theirs, whole
                self.assertTrue(os.path.isfile(self.ingest + name))  # ours waits in Ingest
                self.assertEqual([p.filepath for p in self.run_ingest()], [f"2024/5/E{int(hardlink)}_2.JPG"])

    def test_a_lock_is_released_only_by_its_holder(self):
        from django.core.cache import cache

        from nilaya.utils import CacheLock
        first = CacheLock("test:lock", 60)
        self.assertTrue(first.acquire())
        cache.delete("test:lock")  # as if it expired...
        second = CacheLock("test:lock", 60)
        self.assertTrue(second.acquire())  # ...and another run took it
        self.assertFalse(first.extend())
        first.release()
        self.assertFalse(CacheLock("test:lock", 60).acquire())  # still the second run's
        second.release()
        self.assertTrue(CacheLock("test:lock", 60).acquire())


class NameDateTests(TestCase):
    def test_a_date_in_the_name_beats_the_files_own(self):
        """Chat apps take the EXIF out and a copy loses the mtime: the name is all there is."""
        day = lambda *time: datetime.datetime(2024, 6, 22, *time)
        for name, taken in {
            "IMG_20240622_090807.jpg": day(9, 8, 7),
            "PXL_20240622_130807123.jpg": day(9, 8, 7),  # Pixels name in UTC (Canada/Eastern, -4 in June)
            "Screenshot_2024-06-22-09-08-07.png": day(9, 8, 7),
            "signal-2024-06-22-09-08-07-123.jpg": day(9, 8, 7),
            "photo_2024-06-22_09-08-07.jpg": day(9, 8, 7),
            "WhatsApp Image 2024-06-22 at 9.08.07 PM.jpeg": day(21, 8, 7),
            "IMG-20240622-WA0012.jpg": day(12, 0, 12),  # only a day: from noon, in the order they came
            "VID-20240622-WA0013.mp4": day(12, 0, 13),
            "IMG-20249922-WA0012.jpg": None, "12345678901234.jpg": None, "20990101-000000.jpg": None, "IMG_1234.jpg": None,
        }.items():
            with self.subTest(name):
                self.assertEqual(photofile._name_date(f"/2011-01-01 10-11-12/{name}"), taken)


class VideoDateTests(TestCase):
    def date(self, metadata, name="IMG_1234.MOV"):
        with mock.patch.object(photofile, "read_exiftool", return_value=metadata):
            return photofile._extract_date_taken(f"/nowhere/{name}")

    def test_video_dates_come_from_their_metadata(self):
        # Apple's local time with offset: its wall time, like photos' EXIF.
        self.assertEqual(self.date({"QuickTime:CreationDate": "2024:05:06 07:08:09-07:00",
                                    "QuickTime:CreateDate": "2024:05:06 14:08:09"}), datetime.datetime(2024, 5, 6, 7, 8, 9))
        # QuickTime's UTC: the server's local time (Canada/Eastern, -4 in May).
        self.assertEqual(self.date({"QuickTime:CreateDate": "2024:05:06 14:08:09"}), datetime.datetime(2024, 5, 6, 10, 8, 9))
        # Blank dates are skipped; then the file name.
        self.assertEqual(self.date({"QuickTime:CreateDate": "0000:00:00 00:00:00"}, "VID_20230102_030405.mp4"),
                         datetime.datetime(2023, 1, 2, 3, 4, 5))

    def test_real_files_through_exiftool(self):
        import subprocess
        if not (shutil.which("ffmpeg") and shutil.which("exiftool")):
            self.skipTest("needs ffmpeg and exiftool")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=32x32:d=1",
                        "-metadata", "creation_time=2024-05-06T14:08:09Z", "-c:v", "mpeg4", f"{d}/clip.mov"], check=True)
        self.assertEqual(photofile._extract_date_taken(f"{d}/clip.mov"), datetime.datetime(2024, 5, 6, 10, 8, 9))
        # A photo without an EXIF date that exiftool can date (XMP in a PNG)
        Image.new("RGB", (4, 4)).save(f"{d}/p.png")
        subprocess.run(["exiftool", "-q", "-overwrite_original", "-XMP-xmp:CreateDate=2020:02:03 04:05:06",
                        "-XMP-photoshop:DateCreated=2020:02:03 04:05:06", f"{d}/p.png"], check=True)
        self.assertEqual(photofile._extract_date_taken(f"{d}/p.png"), datetime.datetime(2020, 2, 3, 4, 5, 6))


class BackgroundSaveTests(IngestCase):
    def test_thumbnails_and_ai_runs_dont_undo_other_changes(self):
        jpeg(self.ingest + "E.JPG")
        photo = self.run_ingest()[0]
        stale = Photo.objects.get(id=photo.id)
        Photo.objects.filter(id=photo.id).update(hidden=True, latitude=1.5, longitude=2.5,
                                                 ai_index_info={"objects": [92]})
        stale.gen_thumbnail()
        stale.merge_ai_index_info(blur_score=12.0)
        fresh = Photo.objects.get(id=photo.id)
        self.assertEqual((fresh.hidden, fresh.latitude, fresh.longitude), (True, 1.5, 2.5))
        self.assertEqual(fresh.ai_index_info, {"objects": [92], "blur_score": 12.0})
        self.assertEqual(fresh.thumb_version, 1)

    def test_quality_and_objects_keep_each_others_keys(self):
        from apps.photos.AI import quality
        jpeg(self.ingest + "F.JPG")
        photo = self.run_ingest()[0]
        stale = Photo.objects.get(id=photo.id)
        Photo.objects.filter(id=photo.id).update(ai_index_info={"objects": [5]})
        quality.run([stale])
        info = Photo.objects.get(id=photo.id).ai_index_info
        self.assertEqual(info["objects"], [5])
        self.assertIn("blur_score", info)


class KeepDaysTests(IngestCase):
    """How long a proven copy stays in Ingest: the server's default per kind, or the library's own."""

    def test_kinds(self):
        self.assertEqual([ingest.kind_of(n) for n in ("a.JPG", "b.mp4", "c.CR2", "d.heic")],
                         ["photo", "video", "raw", "photo"])

    def test_a_library_without_its_own_uses_the_servers_and_one_with_its_own_wins(self):
        with override_settings(PHOTOS_INGEST_KEEP_DAYS={"photo": 90, "video": 30, "raw": 30}):
            self.assertEqual([ingest.keep_days(self.library, k) for k in ingest.KEEP_KINDS], [90, 30, 30])
            self.library.keep_photos_days, self.library.keep_raw_days = 0, 400
            self.assertEqual([ingest.keep_days(self.library, k) for k in ingest.KEEP_KINDS], [0, 30, 400])

    def test_a_librarys_zero_deletes_a_proven_copy_at_the_next_ingest(self):
        jpeg(self.ingest + "IMG_1.JPG")
        self.run_ingest()
        self.run_ingest()
        self.assertTrue(os.path.isfile(self.ingest + "IMG_1.JPG"))  # the server's 365 days
        Library.objects.filter(pk=self.library.pk).update(keep_photos_days=0)
        self.library.refresh_from_db()
        self.run_ingest()
        self.assertFalse(os.path.exists(self.ingest + "IMG_1.JPG"))
        self.assertEqual(self.paths(), ["2024/5/IMG_1.JPG"])


class MoveIngestTests(IngestCase):
    """`manage.py ingest --move`: each file imported leaves Ingest; anything not proven in the library stays."""

    def move(self):
        return indeximg.photo_ingest_for_library(self.library, self.user, refresh_matviews=False, move=True)

    def test_imported_files_leave_ingest_as_the_same_file(self):
        jpeg(self.ingest + "trip/IMG_1.JPG")
        before = os.stat(self.ingest + "trip/IMG_1.JPG")
        self.assertEqual(len(self.move()), 1)
        self.assertFalse(os.path.exists(self.ingest + "trip/IMG_1.JPG"))
        after = os.stat(self.lib + "2024/5/IMG_1.JPG")
        self.assertEqual((after.st_ino, after.st_mtime_ns, after.st_nlink), (before.st_ino, before.st_mtime_ns, 1))

    def test_a_file_already_in_the_library_stays_in_ingest(self):
        jpeg(self.ingest + "IMG_1.JPG")
        self.run_ingest()  # an ordinary ingest copies
        self.assertEqual(self.move(), [])
        self.assertTrue(os.path.isfile(self.ingest + "IMG_1.JPG"))  # retention decides, not the move

    def test_a_raw_moves_with_its_photo_and_a_lonely_one_stays(self):
        jpeg(self.ingest + "IMG_7.JPG")
        for name in ("IMG_7.CR2", "LONELY.CR2"):
            with open(self.ingest + name, "wb") as f:
                f.write(name.encode())
        with mock.patch.object(ingest, "_extract_date_taken", return_value=datetime.datetime(2024, 5, 6, 7)):
            self.move()
        self.assertEqual(sorted(os.listdir(self.ingest)), ["LONELY.CR2"])
        self.assertTrue(os.path.isfile(self.lib + "2024/5/IMG_7.CR2"))

    def test_a_failed_import_keeps_the_file_in_ingest(self):
        jpeg(self.ingest + "IMG_2.JPG")
        with mock.patch.object(Photo, "save", side_effect=RuntimeError("db down")):
            self.assertEqual(self.move(), [])
        self.assertTrue(os.path.isfile(self.ingest + "IMG_2.JPG"))
        self.assertFalse(os.path.exists(self.lib + "2024/5/IMG_2.JPG"))

    def test_across_disks_the_copy_is_checked_before_the_ingest_file_goes(self):
        jpeg(self.ingest + "IMG_3.JPG")
        with mock.patch("os.link", side_effect=OSError(18, "Invalid cross-device link")), \
                mock.patch.object(ingest, "same_content", return_value=False):
            self.move()
        self.assertTrue(os.path.isfile(self.ingest + "IMG_3.JPG"))  # not proven: kept
        with mock.patch("os.link", side_effect=OSError(18, "Invalid cross-device link")):
            jpeg(self.ingest + "IMG_4.JPG", (1, 2, 3))
            self.move()
        self.assertFalse(os.path.exists(self.ingest + "IMG_4.JPG"))
        self.assertTrue(os.path.isfile(self.lib + "2024/5/IMG_4.JPG"))

    def test_an_ordinary_ingest_still_copies(self):
        jpeg(self.ingest + "IMG_5.JPG")
        self.run_ingest()
        self.assertTrue(os.path.isfile(self.ingest + "IMG_5.JPG"))
        self.assertEqual(os.stat(self.ingest + "IMG_5.JPG").st_nlink, 1)  # a copy, not a link

    def test_the_command(self):
        from io import StringIO
        from django.core.management import call_command
        from django.core.management.base import CommandError
        jpeg(self.ingest + "IMG_6.JPG")
        out = StringIO()
        with mock.patch("apps.photos.management.commands.ingest.index_new") as index, \
                mock.patch("apps.photos.management.commands.ingest.refresh_photo_matviews"):
            call_command("ingest", "--library", str(self.library.id), "--move", stdout=out)
        self.assertIn("Phone (id", out.getvalue())
        self.assertEqual(len(index.call_args[0][0]), 1)
        self.assertFalse(os.path.exists(self.ingest + "IMG_6.JPG"))
        with self.assertRaisesMessage(CommandError, "No library with id 999"):
            call_command("ingest", "--library", "999")
