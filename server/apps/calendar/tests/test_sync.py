"""ICS and Google import keep repeating events as series (RRULE/EXDATE), changed occurrences as
overrides, cancelled occurrences as EXDATEs, and mark events that left the feed. HTTP is mocked."""

import datetime as dt
import io
import json
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from nilaya import netguard

from nilaya.users.models import User

from apps.calendar.models import Calendar, Event, Subscriber
from apps.calendar.sync import sync_google, sync_ical

DATA = Path(__file__).resolve().parent / "testdata"
TZ = ZoneInfo("America/Toronto")
WINDOW = ("2026-10-01T00:00:00-04:00", "2027-06-01T00:00:00-04:00")


def response(body, status=200, headers=None):
    data = body if isinstance(body, bytes) else body.encode()
    r = mock.Mock(status_code=status, headers=headers or {}, content=data)
    stream = io.BytesIO(data)
    r.raw.read = lambda n, decode_content=True: stream.read(n)  # feeds are streamed and read capped
    r.json.return_value = json.loads(body) if isinstance(body, str) and body.startswith("{") else None
    r.raise_for_status.return_value = None
    return r


class SyncTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("syn", password="pw")
        self.cal = Calendar.objects.create(name="Feed", owner=self.user, calendar_type=1, calendar_url="https://x/f.ics")
        Subscriber.objects.create(calendar=self.cal, user=self.user, subscribe_type=0)
        self.client.force_login(self.user)
        self.guard = mock.patch("nilaya.netguard.resolve")  # test hosts like "x" don't resolve
        self.guard.start()
        self.addCleanup(self.guard.stop)

    def local(self, start, end):
        r = self.client.get("/api/v3/calendar/events", {"start": start.isoformat(), "end": end.isoformat()})
        self.assertEqual(r.status_code, 200, r.content)
        return [(e["name"], dt.datetime.fromisoformat(e["start"]).astimezone(TZ).strftime("%m-%d %H:%M"))
                for e in r.json()]

    def ics(self, name, **headers):
        with mock.patch("apps.calendar.sync.requests.get", return_value=response((DATA / name).read_bytes(), headers=headers)) as g:
            self.assertTrue(sync_ical(self.cal, *WINDOW, conditional=True))
        self.assertEqual(self.cal.last_ingest["skipped"], 0)
        return g

    def test_ics_series_exdate_override_cancelled_yearly_and_removal(self):
        self.ics("feed.ics", ETag='"v1"')
        series = Event.objects.get(sync_id="weekly-1@example.org")
        self.assertEqual((series.rrule, series.time_zone), ("FREQ=WEEKLY;UNTIL=20261215T140000Z", "America/Toronto"))
        self.assertEqual(series.exdates, ["2026-11-10T14:00:00Z", "2026-11-24T14:00:00Z"])  # EXDATE + cancelled one
        self.assertEqual(Event.objects.get(sync_id="weekly-1@example.org|2026-11-17T14:00:00Z").recurrence_parent, series)
        nov = self.local(dt.datetime(2026, 10, 26, tzinfo=TZ), dt.datetime(2026, 12, 1, tzinfo=TZ))
        self.assertEqual(nov, [("Standup", "10-27 09:00"), ("Standup", "11-03 09:00"),  # 9:00 on both sides of DST
                               ("Dentist", "11-05 10:00"), ("Standup (moved)", "11-17 11:00")])
        bday = self.client.get("/api/v3/calendar/events", {"start": "2027-03-01T00:00:00-05:00",
                                                           "end": "2027-04-01T00:00:00-04:00"}).json()
        self.assertEqual([(b["name"], b["start_date"], b["transparency"]) for b in bday],
                         [("Sam's birthday", "2027-03-15", "free")])
        self.assertEqual(self.cal.sync_etag, '"v1"')

        # later: the dentist was deleted at the source and the move was undone
        g = self.ics("feed_later.ics")
        self.assertEqual(g.call_args.kwargs["headers"], {"If-None-Match": '"v1"'})
        dentist = Event.objects.get(sync_id="single-1@example.org")
        self.assertEqual(dentist.status, "cancelled")  # kept, hidden
        self.assertIn("removed_from_source", dentist.custom_info)
        nov = self.local(dt.datetime(2026, 11, 15, tzinfo=TZ), dt.datetime(2026, 12, 1, tzinfo=TZ))
        self.assertEqual(nov, [("Standup", "11-17 09:00")])
        self.assertEqual(Event.objects.filter(calendar=self.cal).count(), 3)  # series, birthday, dentist (no duplicates)

    def test_resyncing_an_unchanged_feed_writes_nothing(self):
        self.ics("feed.ics")
        stamps = dict(Event.objects.filter(calendar=self.cal).values_list("id", "updated_on"))
        self.ics("feed.ics")  # e.g. a feed without ETags: same content again
        self.assertEqual(dict(Event.objects.filter(calendar=self.cal).values_list("id", "updated_on")), stamps)

    @override_settings(ONLINE_MODE=True)
    def test_create_from_a_webcal_link_preview_and_sync_a_chosen_range(self):
        feed = (DATA / "feed.ics").read_bytes()
        stream = lambda *a, **k: response(feed)
        with mock.patch("apps.calendar.sync.requests.get", side_effect=stream) as g:
            pv = self.client.post("/api/v3/calendar/preview-source", {"url": "webcal://x/f.ics"}, content_type="application/json")
        self.assertEqual(pv.status_code, 200, pv.content)
        self.assertEqual(g.call_args.args[0], "https://x/f.ics")  # webcal is fetched over https
        self.assertEqual((pv.json()["series"], pv.json()["events"] >= 2), (2, True))
        bad = self.client.post("/api/v3/calendar/calendars", {"name": "X", "calendar_type": 1, "calendar_url": "ftp://x"},
                               content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        cal = self.client.post("/api/v3/calendar/calendars", {"name": "Uni", "calendar_type": 1, "calendar_url": "webcal://x/f.ics",
                                                              "auto_sync": True}, content_type="application/json").json()
        with mock.patch("apps.calendar.sync.requests.get", side_effect=stream) as g:
            r = self.client.post(f"/api/v3/calendar/calendars/{cal['id']}/sync",
                                 {"start": "2026-11-01", "end": "2026-12-01", "token": "tok"}, content_type="application/json")
            self.assertEqual((r.status_code, r.json()["ok"]), (200, True))
            r = self.client.post(f"/api/v3/calendar/calendars/{cal['id']}/sync")  # no body: its own window
            self.assertEqual(r.status_code, 200)
        self.assertEqual(g.call_args.args[0], "https://x/f.ics")
        self.assertTrue(Event.objects.filter(calendar_id=cal["id"], sync_id="single-1@example.org").exists())
        self.assertEqual(self.client.post(f"/api/v3/calendar/calendars/{cal['id']}/sync", {"start": "2026-12-01", "end": "2026-11-01"},
                                          content_type="application/json").status_code, 400)

    @override_settings(ONLINE_MODE=True)
    def test_preview_brings_the_feeds_colour_in_as_hex(self):
        for line, colour in (("X-APPLE-CALENDAR-COLOR:#FF8800FF", "#ff8800"), ("COLOR:DarkOrange", "#ff8c00"),
                             ("COLOR:not-a-colour", None), ("", None)):
            feed = "\r\n".join(x for x in ("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//T//EN", line, "END:VCALENDAR") if x)
            with mock.patch("apps.calendar.sync.requests.get", return_value=response(feed)):
                pv = self.client.post("/api/v3/calendar/preview-source", {"url": "https://x/f.ics"},
                                      content_type="application/json")
            self.assertEqual(pv.json()["colour"], colour, line)

    def test_feed_links_cannot_point_at_this_server(self):
        self.guard.stop()
        from apps.calendar.sync import BlockedSource, fetch_feed
        for url in ("http://127.0.0.1:8000/admin/", "http://[::1]/", "http://169.254.169.254/latest/", "ftp://example.org/"):
            with self.assertRaises(BlockedSource, msg=url), mock.patch("apps.calendar.sync.requests.get") as get:
                fetch_feed(url)
            get.assert_not_called()
        netguard.resolve("http://192.168.1.20/cal.ics")  # the LAN is allowed (e.g. Nextcloud)

    def test_ics_not_modified_skips_the_import(self):
        with mock.patch("apps.calendar.sync.requests.get", return_value=response(b"", status=304)):
            self.assertEqual(sync_ical(self.cal, *WINDOW, conditional=True), "not_modified")
        self.assertFalse(Event.objects.exists())

    def test_google_recurring_master_exceptions_and_cancellations(self):
        self.cal.calendar_type = 2
        body = (DATA / "google_events.json").read_text()
        Event.objects.create(calendar=self.cal, name="Old", sync_id="g3", startdate=dt.datetime(2026, 11, 2, 9, tzinfo=TZ),
                             enddate=dt.datetime(2026, 11, 2, 10, tzinfo=TZ))
        with mock.patch("apps.calendar.sync.requests.get", return_value=response(body)) as g:
            self.assertTrue(sync_google(self.cal, *WINDOW, None))
        self.assertEqual(g.call_args.kwargs["params"]["singleEvents"], "false")
        gym = Event.objects.get(sync_id="g1")
        self.assertEqual((gym.rrule, gym.time_zone), ("FREQ=WEEKLY;BYDAY=TU;UNTIL=20261231T235959Z", "America/Toronto"))
        self.assertEqual(Event.objects.get(sync_id="g3").status, "cancelled")
        nov = self.local(dt.datetime(2026, 10, 26, tzinfo=TZ), dt.datetime(2026, 12, 1, tzinfo=TZ))
        self.assertEqual(nov, [("Gym", "10-27 18:00"), ("Gym", "11-03 18:00"), ("Gym (late)", "11-17 20:00")])
        xmas = self.client.get("/api/v3/calendar/events", {"start": "2026-12-25T00:00:00-05:00",
                                                           "end": "2026-12-26T00:00:00-05:00"}).json()
        self.assertEqual([(x["name"], x["kind"], x["start_date"], x["transparency"]) for x in xmas],
                         [("Holiday", "all_day", "2026-12-25", "free")])

    def test_a_uid_listed_twice_does_not_drop_the_rest_of_the_feed(self):
        ics = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0"] + [
            f"BEGIN:VEVENT\r\nUID:{uid}\r\nSUMMARY:{name}\r\nDTSTART:2026110{day}T150000Z\r\nDTEND:2026110{day}T160000Z\r\nEND:VEVENT"
            for uid, name, day in (("dup@x", "First", 2), ("dup@x", "Second", 3), ("other@x", "Other", 4))] + ["END:VCALENDAR", ""])
        with mock.patch("apps.calendar.sync.requests.get", return_value=response(ics)):
            self.assertTrue(sync_ical(self.cal, *WINDOW))
        self.assertEqual(sorted(Event.objects.filter(calendar=self.cal).values_list("sync_id", "name")),
                         [("dup@x", "Second"), ("other@x", "Other")])


