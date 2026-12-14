"""Calendar kinds: synced events take only the fields a sync never writes, subscribed calendars are read-only exact
copies of their source (any kind), generated calendars list computed events by id only. HTTP is mocked."""

import datetime as dt
import importlib
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from nilaya.users.models import ComptechUser

from apps.calendar import generators
from apps.calendar.generators import Occurrence
from apps.calendar.models import Calendar, Event, EventReminder, Subscriber
from apps.calendar.sync import sync_ical
from .test_sync import WINDOW, response

DATA = Path(__file__).resolve().parent / "testdata"
TZ = ZoneInfo("America/Toronto")
API = "/api/v2/calendar"
NOV = {"start": "2026-11-01T00:00:00-04:00", "end": "2026-12-01T00:00:00-05:00"}


class Weekdays:
    """A provider for the tests (none is built in): every weekday from spec["first"], all day, named spec["name"]."""

    def clean(self, spec):
        if not spec.get("name"):
            raise ValueError("Give a name")
        return {"name": str(spec["name"]), "first": str(dt.date.fromisoformat(spec["first"]))}

    def generate(self, spec, first, last, tz):
        day = max(first, dt.date.fromisoformat(spec["first"]))
        while day <= last:
            if day.isoweekday() <= 5:
                yield Occurrence(uid=str(day), name=spec["name"], start=day)
            day += dt.timedelta(days=1)


TEST_PROVIDERS = {"weekdays": {"path": "apps.calendar.tests.test_kinds.Weekdays", "label": "Weekdays", "example": {}}}


