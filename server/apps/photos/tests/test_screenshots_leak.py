"""Screenshots never show where photos do. Every GET endpoint of Photos, Places and the calendar's insights is
called (found from the API schema, so a new endpoint is covered the day it's added, or this test asks for its
parameters) before and after a screenshot arrives that matches everything those pages look for: the same place,
an "on this day" date, a detected object, a camera, an MD5. The answers must be byte for byte the same, in normal
and in show-hidden mode. A screenshot linked into a shared album and made its cover behind the API's back (the
add-time check is the first lock) must still not show. Writes that name the screenshot must change nothing.
A photo in Trash (photos/trash.py) is held to the same: with a face, in an album and its cover, it shows nowhere.

A second test greps the code for ways around Photo.objects (raw SQL, the all-kinds managers): each one is on an
allow-list here, so a new one gets a conscious look."""

import datetime
import pathlib
import re
import uuid

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from nilaya.api import api
from apps.places.models import Group, Place
from nilaya.users.models import User

from apps.photos import trash
from apps.photos.models import (SCREENSHOT, Album, AlbumMember, AlbumPhoto, Face, FaceAssignment, FacePerson, Library,
                                LibraryMember, Photo, refresh_photo_matviews)
from apps.photos.screenshots.models import Screenshot

PREFIXES = ("/api/v3/photos", "/api/v3/places", "/api/v3/calendar/insights")
# GETs that never read photos (static guides, placewise lookups, the session's switch, the folder picker) or are the
# screenshots' own, or list libraries of both kinds on purpose (Photos › Libraries).
NOT_PHOTOS = re.compile(r"/guide\.md$|/places/(geocode|here|outline)$|/photos/hidden-mode$|/photos/screenshots"
                        r"|/photos/libraries/(manage|folders)$")
TRASH = re.compile(r"/photos/(trash|sidebar)")  # what does tell of Trash
LAT, LON = 43.4643, -80.5204
# Required query parameters, by name. A new endpoint with another required parameter fails until it's added here.
QUERY = {"start": None, "end": None, "south": LAT - 1, "north": LAT + 1, "west": LON - 1, "east": LON + 1,
         "latitude": LAT, "longitude": LON}
# Optional parameters that take another path through the code (filters, the live table instead of the views).
VARIANTS = {
    "/api/v3/photos/timeline": [{"video": "false"}, {"q": "Waterloo"}, {"q": "Pixel"}, {"objects": "person"},
                                {"camera_make": "Google"}, {"country": "Canada"}, {"city": "Waterloo"},
                                {"order": "oldest"}, {"north": LAT + 1, "south": LAT - 1, "east": LON + 1, "west": LON - 1}],
    "/api/v3/photos/points": [{"max_alt": 5000}, {"include_planes": "true"}],
    "/api/v3/photos/search": [{"q": "Waterloo"}, {"q": "person"}, {"q": "Pixel"}, {"q": "Screens"}, {"q": "last year"}],
    "/api/v3/photos/on-this-day": [{"per_year": 50}],
    "/api/v3/calendar/insights": [{"period": "month"}],
}


class ScreenshotLeakTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("sam", password="pw")
        now = timezone.now()
        self.year_ago = now.replace(year=now.year - 1)  # "on this day"
        lib = Library.objects.create(name="Camera", owner=self.me, path="/tmp/leak/photos/")
        LibraryMember.objects.create(library=lib, user=self.me, role="owner")
        self.photo = Photo.objects.create(**self.alike(lib, "IMG_1.jpg"))
        self.shared = Album.objects.create(owner=self.me, name="Trip", public=True, cover_photo=self.photo)
        AlbumMember.objects.create(album=self.shared, user=self.me, role="owner")
        AlbumPhoto.objects.create(album=self.shared, photo=self.photo)
        group = Group.objects.create(name="Mine", owner=self.me)
        self.place = Place.objects.create(name="Home", group=group, latitude=LAT, longitude=LON)
        self.face = Face.objects.create(photo=self.photo, x=0, y=0, w=10, h=10, score=900, model=1,
                                        embedding=bytes(512), quality=100)
        self.person = FacePerson.objects.create(owner=self.me, name="Ann", centroid=bytes(512), cover=self.face)
        FaceAssignment.objects.create(user=self.me, face=self.face, person=self.person,
                                      source=FaceAssignment.CONFIRMED)
        self.client.force_login(self.me)

    def alike(self, album, name):
        """A photo or screenshot that every photo page would pick up."""
        return dict(owner=self.me, library=album, filepath=name, orientation=1, date_taken=self.year_ago,
                    latitude=LAT, longitude=LON, altitude=300, location_city="Waterloo", location_admin1="Ontario",
                    location_country="Canada", camera_make="Google", camera_model="Pixel 9", size_kb=900,
                    size_total_kb=900, width=1080, height=2400, megapixels=2.6, md5_hash=name.ljust(32, "0")[:32],
                    mimetype="image/png", ai_index_info={"objects": [0], "blur_score": 50.0},
                    thumbnail_width=88, thumbnail_height=200)

    def add_screenshot(self, shot_id=None, **extra):
        screens = Library.objects.create(name="Screens", owner=self.me, path="/tmp/leak/screens/", kind="screenshots")
        LibraryMember.all_kinds.create(library=screens, user=self.me, role="owner")
        shot = Photo.objects.create(id=shot_id or uuid.uuid4(), **self.alike(screens, "Pixel/Screenshot_1.png"),
                                    **extra)  # its kind comes from the library
        # Behind the API's back: in the shared album, and its cover.
        AlbumPhoto.objects.create(album=self.shared, photo=shot)
        Album.objects.filter(id=self.shared.id).update(cover_photo=shot)
        return shot

    def urls(self, shot_id):
        """Every GET to compare: each endpoint with its path parameters filled in, and its variants."""
        today = timezone.localdate()
        QUERY.update(start=today.replace(year=today.year - 1) - datetime.timedelta(days=200),
                     end=today.replace(year=today.year - 1) + datetime.timedelta(days=150))
        schema = api.get_openapi_schema()
        out = []
        for path, ops in schema["paths"].items():
            op = ops.get("get")
            if not op or not path.startswith(PREFIXES) or NOT_PHOTOS.search(path):
                continue
            fills = [{}]
            query = {}
            for p in op.get("parameters", []):
                name = p["name"]
                if p["in"] == "path":
                    values = self.path_values(name, p.get("schema", {}), shot_id)
                    fills = [{**f, name: v} for f in fills for v in values]
                elif p.get("required"):
                    self.assertIn(name, QUERY, f"{path}: add a value for its required parameter {name!r}")
                    query[name] = QUERY[name]
            for f in fills:
                url = path.format(**f)
                out += [(url, {**query, **v}) for v in [{}] + VARIANTS.get(path, [])]
        self.assertGreater(len(out), 40)
        return out

    def path_values(self, name, schema, shot_id):
        if name == "category":
            return schema.get("enum") or ["cities", "countries", "cameras", "objects"]
        return {"album_id": [self.shared.id], "photo_id": [self.photo.id, shot_id],
                "place_id": [self.place.id], "group_id": [self.place.group_id], "face_id": [self.face.id],
                "person_id": [self.person.id]}[name]

    def snapshot(self, shot_id):
        cache.clear()  # cached aggregates would hide a leak
        refresh_photo_matviews()
        out = {}
        for url, query in self.urls(shot_id):
            r = self.client.get(url, query)
            out[(url, tuple(sorted(query.items())))] = (r.status_code, r.content)
        return out

    def compare(self, before, after, shot):
        for key, answer in after.items():
            self.assertNotIn(str(shot.id).encode(), answer[1], key)
            self.assertNotIn(b"Screenshot_1", answer[1], key)
            self.assertEqual(before[key], answer, f"{key} changed when a screenshot arrived")

    def test_no_photo_endpoint_changes_when_a_screenshot_arrives(self):
        shot_id = uuid.uuid4()  # asked for in both runs (a 404 before it exists), so they ask the same URLs
        before = self.snapshot(shot_id)
        shot = self.add_screenshot(shot_id)
        self.assertEqual((shot.kind, Screenshot.objects.count()), (SCREENSHOT, 1))
        self.compare(before, self.snapshot(shot_id), shot)

    def test_nor_in_show_hidden_mode(self):
        self.client.post("/api/v3/photos/hidden-mode", {"show": True}, content_type="application/json")
        shot_id = uuid.uuid4()
        before = self.snapshot(shot_id)
        shot = self.add_screenshot(shot_id, hidden=True)
        self.compare(before, self.snapshot(shot_id), shot)

    def test_nor_when_there_is_a_photo_in_trash(self):
        photo_id = uuid.uuid4()
        before = self.snapshot(photo_id)
        gone = Photo.objects.create(id=photo_id, **self.alike(self.photo.library, "Screenshot_1.jpg"))
        AlbumPhoto.objects.create(album=self.shared, photo=gone)
        Album.objects.filter(id=self.shared.id).update(cover_photo=gone)
        face = Face.objects.create(photo=gone, x=0, y=0, w=10, h=10, score=900, model=1, embedding=bytes(512), quality=200)
        FaceAssignment.objects.create(user=self.me, face=face, person=self.person, source=FaceAssignment.CONFIRMED)
        FacePerson.objects.filter(id=self.person.id).update(cover=face)
        trash.put([gone])
        after = {k: v for k, v in self.snapshot(photo_id).items() if not TRASH.search(k[0])}
        self.compare(before, after, gone)

    def test_writes_naming_a_screenshot_change_nothing(self):
        shot = self.add_screenshot()
        post = lambda url, body: self.client.post(url, body, content_type="application/json")  # noqa: E731
        ids = {"ids": [str(shot.id)]}
        self.assertEqual(post(f"/api/v3/photos/albums/{self.shared.id}/photos", ids).json(), {"added": []})
        self.assertEqual(post("/api/v3/photos/hide", ids).json(), {"changed": 0})
        self.assertEqual(post("/api/v3/photos/delete", ids).json(), {"deleted": 0})
        self.assertEqual(post(f"/api/v3/photos/{shot.id}/location", {"lat": 1, "lng": 1}).status_code, 404)
        self.assertEqual(post(f"/api/v3/photos/{shot.id}/delete-original", {}).status_code, 404)
        self.assertEqual(post("/api/v3/photos/have", {"md5": [shot.md5_hash]}).json(), {})
        screens = shot.library_id
        self.assertEqual(post(f"/api/v3/photos/libraries/{screens}/only", {}).status_code, 404)
        self.assertEqual(self.client.patch(f"/api/v3/photos/libraries/{screens}", {"visible": False},
                                           content_type="application/json").status_code, 404)
        shot.refresh_from_db()
        self.assertEqual((shot.hidden, shot.latitude), (False, LAT))

    def test_a_photo_saved_into_a_screenshot_library_is_a_screenshot(self):
        screens = Library.objects.create(name="Screens", owner=self.me, path="/s/", kind="screenshots")
        made = Photo(owner=self.me, library=screens, filepath="a.png", orientation=1)
        made.save()
        self.assertEqual(made.kind, SCREENSHOT)
        self.assertFalse(Photo.objects.filter(id=made.id).exists())
        self.assertFalse(LibraryMember.objects.filter(user=self.me, library=screens).exists())


