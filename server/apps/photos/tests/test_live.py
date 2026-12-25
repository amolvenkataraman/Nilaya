"""Live Photos and motion photos (photos/live.py): the two files of a Live Photo are one item whichever comes first,
the clip goes wherever its photo goes, and a motion photo's clip is served out of the photo itself."""

import datetime
import os
import struct
from io import BytesIO, StringIO
from unittest import mock

from django.core.management import call_command
from PIL import Image

from apps.photos import imaging, ingest, live, signed, trash
from apps.photos.indeximg import delete_photos
from apps.photos.ingest import Run, ingest_paths
from apps.photos.models import Album, AlbumPhoto, Favourite, Library, LibraryMember, Photo
from apps.photos.screenshots.moves import move

from .test_ingest import IngestCase

ID, OTHER = "7E5D5B0A-2C11-4A53-9D1E-1234567890AB", "00000000-2C11-4A53-9D1E-1234567890AB"
MP4 = struct.pack(">I4s4sI", 16, b"ftyp", b"isom", 0) + struct.pack(">I4s", 108, b"mdat") + b"m" * 100


def box(kind, *inside):
    body = b"".join(inside)
    return struct.pack(">I4s", 8 + len(body), kind) + body


def still(path, content_id=ID, colour=(200, 40, 40), xmp=None, taken="2024:06:30 23:59:59"):
    """A JPEG as an iPhone writes it, as far as Live Photos go: Apple's MakerNotes with the identifier (tag 0x0011)."""
    exif = Image.Exif()
    camera = exif.get_ifd(0x8769)
    camera[36867] = taken
    if content_id:
        text = content_id.encode() + b"\0"
        camera[0x927C] = b"Apple iOS\0\0\1MM" + struct.pack(">HHHII", 1, 0x0011, 2, len(text), 32) + b"\0" * 4 + text
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (64, 48), colour).save(path, "JPEG", exif=exif.tobytes(), **({"xmp": xmp} if xmp else {}))
    return path


def clip(path, content_id=ID, body=b"frames"):
    """A .MOV of nothing but a track's size and the QuickTime keys: iPhones list a clip's identifier second or later."""
    track = box(b"trak", box(b"tkhd", struct.pack(">I", 1) + b"\0" * 72 + struct.pack(">II", 1440 << 16, 1080 << 16)))
    keys = [b"com.apple.quicktime.make", b"com.apple.quicktime.content.identifier"]
    values = [b"Apple", content_id.encode()]
    meta = box(b"meta", box(b"hdlr", b"\0" * 24),
               box(b"keys", struct.pack(">II", 0, 2), *(box(b"mdta", k) for k in keys)),
               box(b"ilst", *(box(struct.pack(">I", n), box(b"data", struct.pack(">II", 1, 0), v))
                              for n, v in enumerate(values, 1))))
    with open(path, "wb") as f:
        f.write(box(b"ftyp", b"qt  \0\0\0\0") + box(b"mdat", body) + box(b"moov", track, meta))
    return path


