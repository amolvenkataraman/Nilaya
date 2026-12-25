"""The other ways into ingest besides an Ingest folder: `manage.py ingest_file` and uploads from the web app
(photos/webupload.py). Both go through photos/ingest.py like a folder ingest."""

import datetime
import io
import os
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from PIL import Image

from nilaya.users.models import User

from apps.photos import ingest, webupload
from apps.photos.models import Library, LibraryMember, Photo

from .test_ingest import IngestCase, jpeg


class IngestFileTests(IngestCase):
    def call(self, *args):
        out = StringIO()
        with mock.patch("apps.photos.management.commands.ingest_file.index_new"), \
                mock.patch("apps.photos.models.refresh_photo_matviews"):
            call_command("ingest_file", "--library", str(self.library.id), *args, stdout=out, stderr=StringIO())
        return out.getvalue()

    def test_files_are_only_read_by_default(self):
        src = jpeg(self.dir + "/outside/IMG_1.JPG")
        before = os.stat(src)
        self.assertIn("1 new of 1", self.call(src))
        self.assertTrue(os.path.isfile(self.lib + "2024/5/IMG_1.JPG"))
        after = os.stat(src)
        self.assertEqual((after.st_mtime_ns, after.st_nlink), (before.st_mtime_ns, 1))  # untouched, copied
        self.assertIn("0 new of 1", self.call(src))  # held already: still left where it is
        self.assertTrue(os.path.isfile(src))

    def test_move_lets_go_once_the_library_holds_it(self):
        src = jpeg(self.dir + "/outside/IMG_2.JPG")
        ino = os.stat(src).st_ino
        self.call("--move", src)
        self.assertFalse(os.path.exists(src))
        self.assertEqual(os.stat(self.lib + "2024/5/IMG_2.JPG").st_ino, ino)

    def test_move_never_takes_a_librarys_own_file(self):
        self.call(jpeg(self.dir + "/outside/IMG_4.JPG"))
        own = self.lib + "2024/5/IMG_4.JPG"
        link = self.dir + "/by-another-path"
        os.symlink(self.lib, link)
        other = Library.objects.create(name="Other", owner=self.user, path=self.dir + "/other/")
        for args in ((own,), (link + "/2024/5/IMG_4.JPG",), ("--library", str(other.id), own)):
            with self.subTest(args=args):
                self.assertIn("0 new of 1; 1 stayed", self.call("--move", *args))
                self.assertTrue(os.path.isfile(own))
        self.assertEqual(Photo.objects.count(), 1)
        self.assertIn("1 new of 1", self.call("--library", str(other.id), own))  # a copy only reads it
        waiting = jpeg(self.ingest + "IMG_5.JPG")  # an Ingest folder's files aren't the library's yet
        self.assertIn("1 new of 1", self.call("--move", waiting))
        self.assertFalse(os.path.exists(waiting))

    def test_a_photo_and_its_raw_pair_up(self):
        photo = jpeg(self.dir + "/outside/IMG_7.JPG")
        raw = self.dir + "/outside/IMG_7.CR2"
        with open(raw, "wb") as f:
            f.write(b"raw")
        with mock.patch.object(ingest, "_extract_date_taken", return_value=datetime.datetime(2024, 5, 6, 7)):
            self.call(raw, photo)  # the RAW named first: photos still go first
        self.assertEqual(Photo.objects.get().raw_filepath, "2024/5/IMG_7.CR2")

    def test_refusals(self):
        other = self.dir + "/notes.txt"
        with open(other, "w") as f:
            f.write("hi")
        with self.assertRaisesMessage(CommandError, "Nothing to ingest"):
            self.call(other)
        User.objects.create_user("bo", password="pw")
        with self.assertRaisesMessage(CommandError, "doesn't own or edit"):
            self.call("--user", "bo", jpeg(self.dir + "/outside/IMG_3.JPG"))
        with self.assertRaisesMessage(CommandError, "No library with id 999"):
            call_command("ingest_file", "--library", "999", other)


def png(colour=(10, 20, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), colour).save(buf, "PNG")
    return buf.getvalue()


