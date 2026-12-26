"""Photos API: only photos from albums you subscribe to; cursor paging."""

import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.utils import timezone

from nilaya.users import preferences
from nilaya.users.models import User

from apps.photos.models import Album, AlbumMember, AlbumPhoto, Library, LibraryMember, Photo, refresh_photo_matviews

# Tests that read photos_photo_daily / photos_photo_location_cache call refresh_photo_matviews() after
# writing: materialized views on Postgres (the refresh sees the test transaction's rows), plain views on SQLite.


class PhotosApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("fay", password="pw")
        self.stranger = User.objects.create_user("gus", password="pw")
        album = Library.objects.create(name="Camera", owner=self.user, path="/tmp/photos/")
        LibraryMember.objects.create(library=album, user=self.user, role="owner")
        base = timezone.now()
        self.photos = [Photo.objects.create(owner=self.user, library=album, filepath=f"p{i}.jpg", orientation=1,
                                            date_taken=base - datetime.timedelta(hours=i)) for i in range(3)]

    def test_timeline_pages_with_a_cursor(self):
        self.client.force_login(self.user)
        first = self.client.get("/api/v3/photos/timeline?limit=2").json()
        self.assertEqual(len(first["items"]), 2)
        rest = self.client.get("/api/v3/photos/timeline", {"limit": 2, "before": first["next_before"]}).json()
        self.assertEqual([p["id"] for p in rest["items"]], [str(self.photos[2].id)])
        self.assertIsNone(rest["next_before"])

    def test_cursor_does_not_skip_photos_with_the_same_timestamp(self):
        same = self.photos[0].date_taken
        burst = [Photo.objects.create(owner=self.user, library=self.photos[0].library, filepath=f"b{i}.jpg", orientation=1,
                                      date_taken=same) for i in range(3)]
        self.client.force_login(self.user)
        seen, params = [], {"limit": 2}
        while True:
            page = self.client.get("/api/v3/photos/timeline", params).json()
            seen += [p["id"] for p in page["items"]]
            if not page["next_before"]:
                break
            params = {"limit": 2, "before": page["next_before"], "before_id": page["next_before_id"]}
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), 3 + len(burst))

    def test_details_browse_and_filters(self):
        p = self.photos[0]
        p.camera_make, p.camera_model, p.location_city, p.location_country = "Google", "Pixel 9", "Toronto", "Canada"
        p.exif, p.size, p.size_total, p.ai_index_info = {"FNumber": "f/1.7", "ISOSpeedRatings": "100"}, 2048, 4096, {"objects": [0, 5, 11]}
        p.save()  # 11: street lights, a tag an earlier model gave that the current one has no label for
        self.client.force_login(self.user)
        d = self.client.get(f"/api/v3/photos/{p.id}/details").json()
        self.assertEqual((d["camera_model"], d["fnumber"], d["city"]), ("Pixel 9", "f/1.7", "Toronto"))
        self.assertEqual(sorted(o["name"] for o in d["objects"]), ["Car", "Person"])  # 11 not shown
        cams = self.client.get("/api/v3/photos/browse/cameras").json()
        self.assertEqual(cams[0]["display"], "Pixel 9 (Google)")
        objs = {o["display"]: o["count"] for o in self.client.get("/api/v3/photos/browse/objects").json()}
        self.assertEqual(objs["Person"], 1)
        ids = lambda q: [x["id"] for x in self.client.get(f"/api/v3/photos/timeline?{q}").json()["items"]]
        self.assertEqual(ids("camera=Pixel 9"), [str(p.id)])
        self.assertEqual(ids("objects=car"), [str(p.id)])

    def test_stats_and_storage(self):
        Photo.objects.filter(id=self.photos[1].id).update(video=True, size_kb=1000, size_total_kb=1500, duration_s=30)
        refresh_photo_matviews()  # the per-day figures read the daily view
        self.client.force_login(self.user)
        s = self.client.get("/api/v3/photos/stats").json()
        self.assertEqual((s["totals"]["photos"], s["totals"]["videos"]), (2, 1))
        self.assertEqual(sum(s["by_hour"]["photos"]) + sum(s["by_hour"]["videos"]), 3)
        self.assertEqual(sum(s["by_day_of_month"]["videos"]), 1)
        self.assertEqual(sum(s["by_month_of_year"]["length_s"]), 30)
        st = self.client.get("/api/v3/photos/storage").json()
        self.assertEqual((st["video"]["count"], st["video"]["total_kb"], st["video"]["length_s"]), (1, 1500, 30))

    def test_storage_tables_add_up_for_every_year_and_library(self):
        def get_storage_breakdown(qs):  # straight sums over the rows, to check the tables against
            from django.db.models import Count, Sum

            def part(rows, duration=False):
                t = rows.aggregate(opt=Sum("size_kb"), tot=Sum("size_total_kb"), cnt=Count("id"), duration=Sum("duration_s"))
                out = {"opt": t["opt"] or 0, "tot": t["tot"] or 0, "cnt": t["cnt"]}
                out["overhead"] = out["tot"] - out["opt"]
                if duration:
                    out["duration"] = t["duration"] or 0
                return out
            return {"all": part(qs), "photo": part(qs.filter(video=False)), "video": part(qs.filter(video=True), True)}
        album = self.photos[0].library
        other = Library.objects.create(name="Old scans", owner=self.user, path="/tmp/scans/")
        LibraryMember.objects.create(library=other, user=self.user, role="owner")
        for i, year in enumerate(range(2001, 2026)):  # 25 years, more than any top-N
            when = datetime.datetime(year, 6, 15, 12, tzinfo=datetime.timezone.utc)
            Photo.objects.create(owner=self.user, library=other, filepath=f"s{i}.jpg", orientation=1, date_taken=when,
                                 size_kb=100 + i, size_total_kb=300 + i)
            Photo.objects.create(owner=self.user, library=other, filepath=f"v{i}.mp4", orientation=1, date_taken=when,
                                 video=True, size_kb=1000, size_total_kb=4000, duration_s=3600 * 5)
        self.client.force_login(self.user)
        st = self.client.get("/api/v3/photos/storage").json()
        self.assertEqual([y["year"] for y in st["by_year"]][-25:], list(range(2025, 2000, -1)))
        y2003 = next(y for y in st["by_year"] if y["year"] == 2003)
        self.assertEqual((y2003["photo_kb"], y2003["raw_kb"], y2003["video_count"], y2003["original_kb"], y2003["video_s"],
                          y2003["total_kb"]), (102, 200, 1, 3000, 18000, 4302))
        self.assertEqual(sum(m["count"] for m in st["by_month"]), Photo.objects.filter(library__in=[album, other]).count())
        for lib in (album, other):
            bd = get_storage_breakdown(Photo.objects.filter(library=lib))
            row = next(r for r in st["by_library"] if r["id"] == lib.id)
            self.assertEqual((row["photo_count"], row["photo_kb"], row["raw_kb"], row["video_count"], row["video_s"],
                              row["video_kb"], row["original_kb"], row["total_kb"]),
                             (bd["photo"]["cnt"], bd["photo"]["opt"], bd["photo"]["overhead"], bd["video"]["cnt"],
                              bd["video"]["duration"], bd["video"]["opt"], bd["video"]["overhead"], bd["all"]["tot"]))
        bd = get_storage_breakdown(Photo.objects.filter(library__in=[album, other]))
        self.assertEqual((st["all"]["total_kb"], st["photo"]["overhead_kb"], st["video"]["overhead_kb"]),
                         (bd["all"]["tot"], bd["photo"]["overhead"], bd["video"]["overhead"]))

    def test_stats_on_feb_29(self):
        leap_day = datetime.datetime(2024, 2, 29, 12, tzinfo=datetime.timezone.utc)
        self.client.force_login(self.user)
        with mock.patch("django.utils.timezone.now", return_value=leap_day):
            r = self.client.get("/api/v3/photos/stats")
        self.assertEqual(r.status_code, 200)  # "day is out of range for month" before

    def test_album_and_library_totals_leave_out_hidden_photos_and_do_not_multiply_by_members(self):
        p0, p1, p2 = self.photos
        Photo.objects.filter(id__in=[p0.id, p1.id]).update(size_total_kb=100)
        Photo.objects.filter(id=p2.id).update(size_total_kb=100, hidden=True)
        sa = Album.objects.create(owner=self.user, name="Trip")
        for p in self.photos:
            AlbumPhoto.objects.create(album=sa, photo=p)
        for u in (self.user, self.stranger):
            AlbumMember.objects.create(album=sa, user=u, role="owner" if u == self.user else 2)
        self.client.force_login(self.user)
        a = self.client.get("/api/v3/photos/albums").json()[0]
        self.assertEqual((a["count"], a["size_kb"]), (2, 200))
        self.assertEqual(self.client.get("/api/v3/photos/libraries").json()[0]["count"], 2)
        self.client.post("/api/v3/photos/hidden-mode", {"show": True}, content_type="application/json")
        a = self.client.get("/api/v3/photos/albums").json()[0]
        self.assertEqual((a["count"], a["size_kb"]), (3, 300))

    def test_a_photo_before_the_day_start_counts_on_the_day_before(self):
        """1:30 am Saturday is Friday night, from the per-day view and from the live table (another time zone on
        the same clock, or midnight days)."""
        late = datetime.datetime(2019, 6, 15, 1, 30, tzinfo=ZoneInfo("America/Toronto"))
        Photo.objects.create(owner=self.user, library=self.photos[0].library, filepath="late.jpg", orientation=1, date_taken=late)
        refresh_photo_matviews()
        self.client.force_login(self.user)
        fri, sat = "2019-06-14", "2019-06-15"
        for zone, prefs, day in (("Canada/Eastern", {}, fri), ("America/New_York", {}, fri),
                                 ("Canada/Eastern", {"day_starts_at": "00:00:00"}, sat)):
            self.user.time_zone, self.user.preferences = zone, prefs
            self.user.save(update_fields=["time_zone", "preferences"])
            with self.subTest(zone=zone, prefs=prefs):
                self.assertEqual(self.client.get("/api/v3/photos/counts", {"start": fri, "end": sat}).json(), {day: 1})
                days = self.client.get("/api/v3/photos/days", {"start": fri, "end": sat}).json()
                self.assertEqual({d: v["photos"] for d, v in days.items()}, {day: 1})

    def test_per_day_view_only_for_the_zone_and_day_start_it_was_built_with(self):
        """Canada/Eastern, its link America/Toronto (and other names for the same zone) and a blank or unknown zone
        (the server's) read the per-day view; another zone or day start reads the live table, and gets its own days."""
        from types import SimpleNamespace

        from apps.photos.api_common import daily
        uses_view = lambda: daily(SimpleNamespace(user=self.user)) is not None  # noqa: E731
        for zone, prefs, expected in (("Canada/Eastern", {}, True), ("America/Toronto", {}, True), ("", {}, True),
                                      ("Not/AZone", {}, True), ("America/Vancouver", {}, False),
                                      ("Europe/London", {}, False), ("America/Toronto", {"day_starts_at": "04:00:00"}, False)):
            self.user.time_zone, self.user.preferences = zone, prefs
            with self.subTest(zone=zone, prefs=prefs):
                self.assertEqual(uses_view(), expected)
        morning = datetime.datetime(2019, 6, 15, 7, tzinfo=ZoneInfo("America/Toronto"))  # 4 am in Vancouver
        Photo.objects.create(owner=self.user, library=self.photos[0].library, filepath="am.jpg", orientation=1, date_taken=morning)
        refresh_photo_matviews()
        self.client.force_login(self.user)
        for zone, day in (("America/Toronto", "2019-06-15"), ("America/Vancouver", "2019-06-14")):
            self.user.time_zone, self.user.preferences = zone, {}
            self.user.save(update_fields=["time_zone", "preferences"])
            with self.subTest(zone=zone):
                got = self.client.get("/api/v3/photos/counts", {"start": "2019-06-14", "end": "2019-06-15"}).json()
                self.assertEqual(got, {day: 1})

    def test_points_days_and_album_size(self):
        p = self.photos[0]
        Photo.objects.filter(id=p.id).update(latitude=43.47, longitude=-80.54, size_total_kb=500, size_kb=400)
        refresh_photo_matviews()
        self.client.force_login(self.user)
        pts = self.client.get("/api/v3/photos/points", {"south": 43, "west": -81, "north": 44, "east": -80}).json()
        self.assertEqual([(round(x["lat"], 2), x["count"]) for x in pts], [(43.47, 1)])
        self.assertEqual(self.client.get("/api/v3/photos/points", {"south": 0, "west": 0, "north": 1, "east": 1}).json(), [])
        day = preferences.local_day(self.user, p.date_taken, timezone.get_current_timezone()).isoformat()
        days = self.client.get("/api/v3/photos/days", {"start": day, "end": day}).json()
        self.assertEqual(days[day]["size_kb"] >= 500, True)
        # A page of old photos can span decades: its days still have their totals.
        long = self.client.get("/api/v3/photos/days", {"start": "1950-01-01", "end": day}).json()
        self.assertEqual(long[day], days[day])
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get("/api/v3/photos/points", {"south": 43, "west": -81, "north": 44, "east": -80}).json(), [])

    def test_heatmap_points_leave_out_plane_photos_from_2000m(self):
        album = self.photos[0].library
        base = timezone.now()
        for i, alt in enumerate((1500, 1999, 2000, 9000)):
            Photo.objects.create(owner=self.user, library=album, filepath=f"alt{i}.jpg", orientation=1, date_taken=base,
                                 latitude=10 + i, longitude=10, altitude=alt)
        refresh_photo_matviews()
        self.client.force_login(self.user)
        pts = self.client.get("/api/v3/photos/points", {"south": 0, "west": 0, "north": 20, "east": 20}).json()
        self.assertEqual(sorted(round(p["lat"]) for p in pts), [10, 11])  # 1500 m and 1999 m stay

    def test_cached_summary_follows_new_photos_and_on_this_day_uses_the_rollup(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/api/v3/photos/summary").json()["photos"], 3)
        today = preferences.today(self.user, timezone.get_current_timezone())
        then = today.replace(year=today.year - (4 if (today.month, today.day) == (2, 29) else 1))
        old = Photo.objects.create(owner=self.user, library=self.photos[0].library, filepath="old.jpg", orientation=1,
                                   date_taken=timezone.make_aware(datetime.datetime.combine(then, datetime.time(12))))
        refresh_photo_matviews()
        self.assertEqual(self.client.get("/api/v3/photos/summary").json()["photos"], 4)  # cache invalidated
        otd = self.client.get("/api/v3/photos/on-this-day").json()
        self.assertEqual([(g["year"], [p["id"] for p in g["items"]]) for g in otd], [(then.year, [str(old.id)])])

    def test_other_users_cannot_see_the_library(self):
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(f"/api/v3/photos/{self.photos[0].id}").status_code, 404)
        self.assertEqual(self.client.get("/api/v3/photos/summary").json()["photos"], 0)