class LivePhotoTests(IngestCase):
    def pair(self):
        """The one item there is, checked: a photo whose clip is next to it, whole."""
        photo = Photo.objects.get()
        self.assertFalse(photo.video)
        self.assertTrue(os.path.isfile(self.lib + photo.live_filepath))
        self.assertGreater(photo.size_total_kb * 1024 + 1024, os.path.getsize(self.lib + photo.live_filepath))
        return photo

    def test_one_item_whichever_file_comes_first(self):
        for first, second in ((still, clip), (clip, still)):
            with self.subTest(first=first.__name__):
                name = {still: "IMG_7001.JPG", clip: "IMG_7001.MOV"}
                first(self.ingest + name[first])
                self.assertEqual(len(self.run_ingest()), 1)
                second(self.ingest + name[second])
                self.run_ingest()
                photo = self.pair()
                self.assertNotEqual(photo.live_md5, photo.md5_hash)
                self.run_ingest()  # both files are still in Ingest: known, not brought in again
                self.pair()
                delete_photos([photo])
                self.assertEqual(os.listdir(self.ingest), [])  # its Ingest copies, or the next ingest brings them back
                self.assertFalse(os.path.exists(self.lib + photo.live_filepath))

    def test_in_trash_the_two_stay_one(self):
        still(self.ingest + "IMG_7001.JPG")
        clip(self.ingest + "IMG_7001.MOV")
        photo, = self.run_ingest()
        trash.put([photo])
        self.assertEqual(self.run_ingest(), [])  # both were in Ingest all along
        self.assertEqual(Photo.all_kinds.count(), 1)
        self.assertEqual(ingest_paths(self.library, self.user, [self.ingest + "IMG_7001.MOV"], Run(held="leave")), [photo])
        photo = self.pair()
        trash.put([photo])
        self.assertEqual(trash.purge(Photo.all_kinds.all()), 1)
        self.assertEqual(os.listdir(self.ingest), [])
        self.assertFalse(os.path.exists(self.lib + photo.live_filepath))

    def test_a_clip_whose_photo_is_in_trash_without_it_is_a_video(self):
        still(self.ingest + "IMG_7001.JPG")
        trash.put(self.run_ingest())
        clip(self.ingest + "IMG_7001.MOV")
        self.assertEqual([p.video for p in self.run_ingest()], [True])

    def test_a_raw_then_a_clip_then_their_photo_are_one(self):
        with open(self.ingest + "IMG_7001.DNG", "wb") as f:
            f.write(b"raw")
        when = datetime.datetime(2024, 6, 30, 23, 59, 59)
        with mock.patch.object(imaging, "raw_preview", return_value=(b"", 1)), \
                mock.patch.object(ingest, "_extract_date_taken", return_value=when):
            raw, = self.run_ingest()
            clip(self.ingest + "IMG_7001.MOV")
            self.run_ingest()
            still(self.ingest + "IMG_7001.JPG")
            self.run_ingest()
        photo = self.pair()
        self.assertEqual((photo.id, photo.raw_filepath), (raw.id, "2024/6/IMG_7001.DNG"))

    def test_an_edited_photo_takes_only_the_edited_clip_and_a_stranger_neither(self):
        still(self.ingest + "IMG_E7001.JPG", colour=(0, 0, 200))
        clip(self.ingest + "IMG_7001.MOV")
        clip(self.ingest + "IMG_9.MOV", OTHER)
        self.run_ingest()
        self.assertEqual(Photo.objects.filter(live_filepath=None).count(), 3)
        still(self.ingest + "IMG_7001.JPG")
        clip(self.ingest + "IMG_E7001.MOV", body=b"edited")
        self.run_ingest()
        pairs = {os.path.basename(p): os.path.basename(c or "") for p, c in Photo.objects.values_list("filepath", "live_filepath")}
        self.assertEqual(pairs, {"IMG_7001.JPG": "IMG_7001.MOV", "IMG_E7001.JPG": "IMG_E7001.MOV", "IMG_9.MOV": ""})

    def test_the_clips_places_in_albums_and_hiding_go_to_the_photo(self):
        clip(self.ingest + "IMG_7001.MOV")
        row = self.run_ingest()[0]
        Favourite.objects.create(user=self.user, photo=row)
        Photo.objects.filter(id=row.id).update(caption="Waves")
        album = Album.objects.create(owner=self.user, name="Trip", public=True, cover_photo=row)
        AlbumPhoto.objects.create(album=album, photo=row)
        Photo.objects.filter(id=row.id).update(hidden=True)
        still(self.ingest + "IMG_7001.JPG")
        self.run_ingest()
        photo = self.pair()
        album.refresh_from_db()
        self.assertTrue(photo.hidden)
        self.assertEqual((album.cover_photo, album.entries.get().photo), (photo, photo))
        self.assertEqual((photo.caption, Favourite.objects.get().photo), ("Waves", photo))
        Photo.objects.update(hidden=False)
        LibraryMember.objects.get_or_create(library=self.library, user=self.user, defaults={"role": "owner"})
        shared = self.client.get(f"/api/v3/photos/public/albums/{album.id}/photos").json()["items"][0]
        self.assertIsNone(shared["live_url"])  # a link shows the photo only
        self.client.force_login(self.user)
        mine = self.client.get(f"/api/v3/photos/{photo.id}").json()
        self.assertTrue(mine["live_url"].endswith(photo.live_filepath))
        held = self.client.post("/api/v3/photos/have", {"md5": [photo.live_md5, photo.md5_hash]}, content_type="application/json")
        self.assertEqual(held.json(), {photo.live_md5: str(photo.id), photo.md5_hash: str(photo.id)})

    def test_moving_it_takes_the_clip_along_or_moves_neither(self):
        still(self.ingest + "IMG_7001.JPG")
        clip(self.ingest + "IMG_7001.MOV")
        self.run_ingest()
        shots = Library.objects.create(name="Shots", owner=self.user, path=self.dir + "/shots/", kind="screenshots")
        photo = Photo.objects.get()
        moved = move(photo, shots)
        self.assertTrue(os.path.isfile(shots.path + moved.live_filepath) and os.path.isfile(shots.path + moved.filepath))
        self.assertFalse(os.path.exists(self.lib + photo.live_filepath))

    def test_pairs_from_before_are_joined_after_a_look(self):
        still(self.lib + "a/IMG_1.JPG")
        clip(self.lib + "a/IMG_1.MOV")
        still(self.lib + "a/IMG_2.JPG", OTHER)
        clip(self.lib + "a/IMG_2.MOV", OTHER)
        for name in ("IMG_1.JPG", "IMG_1.MOV", "IMG_2.JPG", "IMG_2.MOV"):
            Photo.objects.create(owner=self.user, library=self.library, filepath=f"a/{name}", video=name.endswith("MOV"),
                                 hidden=name == "IMG_2.MOV")  # joining would hide IMG_2 from everyone: left alone

        def run(*args):
            out = StringIO()
            call_command("join_live_photos", *args, stdout=out)
            return out.getvalue()

        self.assertIn("a/IMG_1.JPG + a/IMG_1.MOV\n1 Live Photos would be joined", run("--dry-run"))
        self.assertEqual(Photo.objects.filter(content_id=None).count(), 4)
        self.assertIn("1 left alone", run())
        self.assertIn("0 Live Photos", run())
        self.assertEqual(self.paths(), ["a/IMG_1.JPG", "a/IMG_2.JPG", "a/IMG_2.MOV"])
        self.assertEqual(len(os.listdir(self.lib + "a")), 4)  # every file is where it was