class UploadTests(IngestCase):
    def setUp(self):
        super().setUp()
        LibraryMember.all_kinds.get_or_create(library=self.library, user=self.user, defaults={"role": "owner"})
        self.client.force_login(self.user)
        self.uploads = self.ingest + "Uploads/"

    def send(self, body, name, **query):
        params = "&".join(f"{k}={v}" for k, v in {"name": name, **query}.items())
        return self.client.post(f"/api/v3/photos/libraries/{self.library.id}/upload?{params}", data=body,
                                content_type="application/octet-stream")

    def left(self):
        return sorted(os.listdir(self.uploads)) if os.path.isdir(self.uploads) else []

    def test_a_photo_goes_in_and_nothing_stays_behind(self):
        body = open(jpeg(self.dir + "/src/IMG_1.JPG"), "rb").read()
        r = self.send(body, "IMG_1.JPG")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["status"], "new")
        self.assertEqual(Photo.objects.get(id=r.json()["photo_id"]).filepath, "2024/5/IMG_1.JPG")
        self.assertEqual(self.left(), [])  # moved in: no Ingest copy, no part file
        self.assertEqual(os.stat(self.lib + "2024/5/IMG_1.JPG").st_nlink, 1)
        again = self.send(body, "IMG_1.JPG")
        self.assertEqual(again.json()["status"], "in")  # held already: dropped at once
        self.assertEqual(self.left(), [])
        self.assertEqual(Photo.objects.count(), 1)

    def test_a_photo_without_a_date_is_dated_as_on_the_device(self):
        when = datetime.datetime(2021, 3, 4, 5, 6, 7)
        r = self.send(png(), "plain.png", modified=int(when.timestamp() * 1000))
        self.assertEqual(r.status_code, 200, r.content)
        photo = Photo.objects.get(id=r.json()["photo_id"])
        self.assertEqual(photo.filepath, "2021/3/plain.png")

    def test_what_isnt_taken(self):
        self.assertEqual(self.send(b"hello", "notes.txt").status_code, 415)
        self.assertEqual(self.send(b"PK\x03\x04zipzipzip", "bomb.jpg").status_code, 415)  # an archive, renamed
        self.assertEqual(self.send(png(), ".hidden.png").status_code, 400)
        self.assertEqual(self.send(b"", "empty.png").status_code, 400)
        with mock.patch.object(webupload, "MAX_BYTES", 10):
            self.assertEqual(self.send(png(), "big.png").status_code, 413)
        self.assertEqual(self.left(), [])
        self.assertEqual(Photo.objects.count(), 0)

    def test_only_owners_and_editors(self):
        viewer = User.objects.create_user("vi", password="pw")
        LibraryMember.all_kinds.create(library=self.library, user=viewer, role="viewer")
        self.client.force_login(viewer)
        self.assertEqual(self.send(png(), "a.png").status_code, 403)
        self.client.force_login(User.objects.create_user("st", password="pw"))
        self.assertEqual(self.send(png(), "a.png").status_code, 404)

    def test_a_lonely_raw_and_a_busy_library_wait_in_ingest(self):
        r = self.send(b"II*\x00rawbytes", "LONELY.CR2")
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(self.left(), ["LONELY.CR2"])  # the next ingest pairs it once its photo comes
        with ingest.ingest_lock(self.library.pk), mock.patch.object(webupload, "WAIT_SECONDS", 0):
            r = self.send(png(), "busy.png")
        self.assertEqual(r.json()["status"], "waiting")
        self.assertEqual(self.left(), ["LONELY.CR2", "busy.png"])

    def test_a_name_taken_in_uploads_is_numbered(self):
        os.makedirs(self.uploads)
        with open(self.uploads + "LONELY.CR2", "wb") as f:
            f.write(b"II*\x00other")
        self.send(b"II*\x00rawbytes", "LONELY.CR2")
        self.assertEqual(self.left(), ["LONELY.CR2", "LONELY_2.CR2"])

    def test_rules(self):
        rules = self.client.get("/api/v3/photos/upload-rules").json()
        self.assertEqual(rules["max_bytes"], 1024 ** 3)
        self.assertIn("jpg", rules["extensions"])
        self.assertIn("cr2", rules["extensions"])