class FeedSafetyTests(TestCase):
    def setUp(self):
        user = User.objects.create_user("saf", password="pw")
        self.cal = Calendar.objects.create(name="Feed", owner=user, calendar_type=1, calendar_url="https://x/f.ics")

    def test_this_hosts_lan_address_is_blocked_and_big_feeds_are_cut_off(self):
        import ipaddress
        from apps.calendar import sync
        own = ipaddress.ip_address("192.168.1.5")
        with mock.patch("nilaya.netguard._is_own_address", side_effect=lambda ip: ip == own):
            with self.assertRaises(sync.BlockedSource):
                sync.fetch_feed("http://192.168.1.5:8000/")
            netguard.resolve("http://192.168.1.20/cal.ics")  # the rest of the LAN is fine
        feed = (DATA / "feed.ics").read_bytes()
        with mock.patch("nilaya.netguard.resolve"), mock.patch("apps.calendar.sync.FEED_MAX_BYTES", len(feed) - 1), \
                mock.patch("apps.calendar.sync.requests.get", return_value=response(feed)):
            self.assertFalse(sync_ical(self.cal, *WINDOW))
        self.assertFalse(Event.objects.exists())

    def test_a_running_sync_blocks_a_second_one(self):
        from apps.calendar.sync import cache_lock, sync_calendar
        with cache_lock(f"calendar:sync:{self.cal.pk}"):
            self.assertEqual(sync_calendar(self.cal), "busy")

    def test_a_lock_is_released_only_by_its_owner(self):
        from django.core.cache import cache
        from apps.calendar.sync import cache_lock
        with cache_lock("calendar:sync:test") as got:
            self.assertTrue(got)
            cache.set("calendar:sync:test", "someone else's", 60)  # ours expired and another run took it
        self.assertEqual(cache.get("calendar:sync:test"), "someone else's")
        cache.delete("calendar:sync:test")

    def test_a_trickling_feed_is_cut_off_at_the_deadline(self):
        from apps.calendar import sync
        clock = iter(range(0, 1000, 25))  # every read takes 25 "seconds"
        r = mock.Mock(status_code=200, headers={}, raise_for_status=lambda: None)
        r.raw.read = lambda n, decode_content=True: b"BEGIN:VCALENDAR\r\n"
        with mock.patch("nilaya.netguard.resolve"), mock.patch("apps.calendar.sync.requests.get", return_value=r), \
                mock.patch("apps.calendar.sync.time.monotonic", side_effect=lambda: next(clock)):
            self.assertFalse(sync_ical(self.cal, *WINDOW))
        r.close.assert_called()

    @override_settings(ONLINE_MODE=True)
    def test_auto_sync_runs_one_task_per_calendar(self):
        from apps.calendar import tasks
        Calendar.objects.filter(id=self.cal.id).update(auto_sync=True)
        other = Calendar.objects.create(name="Other", owner=self.cal.owner, calendar_type=1, calendar_url="https://y/",
                                        auto_sync=True)
        with mock.patch.object(tasks.autosync_calendar, "delay") as delay:
            self.assertEqual(tasks.autosync_calendars(), 2)
        self.assertEqual(sorted(c.args[0] for c in delay.call_args_list), sorted([self.cal.id, other.id]))
        with mock.patch("apps.calendar.tasks.sync_calendar", return_value=False), \
                mock.patch("apps.calendar.tasks.notify") as notify:
            tasks.autosync_calendar(self.cal.id)
        notify.assert_called_once()

    def test_series_outside_the_window_are_not_cancelled_when_missing(self):
        from apps.calendar.sync import _ingest
        lo, hi = (dt.datetime.fromisoformat(x) for x in WINDOW)
        old = Event.objects.create(calendar=self.cal, name="Old term", sync_id="old", startdate=lo - dt.timedelta(days=200),
                                   enddate=lo - dt.timedelta(days=200, hours=-1), rrule="FREQ=WEEKLY;COUNT=5")
        live = Event.objects.create(calendar=self.cal, name="This term", sync_id="live", startdate=lo - dt.timedelta(days=7),
                                    enddate=lo - dt.timedelta(days=7, hours=-1), rrule="FREQ=WEEKLY")
        _ingest(self.cal, [], lo, hi)
        self.assertEqual(Event.objects.get(id=old.id).status, "confirmed")
        self.assertEqual(Event.objects.get(id=live.id).status, "cancelled")

    def test_windows_zone_names_map_to_iana(self):
        from apps.calendar.sync import _zone_name
        tz = mock.Mock(key=None, zone="AUS Eastern Standard Time")
        self.assertEqual(_zone_name(mock.Mock(tzinfo=tz)), "Australia/Sydney")