ROOT = pathlib.Path(settings.BASE_DIR)  # server/
# Every way around the photos-only managers in the code (not migrations or tests), and how often it's there.
# A new one fails this test: check it can't return a screenshot to a photo page, then add it here.
BYPASSES = re.compile(r"RawSQL\(|\.raw\(|_base_manager|FROM photos_photo|\ball_kinds\b|connection\.cursor\(\)")
ALLOWED = {
    "apps/photos/browse.py": 2,          # json_each over qs's own (photos-only) rows
    "apps/photos/search.py": 2,          # RawSQL import + one Q(id__in=RawSQL) that only narrows Photo.objects
    "apps/photos/models.py": 7,          # the managers themselves; merging ai_index_info; matview refresh
    "apps/photos/indeximg.py": 1,        # deleting an item's orig/RAW rows: every kind
    "apps/photos/ingest.py": 3,          # ingest's name check and RAW pairing, and whether a held photo or RAW is in Trash
    "apps/photos/live.py": 1,            # a clip's photo, in Trash too: photos only, as screenshots have no clips
    "apps/photos/trash.py": 7,           # Trash holds both kinds: its list, putting there, restoring and emptying
    "apps/photos/webupload.py": 1,       # uploading into a library you own or edit, either kind
    "apps/photos/management/commands/ingest_file.py": 1,  # --user must own or edit the library, either kind
    "apps/photos/tasks.py": 1,           # Ingest runs over every library the user owns or edits, screenshot ones too
    "apps/photos/api.py": 1,          # ...and so may start for a user whose only library holds screenshots
    "apps/photos/screenshots/moves.py": 2,
    "apps/photos/screenshots/ingest.py": 1,  # held_in: an Ingest file already a photo or a screenshot isn't routed again
    "apps/photos/screenshots/api.py": 2,  # the user's libraries of one kind (memberships filtered by library kind)
    "apps/photos/people.py": 2,          # writes only: a library's or a moved screenshot's faces markers dropped
    "apps/photos/api_libraries.py": 5,   # Photos › Libraries: either kind's libraries, their counts; a new one's owner;
                                         # the screenshot libraries a photo library may send its screenshots to;
                                         # either kind's owner setting how long its Ingest keeps files
    "nilaya/analytics/middleware.py": 1,   # its own table
    "nilaya/port/core.py": 4,              # the v2 copy: bulk saves of every kind, sequence resets
    "nilaya/port/checks.py": 2,            # the copy's checks: every photo and library, hidden or not
}


class BypassGuardTests(TestCase):
    def test_every_way_around_photo_objects_is_known(self):
        found = {}
        for path in ROOT.rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            # plans/ is git-ignored notes and drafts, not the app
            if "/migrations/" in rel or "/test" in rel or rel.startswith(("localdev/", "frontend/", "plans/", ".")):
                continue
            n = len(BYPASSES.findall(path.read_text(errors="ignore")))
            if n:
                found[rel] = n
        self.assertEqual(found, {k: v for k, v in ALLOWED.items() if v})