class MotionPhotoTests(IngestCase):
    GOOGLE = """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
        <rdf:Description %s><Container:Directory><rdf:Seq>%s</rdf:Seq></Container:Directory></rdf:Description></rdf:RDF></x:xmpmeta>"""

    def item(self, semantic, length):
        return (f'<rdf:li rdf:parseType="Resource"><Container:Item Item:Mime="x/y" Item:Semantic="{semantic}" '
                f'Item:Length="{length}"/></rdf:li>')

    def test_each_way_a_phone_says_where_the_clip_is(self):
        parts = self.GOOGLE % ("", self.item("Primary", 0) + self.item("GainMap", 5) + self.item("MotionPhoto", len(MP4)))
        older = self.GOOGLE % (f'GCamera:MicroVideoOffset="{len(MP4)}"', "")
        name = b"MotionPhoto_Data"
        block = struct.pack("<HHI", 0, 0x0A30, len(name)) + name + MP4
        listed = b"SEFH" + struct.pack("<II", 106, 1) + struct.pack("<HHII", 0, 0x0A30, len(block), len(block))
        samsung = block + listed + struct.pack("<I", len(listed)) + b"SEFT"
        for what, xmp, tail in (("Google", parts, b"gain!" + MP4), ("Google, older", older, MP4), ("Samsung", None, samsung)):
            with self.subTest(what):
                path = still(self.ingest + "PXL_1.MP.jpg", None, xmp=xmp and xmp.encode())
                before = os.path.getsize(path)
                with open(path, "ab") as f:
                    f.write(tail)
                photo = self.run_ingest()[0]
                self.assertEqual((photo.motion_start, photo.motion_size), (before + tail.index(MP4), len(MP4)))
                delete_photos([photo])
        with_xmp_only = still(self.ingest + "edited.jpg", None, xmp=older.encode())  # an editor dropped the clip
        with open(with_xmp_only, "rb") as f:
            self.assertIsNone(live.motion(f, older.encode()))

    def test_the_clip_is_served_whole_or_in_parts_and_only_by_its_signed_url(self):
        photo = Photo(library=self.library, filepath="PXL_1.MP.jpg", motion_start=7, motion_size=len(MP4))
        with open(photo.get_filepath(), "wb") as f:
            f.write(b"picture" + MP4 + b"trailer")
        url = signed.live_url(photo)
        whole = self.client.get(url)
        self.assertEqual((whole.status_code, whole.content, whole["Content-Type"]), (200, MP4, "video/mp4"))
        self.assertIn('filename="PXL_1.MP.mp4"', whole["Content-Disposition"])
        part = self.client.get(url, headers={"range": "bytes=4-7"})
        self.assertEqual((part.status_code, part.content, part["Content-Range"]), (206, b"ftyp", f"bytes 4-7/{len(MP4)}"))
        self.assertEqual(self.client.get(url.replace("start=7", "start=0")).status_code, 404)