class KindTests(TestCase):
    def setUp(self):
        self.user = ComptechUser.objects.create_user("kin", password="pw", timezone="America/Toronto")
        self.client.force_login(self.user)
        guard = mock.patch("apps.calendar.sync._check_host")  # test hosts like "x" don't resolve
        guard.start()
        self.addCleanup(guard.stop)

    def calendar(self, **fields):
        c = Calendar.objects.create(name=fields.pop("name", "Cal"), owner=self.user, time_zone="America/Toronto", **fields)
        Subscriber.objects.create(calendar=c, user=self.user, subscribe_type=0)
        return c

    def sync(self, cal, name="feed.ics"):
        with mock.patch("apps.calendar.sync.requests.get", return_value=response((DATA / name).read_bytes())):
            self.assertTrue(sync_ical(cal, *WINDOW))

    def call(self, method, path, body=None, **query):
        url = f"{API}{path}" + (f"?{'&'.join(f'{k}={v}' for k, v in query.items())}" if query else "")
        return getattr(self.client, method)(url, body, content_type="application/json")

    def test_a_synced_event_takes_only_what_a_sync_never_writes(self):
        cal = self.calendar(calendar_type=1, calendar_url="https://x/f.ics")
        self.sync(cal)
        mine = Event.objects.create(calendar=cal, name="Mine", startdate=dt.datetime(2026, 11, 6, 9, tzinfo=TZ))
        dentist = Event.objects.get(sync_id="single-1@example.org")
        listed = {e["name"]: e["access"] for e in self.client.get(f"{API}/events", NOV).json()}
        self.assertEqual((listed["Dentist"], listed["Mine"]), ("limited", "full"))
        path = f"/events/{dentist.id}"
        self.assertEqual(self.call("patch", path, {"name": "Renamed"}).status_code, 403)
        self.assertEqual(self.call("patch", path, {"start": "2026-11-05T12:00:00-05:00"}).status_code, 403)  # no drag
        self.assertEqual(self.call("delete", path).status_code, 403)
        r = self.call("patch", path, {"colour": "#AA0000", "tags": ["teeth"], "reminders": [30], "calendar_id": cal.id})
        self.assertEqual(r.status_code, 200, r.content)
        dentist.refresh_from_db()
        self.assertEqual((dentist.colour, dentist.tags, dentist.name), ("#aa0000", ["teeth"], "Dentist"))
        self.assertTrue(EventReminder.objects.filter(event=dentist, minutes_before=30).exists())
        self.assertEqual(self.call("post", f"{path}/attendees", {"name": "Dr. Who"}).status_code, 201)
        copy = self.call("post", f"{path}/duplicate").json()
        self.assertEqual((copy["access"], copy["name"]), ("full", "Dentist"))  # a copy is your own
        self.sync(cal)  # the next sync keeps what was changed here
        dentist.refresh_from_db()
        self.assertEqual((dentist.colour, dentist.tags), ("#aa0000", ["teeth"]))
        self.assertEqual(self.call("patch", f"/events/{mine.id}", {"name": "Still mine"}).status_code, 200)
        # A synced series changes as a whole (its occurrences come from the source), or where the source changed one.
        series = Event.objects.get(sync_id="weekly-1@example.org")
        occ = f"/events/{series.id}:2026-11-03T14:00:00Z"
        self.assertEqual(self.call("patch", occ, {"colour": "#00aa00"}).status_code, 403)
        self.assertEqual(self.call("patch", occ, {"colour": "#00aa00"}, scope="following").status_code, 403)
        self.assertEqual(self.call("patch", occ, {"colour": "#00aa00"}, scope="all").status_code, 200)
        moved = Event.objects.get(sync_id="weekly-1@example.org|2026-11-17T14:00:00Z")
        self.assertEqual(moved.colour, "#00aa00")  # reached the source's changed occurrence too
        self.assertEqual(self.call("patch", f"/events/{moved.id}", {"icon": "star"}).status_code, 200)
        # Disconnected, nothing overwrites them: they're fully yours.
        self.call("patch", f"/calendars/{cal.id}", {"calendar_type": 0})
        self.assertEqual(self.call("patch", path, {"name": "Renamed"}).status_code, 200)

    @override_settings(ONLINE_MODE=True)
    def test_a_subscribed_calendar_is_a_read_only_copy_of_its_whole_feed(self):
        made = self.call("post", "/calendars", {"name": "Uni", "kind": "subscribed", "calendar_url": "webcal://x/f.ics",
                                                "auto_sync": True}).json()
        self.assertEqual((made["kind"], made["calendar_type"], made["synced"]), ("subscribed", 1, True))
        cal = Calendar.objects.get(id=made["id"])
        own = self.calendar(name="Own")
        with mock.patch("apps.calendar.sync.requests.get", side_effect=lambda *a, **k: response((DATA / "feed.ics").read_bytes())):
            self.assertEqual(self.call("post", f"/calendars/{cal.id}/sync").json()["ok"], True)
            self.assertEqual(self.call("post", f"/calendars/{cal.id}/sync", {"start": "2026-11-01", "end": "2026-12-01"})
                             .status_code, 400)  # no window: the whole feed
        self.assertTrue(Event.objects.filter(calendar=cal, sync_id="bday-1@example.org").exists())  # 2027: outside any window
        dentist = Event.objects.get(calendar=cal, sync_id="single-1@example.org")
        self.assertEqual(self.client.get(f"{API}/events", NOV).json()[0]["access"], "none")
        new = {"calendar_id": cal.id, "name": "x", "start": "2026-11-05T09:00:00-05:00"}
        self.assertEqual(self.call("post", "/events", new).status_code, 403)
        self.assertEqual(self.call("patch", f"/events/{dentist.id}", {"colour": "#aa0000"}).status_code, 403)
        self.assertEqual(self.call("delete", f"/events/{dentist.id}").status_code, 403)
        self.assertEqual(self.call("post", f"/events/{dentist.id}/duplicate").status_code, 403)
        mine = self.call("post", "/events", {**new, "calendar_id": own.id}).json()
        self.assertEqual(self.call("patch", f"/events/{mine['id']}", {"calendar_id": cal.id}).status_code, 403)
        self.assertEqual(self.call("patch", f"/calendars/{cal.id}", {"calendar_type": 0}).status_code, 400)
        self.assertEqual(self.call("patch", f"/calendars/{cal.id}", {"name": "Uni (fall)"}).status_code, 200)
        self.sync(cal, "feed_later.ics")  # the dentist left the feed: an exact copy drops it
        self.assertFalse(Event.objects.filter(pk=dentist.pk).exists())
        r = self.call("patch", f"/calendars/{cal.id}", {"kind": "own"})  # make it your own: events stay, still synced
        self.assertEqual((r.status_code, r.json()["kind"]), (200, "own"))
        listed = self.client.get(f"{API}/events", {"start": "2027-03-01T00:00:00-05:00", "end": "2027-04-01T00:00:00-04:00"})
        self.assertEqual([e["access"] for e in listed.json()], ["limited"])

    @override_settings(ONLINE_MODE=True)
    def test_a_subscription_can_follow_any_online_source(self):
        made = self.call("post", "/calendars", {"name": "Holidays", "kind": "subscribed", "calendar_type": 2,
                                                "calendar_url": "a@b"})
        self.assertEqual(made.status_code, 201, made.content)
        self.assertEqual((made.json()["kind"], made.json()["calendar_type"]), ("subscribed", 2))
        cal = Calendar.objects.get(id=made.json()["id"])
        gone = Event.objects.create(calendar=cal, name="Gone", sync_id="gone",
                                    startdate=dt.datetime(2026, 11, 2, 9, tzinfo=TZ))
        body = (DATA / "google_events.json").read_text()
        with mock.patch("apps.calendar.sync.requests.get", return_value=response(body)) as get:
            self.assertEqual(self.call("post", f"/calendars/{cal.id}/sync").json()["ok"], True)
        self.assertNotIn("timeMin", get.call_args.kwargs["params"])  # all of it, no window
        self.assertTrue(Event.objects.filter(calendar=cal, sync_id="g1").exists())
        self.assertFalse(Event.objects.filter(pk=gone.pk).exists())  # an exact copy: what left the source goes
        self.assertEqual(self.call("patch", f"/calendars/{cal.id}", {"calendar_type": 1, "calendar_url": "https://x/f.ics"})
                         .status_code, 200)  # another kind of source
        self.assertEqual(self.call("patch", f"/calendars/{cal.id}", {"calendar_type": 0}).status_code, 400)

        wcms = self.calendar(name="Campus", calendar_type=50, calendar_url="site", kind="subscribed")
        Event.objects.create(calendar=wcms, name="Gone", sync_id="old", startdate=dt.datetime(2026, 11, 2, 9, tzinfo=TZ))
        feed = [{"uniqueKey": "new", "title": "Open house", "content": "", "eventStartDate": "2026-11-10T10:00:00",
                 "eventEndDate": "2026-11-10T12:00:00"}]
        with mock.patch("apps.calendar.sync.requests.get", return_value=mock.Mock(json=lambda: feed)):
            self.assertEqual(self.call("post", f"/calendars/{wcms.id}/sync").json()["ok"], True)
        self.assertEqual(list(Event.objects.filter(calendar=wcms).values_list("sync_id", flat=True)), ["new"])

    def test_generated_calendars_are_listed_by_id_and_never_stored(self):
        self.assertEqual(self.client.get(f"{API}/kinds").json()["providers"], [])  # none built in
        with mock.patch.dict(generators.CONFIG["providers"], TEST_PROVIDERS):
            self.generated_calendars()

    def generated_calendars(self):
        spec = {"first": "2026-11-03", "name": "School"}
        self.assertEqual(self.call("post", "/calendars", {"name": "R", "kind": "generated"}).status_code, 400)
        bad = {"name": "R", "kind": "generated", "generator": {"provider": "weekdays", "spec": {**spec, "name": ""}}}
        self.assertEqual(self.call("post", "/calendars", bad).status_code, 400)
        r = self.call("post", "/calendars", {"name": "School days", "kind": "generated", "time_zone": "America/Toronto",
                                             "generator": {"provider": "weekdays", "spec": spec}})
        self.assertEqual(r.status_code, 201, r.content)
        gen = r.json()
        self.assertEqual((gen["generator"]["label"], gen["generator"]["slow"]), ("Weekdays", False))
        self.calendar(name="Own")
        self.assertEqual([c["name"] for c in self.client.get(f"{API}/calendars").json()], ["Own"])
        self.assertEqual([c["name"] for c in self.client.get(f"{API}/calendars?generated=true").json()], ["School days"])
        self.assertEqual(self.client.get(f"{API}/events", NOV).json(), [])  # never in the default list
        week = {"start": "2026-11-02T00:00:00-05:00", "end": "2026-11-09T00:00:00-05:00"}
        with mock.patch.object(Weekdays, "generate", wraps=Weekdays().generate) as made:
            days = self.client.get(f"{API}/events", {**week, "calendar": gen["id"]}).json()
            self.client.get(f"{API}/events", {**week, "calendar": gen["id"]})
        made.assert_called_once()  # the second came from the cache
        self.assertEqual([(d["start_date"], d["name"], d["access"]) for d in days],
                         [(f"2026-11-0{d}", "School", "none") for d in (3, 4, 5, 6)])  # from the 3rd, weekdays
        one = self.client.get(f"{API}/events/{days[1]['id']}")
        self.assertEqual((one.status_code, one.json()["start_date"]), (200, "2026-11-04"))
        self.assertEqual(self.call("patch", f"/events/{days[1]['id']}", {"colour": "#aa0000"}).status_code, 403)
        self.assertEqual(self.call("delete", f"/events/{days[1]['id']}").status_code, 403)
        new = {"calendar_id": gen["id"], "name": "x", "start": "2026-11-05T09:00:00-05:00"}
        self.assertEqual(self.call("post", "/events", new).status_code, 403)
        self.assertFalse(Event.objects.exists())
        kinds = self.client.get(f"{API}/kinds").json()
        self.assertIn("colour", kinds["synced_editable"])
        self.assertEqual(kinds["providers"][0]["key"], "weekdays")

    def test_migration_turns_only_pure_copies_into_subscriptions(self):
        mig = importlib.import_module("apps.calendar.migrations.0041_calendar_kinds")
        pure = self.calendar(calendar_type=1, calendar_url="https://x/f.ics", auto_sync=True)
        touched = self.calendar(calendar_type=1, calendar_url="https://x/f.ics", auto_sync=True)
        added = self.calendar(calendar_type=1, calendar_url="https://x/f.ics", auto_sync=True)
        for cal in (pure, touched, added):
            self.sync(cal)
        Event.objects.filter(calendar=touched, sync_id="single-1@example.org").update(tags=["mine"])
        Event.objects.create(calendar=added, name="Mine", startdate=dt.datetime(2026, 11, 6, 9, tzinfo=TZ))
        self.assertEqual(mig.why_own(pure, Event), "")
        self.assertIn("own", mig.why_own(touched, Event))
        self.assertIn("own", mig.why_own(added, Event))
        Calendar.objects.filter(pk=pure.pk).update(auto_sync=False)
        pure.refresh_from_db()
        self.assertIn("import", mig.why_own(pure, Event))
        google = self.calendar(calendar_type=2, calendar_url="a@b", auto_sync=True)  # any kind of source
        Event.objects.create(calendar=google, name="Holiday", sync_id="g1", startdate=dt.datetime(2026, 12, 25, tzinfo=TZ))
        self.assertEqual(mig.why_own(google, Event), "")
