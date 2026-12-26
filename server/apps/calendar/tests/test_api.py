"""Calendar API: roles, event validation, insights arithmetic, agenda merge."""

import datetime
from zoneinfo import ZoneInfo

from django.test import TestCase

from nilaya.users.models import User

from apps.calendar.models import Calendar, Category, Event, Member
from apps.tasks.models import Task

TZ = ZoneInfo("America/Toronto")


def at(day, hour, minute=0):
    return datetime.datetime(2026, 11, day, hour, minute).replace(tzinfo=TZ)


class CalendarApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("dee", password="pw", time_zone="America/Toronto")
        self.cal = Calendar.objects.create(name="Mine", owner=self.user, colour="#123456")
        Member.objects.create(calendar=self.cal, user=self.user, role="owner")
        shared_owner = User.objects.create_user("eve", password="pw")
        self.shared = Calendar.objects.create(name="Shared", owner=shared_owner)
        Member.objects.create(calendar=self.shared, user=self.user, role="viewer")
        self.client.force_login(self.user)

    def test_inactive_calendars_are_hidden_unless_asked_for(self):
        Event.objects.create(calendar=self.cal, name="Old plan", start_at=at(5, 9), end_at=at(5, 10))
        Calendar.objects.filter(id=self.cal.id).update(active=False)
        rng = {"start": at(1, 0).isoformat(), "end": at(30, 0).isoformat()}
        names = lambda **q: [e["name"] for e in self.client.get("/api/v3/calendar/events", {**rng, **q}).json()]
        self.assertEqual(names(), [])
        self.assertEqual(names(calendar=self.cal.id), ["Old plan"])
        self.assertEqual(names(include_inactive="true"), ["Old plan"])

    def test_only_the_owner_can_touch_admin_invites(self):
        from apps.calendar.models import Invite
        admin = User.objects.create_user("ada", password="pw")
        Member.objects.create(calendar=self.cal, user=admin, role="admin")
        inv = Invite.objects.create(calendar=self.cal, code="ADMCODE1", role="admin")
        self.client.force_login(admin)
        url = f"/api/v3/calendar/calendars/{self.cal.id}/invites/{inv.id}"
        self.assertEqual(self.client.patch(url, {"max_uses": None}, content_type="application/json").status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)

    def test_viewers_are_read_only_and_bad_ranges_rejected(self):
        body = {"calendar_id": self.shared.id, "name": "x", "start_at": at(5, 9).isoformat()}
        self.assertEqual(self.client.post("/api/v3/calendar/events", body, content_type="application/json").status_code, 403)
        body = {"calendar_id": self.cal.id, "name": "x", "start_at": at(5, 9).isoformat(), "end_at": at(5, 8).isoformat()}
        self.assertEqual(self.client.post("/api/v3/calendar/events", body, content_type="application/json").status_code, 400)

    def test_insights_split_hours_across_days_and_categories(self):
        Category.ensure_defaults(self.user.id)
        cat = lambda name: Category.objects.get(owner=self.user, name=name)  # noqa: E731
        Event.objects.create(calendar=self.cal, name="Late meeting", category=cat("Meeting"), start_at=at(4, 23),
                             end_at=at(5, 1))
        Event.objects.create(calendar=self.cal, name="Focus", category=cat("Focus Time"), start_at=at(5, 9),
                             end_at=at(5, 10, 30))
        Event.objects.create(calendar=self.cal, name="Essay", start_at=at(6, 23, 59))
        r = self.client.get("/api/v3/calendar/insights?period=week&date=2026-11-04").json()
        self.assertEqual(r["totals"]["hours"], 3.5)
        self.assertEqual(r["totals"]["deadlines"], 1)
        self.assertEqual((r["totals"]["meeting_hours"], r["totals"]["focus_hours"]), (2, 1.5))
        Category.objects.filter(owner=self.user, key="meeting").update(name="Standups")  # renamed: still meetings
        r = self.client.get("/api/v3/calendar/insights?period=week&date=2026-11-04").json()
        self.assertEqual(r["totals"]["meeting_hours"], 2)
        self.assertEqual(r["start"], "2026-11-01")  # weeks begin on Sunday by default (Settings › Preferences)
        wed, thu = r["per_day"][3], r["per_day"][4]
        self.assertEqual((wed["hours"], thu["hours"]), (1, 2.5))
        self.assertEqual(r["by_hour"][23], 1)
        self.user.preferences = {"week_start": 1}
        self.user.save()
        r = self.client.get("/api/v3/calendar/insights?period=week&date=2026-11-04").json()
        self.assertEqual((r["start"], r["end"], r["per_day"][2]["hours"]), ("2026-11-02", "2026-11-08", 1))

    def test_reminder_settings(self):
        url = "/api/v3/calendar/settings"
        self.assertEqual(self.client.get(url).json()["deadlines_to_tasks"], False)
        r = self.client.patch(url, {"event_minutes": 5, "deadlines_to_tasks": True}, content_type="application/json")
        self.assertEqual((r.json()["event_minutes"], r.json()["deadlines_to_tasks"]), (5, True))
        self.assertEqual(self.client.patch(url, {"event_minutes": -1}, content_type="application/json").status_code, 422)

    def test_a_week_across_the_dst_change_has_seven_days(self):
        sat = datetime.datetime(2026, 3, 14, 22).replace(tzinfo=TZ)  # the week of Mar 8 (clocks go forward) is 167 hours
        Event.objects.create(calendar=self.cal, name="Last", start_at=sat, end_at=sat + datetime.timedelta(hours=1))
        r = self.client.get("/api/v3/calendar/insights?period=week&date=2026-03-09").json()
        self.assertEqual((r["start"], len(r["per_day"]), r["per_day"][6]["hours"]), ("2026-03-08", 7, 1))

    def test_agenda_merges_events_and_tasks_and_flags_copied_deadlines(self):
        from django.utils import timezone
        soon = timezone.now() + datetime.timedelta(days=1)
        e = Event.objects.create(calendar=self.cal, name="Essay", start_at=soon)
        Task.objects.create(owner=self.user, title="Essay", due_at=soon, event_ref=str(e.id))
        kinds = {(i["kind"], i["has_task"]) for i in self.client.get("/api/v3/calendar/agenda?days=3").json()}
        self.assertEqual(kinds, {("deadline", True), ("task", False)})


class InsightsMergeTests(TestCase):
    def test_same_named_categories_from_different_owners_merge(self):
        me = User.objects.create_user("mia", password="pw", time_zone="America/Toronto")
        other = User.objects.create_user("ola", password="pw")
        mine = Calendar.objects.create(name="Mine", owner=me)
        family = Calendar.objects.create(name="Family", owner=other)
        Member.objects.create(calendar=mine, user=me, role="owner")
        Member.objects.create(calendar=family, user=me, role="viewer")
        my_meeting = Category.objects.create(owner=me, name="Meeting", colour="#123456")
        their_meeting = Category.objects.create(owner=other, name="meeting", colour="#abcdef")
        for cal, cat, day in ((mine, my_meeting, 4), (family, their_meeting, 5)):
            e = Event.objects.create(calendar=cal, name="Sync", start_at=at(day, 10), end_at=at(day, 11))
            e.category = cat
            e.save()
        self.client.force_login(me)
        rows = self.client.get("/api/v3/calendar/insights?period=week&date=2026-11-04").json()["by_category"]
        meeting = [r for r in rows if r["name"].lower() == "meeting"]
        self.assertEqual(len(meeting), 1)
        self.assertEqual((meeting[0]["hours"], meeting[0]["events"], meeting[0]["id"], meeting[0]["colour"]),
                         (2, 2, str(my_meeting.id), "#123456"))



class AvailabilityTests(TestCase):
    def test_availability_only_shows_calendars_shared_as_busy(self):
        me = User.objects.create_user("eli", password="pw")
        other = User.objects.create_user("fin", password="pw", time_zone="America/Toronto")
        shared = Calendar.objects.create(name="Work", owner=other)
        private = Calendar.objects.create(name="Private", owner=other)
        Member.objects.create(calendar=shared, user=other, role="owner", busy_detail="all")
        Member.objects.create(calendar=private, user=other, role="owner", busy_detail="none")
        Event.objects.create(calendar=shared, name="Standup", start_at=at(5, 9), end_at=at(5, 10))
        Event.objects.create(calendar=private, name="Doctor", start_at=at(5, 11), end_at=at(5, 12))
        Event.objects.create(calendar=shared, name="Conference", kind="all_day",  # all-day: not busy
                             start_at=at(5, 0), end_at=at(6, 0))
        self.client.force_login(me)
        busy = self.client.get("/api/v3/calendar/availability/fin?date=2026-11-05").json()["busy"]
        self.assertEqual(len(busy), 1)
        self.assertNotIn("name", busy[0])  # only times, never what the event is

    def test_availability_offers_only_the_owners_working_days_and_hours(self):
        User.objects.create_user("gwen", password="pw", time_zone="America/Toronto",
                                         preferences={"work_days": [2, 4], "work_start": "10:00:00", "work_end": "15:30:00"})
        get = lambda d: self.client.get(f"/api/v3/calendar/availability/gwen?date={d}").json()["working"]
        # Shares no calendar as busy: signed out, gwen is no one (like a username that doesn't exist), so the
        # endpoint can't be used to collect usernames and names; signed in, her hours stay private too.
        self.assertEqual(self.client.get("/api/v3/calendar/availability/gwen?date=2026-11-03").status_code, 404)
        self.assertEqual(self.client.get("/api/v3/calendar/availability/nobody?date=2026-11-03").status_code, 404)
        for name in ("gwen", "nobody"):  # one query either way: the response time doesn't tell them apart
            with self.assertNumQueries(1):
                self.client.get(f"/api/v3/calendar/availability/{name}?date=2026-11-03")
        self.client.force_login(User.objects.create_user("hana", password="pw"))
        self.assertIsNone(get("2026-11-03"))
        self.client.logout()
        cal = Calendar.objects.create(name="Work", owner=User.objects.get(username="gwen"))
        Member.objects.create(calendar=cal, user=cal.owner, role="owner", busy_detail="all")
        self.assertEqual(get("2026-11-03"), [{"start": "2026-11-03T10:00:00-05:00", "end": "2026-11-03T15:30:00-05:00"}])
        self.assertEqual(get("2026-11-02"), [])  # Monday isn't one of their days


class PrivateAndMovedSeriesTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("gus", password="pw", time_zone="America/Toronto")
        self.sub = User.objects.create_user("hal", password="pw", time_zone="America/Toronto")
        self.a = Calendar.objects.create(name="A", owner=self.owner)
        self.b = Calendar.objects.create(name="B", owner=self.owner)
        for c in (self.a, self.b):
            Member.objects.create(calendar=c, user=self.owner, role="owner")
        Member.objects.create(calendar=self.b, user=self.sub, role="viewer")

    def test_private_events_stay_masked_in_tasks_from_event(self):
        e = Event.objects.create(calendar=self.b, name="Doctor", start_at=at(20, 9), end_at=at(20, 10),
                                 visibility="private", created_by=self.owner)
        self.client.force_login(self.sub)
        self.assertEqual(self.client.post(f"/api/v3/tasks/from-event/{e.id}").status_code, 404)
        self.assertFalse(Task.objects.filter(owner=self.sub).exists())

    def test_moving_a_series_takes_its_changed_occurrences_along(self):
        self.client.force_login(self.owner)
        body = {"calendar_id": self.a.id, "name": "Class", "start_at": at(2, 9).isoformat(), "end_at": at(2, 10).isoformat(),
                "rrule": "FREQ=WEEKLY;COUNT=4"}
        series = self.client.post("/api/v3/calendar/events", body, content_type="application/json").json()
        occ = f"{series['id']}:{at(9, 9).astimezone(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
        r = self.client.patch(f"/api/v3/calendar/events/{occ}?scope=this", {"name": "Class (room 2)"},
                              content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        r = self.client.patch(f"/api/v3/calendar/events/{series['id']}?scope=all", {"calendar_id": self.b.id},
                              content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(set(Event.objects.values_list("calendar_id", flat=True)), {self.b.id})
        self.client.force_login(self.sub)  # subscribed to B only: used to be a KeyError (500)
        r = self.client.get("/api/v3/calendar/events", {"start": at(1, 0).isoformat(), "end": at(30, 0).isoformat()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([e["name"] for e in r.json()], ["Class", "Class (room 2)", "Class", "Class"])

    def test_moving_a_series_a_week_across_dst_keeps_its_exceptions(self):
        self.client.force_login(self.owner)
        local = lambda m, d: datetime.datetime(2026, m, d, 9).replace(tzinfo=TZ)
        key = lambda m, d: local(m, d).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        body = {"calendar_id": self.a.id, "name": "W", "start_at": local(10, 26).isoformat(),
                "end_at": (local(10, 26) + datetime.timedelta(hours=1)).isoformat(), "rrule": "FREQ=WEEKLY;COUNT=6"}
        sid = self.client.post("/api/v3/calendar/events", body, content_type="application/json").json()["id"]
        for d in (9, 16):  # consecutive overrides: moving by one period used to hit the unique constraint (500)
            self.client.patch(f"/api/v3/calendar/events/{sid}:{key(11, d)}?scope=this", {"name": f"W{d}"},
                              content_type="application/json")
        self.client.delete(f"/api/v3/calendar/events/{sid}:{key(11, 23)}?scope=this")
        r = self.client.patch(f"/api/v3/calendar/events/{sid}?scope=all",  # Oct 26 EDT -> Nov 2 EST: 169 hours
                              {"start_at": local(11, 2).isoformat(),
                               "end_at": (local(11, 2) + datetime.timedelta(hours=1)).isoformat()},
                              content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        r = self.client.get("/api/v3/calendar/events", {"start": at(1, 0).isoformat(), "end": local(12, 10).isoformat()})
        got = [(e["name"], datetime.datetime.fromisoformat(e["start_at"]).astimezone(TZ).strftime("%m-%d %H:%M"))
               for e in r.json()]
        self.assertEqual(got, [("W", "11-02 09:00"), ("W", "11-09 09:00"), ("W9", "11-16 09:00"), ("W16", "11-23 09:00"),
                               ("W", "12-07 09:00")])  # Nov 30 is the deleted one, moved along

    def test_occurrences_moved_outside_their_series_are_still_listed(self):
        from apps.calendar import service as svc
        s = Event.objects.create(calendar=self.a, name="W", start_at=at(2, 9), end_at=at(2, 10),
                                 rrule="FREQ=WEEKLY;COUNT=4")  # Nov 2, 9, 16, 23
        oct30 = datetime.datetime(2026, 10, 30, 9).replace(tzinfo=TZ)

        def move(day, to, name):
            o = svc.make_override(s, at(day, 9).astimezone(datetime.timezone.utc))
            o.name, o.start_at, o.end_at = name, to, to + datetime.timedelta(hours=1)
            o.save()
            return o

        late = move(23, at(27, 9), "After end")
        move(2, oct30, "Before start")
        names = lambda a, b, **kw: [e.name for e in svc.events_in_range([self.a.id], a, b, **kw)]
        self.assertEqual(names(at(25, 0), at(30, 0)), ["After end"])
        self.assertEqual(names(oct30 - datetime.timedelta(days=3), at(1, 0)), ["Before start"])
        self.assertEqual(names(oct30 - datetime.timedelta(days=3), at(30, 0)), ["Before start", "W", "W", "After end"])
        Event.objects.filter(id=late.id).update(status="cancelled")
        self.assertEqual(names(at(25, 0), at(30, 0)), [])
        self.assertEqual(names(at(25, 0), at(30, 0), include_cancelled=True), ["After end"])
        Event.objects.filter(id=s.id).update(status="cancelled")  # a cancelled series hides its moved ones too
        self.assertEqual(names(oct30 - datetime.timedelta(days=3), at(1, 0)), [])


class ReviewFixTests(TestCase):
    """One test per bug found in the phase-1 review (privacy and robustness)."""

    def setUp(self):
        self.owner = User.objects.create_user("ivy", password="pw", time_zone="America/Toronto")
        self.sub = User.objects.create_user("jon", password="pw", time_zone="America/Toronto")
        self.cal = Calendar.objects.create(name="Family", owner=self.owner, public=True)
        Member.objects.create(calendar=self.cal, user=self.owner, role="owner")
        Member.objects.create(calendar=self.cal, user=self.sub, role="viewer")

    def private(self, **kw):  # no created_by, like synced and pre-migration events
        return Event.objects.create(calendar=self.cal, name="Doctor", location="Clinic", start_at=at(20, 9),
                                    end_at=at(20, 10), visibility="private", **kw)

    def events(self, **q):
        r = self.client.get("/api/v3/calendar/events", {"start": at(1, 0).isoformat(), "end": at(30, 0).isoformat(), **q})
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_public_countdown_and_calendar_mask_private_events_and_hide_private_calendars(self):
        e = self.private()
        countdown = f"/api/v3/calendar/public/countdown/{e.id}?which=start"
        self.assertEqual(self.client.get(countdown).json()["name"], "Busy")  # anonymous
        r = self.client.get(f"/api/v3/calendar/public/calendars/{self.cal.id}/events",
                            {"start": at(1, 0).isoformat(), "end": at(30, 0).isoformat()})
        self.assertEqual([(x["name"], x["location"], x["busy"]) for x in r.json()], [("Busy", None, True)])
        self.assertIsNone(self.client.get(f"/api/v3/calendar/public/calendars/{self.cal.id}").json()["subscribed"])
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(countdown).json()["name"], "Doctor")
        self.client.logout()
        Calendar.objects.filter(id=self.cal.id).update(public=False)
        self.assertEqual(self.client.get(f"/api/v3/calendar/public/calendars/{self.cal.id}").status_code, 404)
        self.assertEqual(self.client.get(countdown).status_code, 404)  # private event, private calendar
        self.client.force_login(self.sub)  # a plain viewer neither
        self.assertEqual(self.client.get(countdown).status_code, 404)

    def test_busy_events_hide_their_category_colour_icon_and_rule_everywhere(self):
        from django.utils import timezone
        from apps.calendar.models import Category
        therapy = Category.objects.create(owner=self.owner, name="Therapy", colour="#ff0000", icon="heart")
        soon = timezone.now() + datetime.timedelta(hours=2)
        s = Event.objects.create(calendar=self.cal, name="Doctor", visibility="private", category=therapy,
                                 colour="#ab0001", icon="pill", start_at=soon, end_at=soon + datetime.timedelta(hours=1),
                                 rrule="FREQ=WEEKLY;COUNT=3")
        s.exdates = [(soon + datetime.timedelta(days=7)).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")]
        s.save()
        Calendar.objects.filter(id=self.cal.id).update(colour="#0000aa")
        self.client.force_login(self.sub)
        day = timezone.localtime(soon, TZ).date()
        r = self.client.get("/api/v3/calendar/events", {"start": (soon - datetime.timedelta(days=1)).isoformat(),
                                                         "end": (soon + datetime.timedelta(days=30)).isoformat()})
        got = r.json()
        self.assertEqual(len(got), 2)
        for e in got + [self.client.get(f"/api/v3/calendar/events/{got[0]['id']}").json()]:
            self.assertEqual({k: e[k] for k in ("name", "category_id", "category", "colour", "icon",
                                                "display_colour", "rrule", "recurrence_text", "exdates", "masked")},
                             {"name": "Busy", "category_id": None, "category": None, "colour": "",
                              "icon": "", "display_colour": "#0000aa", "rrule": None, "recurrence_text": "",
                              "exdates": [], "masked": True})
            self.assertTrue(e["recurring"])
        item = next(i for i in self.client.get("/api/v3/calendar/agenda?days=2").json() if i["kind"] != "task")
        self.assertEqual((item["title"], item["icon"], item["colour"]), ("Busy", None, "#0000aa"))
        cats = self.client.get(f"/api/v3/calendar/insights?period=week&date={day}").json()["by_category"]
        self.assertEqual([(c["name"], c["events"]) for c in cats], [("Busy", 1)])
        self.client.force_login(self.owner)  # the owner still sees it all
        cats = self.client.get(f"/api/v3/calendar/insights?period=week&date={day}").json()["by_category"]
        self.assertEqual([c["name"] for c in cats], ["Therapy"])

    def test_public_events_take_times_without_a_zone_as_the_calendars(self):
        Event.objects.create(calendar=self.cal, name="Picnic", start_at=at(5, 12), end_at=at(5, 14))
        r = self.client.get(f"/api/v3/calendar/public/calendars/{self.cal.id}/events",
                            {"start": "2026-11-05T13:00:00", "end": "2026-11-06T00:00:00"})
        self.assertEqual((r.status_code, [e["name"] for e in r.json()]), (200, ["Picnic"]))

    def test_subscribing_to_a_public_calendar_by_id(self):
        other = User.objects.create_user("lea", password="pw")
        self.client.force_login(other)
        url = f"/api/v3/calendar/public/calendars/{self.cal.id}/subscribe"
        self.assertEqual(self.client.post(url).status_code, 201)
        self.assertTrue(self.client.get(f"/api/v3/calendar/public/calendars/{self.cal.id}").json()["subscribed"])
        Calendar.objects.filter(id=self.cal.id).update(legacy_id=42)  # a link made before 3.0 names v2's id
        self.assertEqual(self.client.get("/api/v3/calendar/public/calendars/42").json()["id"], str(self.cal.id))
        self.assertEqual(self.client.get("/api/v3/calendar/public/calendars/43").status_code, 404)
        Calendar.objects.filter(id=self.cal.id).update(public=False)
        self.client.force_login(User.objects.create_user("max", password="pw"))
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_search_and_tag_never_match_a_masked_event(self):
        self.private(tags=["health"])
        self.client.force_login(self.sub)
        self.assertEqual([x["name"] for x in self.events()], ["Busy"])
        self.assertEqual((self.events(q="Doc"), self.events(tag="health")), ([], []))
        self.client.force_login(self.owner)
        self.assertEqual([x["name"] for x in self.events(q="Doc")], ["Doctor"])

    def test_automatic_reminders_mask_private_events_and_never_copy_them_to_others(self):
        from django.utils import timezone
        from nilaya.notifications.models import Notification

        from apps.calendar import reminders
        from apps.calendar.models import Settings
        now = timezone.now().replace(second=0, microsecond=0, minute=0)
        Event.objects.create(calendar=self.cal, name="Doctor", location="Clinic", visibility="private",
                             start_at=now + datetime.timedelta(minutes=10), end_at=now + datetime.timedelta(minutes=40))
        Event.objects.create(calendar=self.cal, name="Secret essay", description="notes", visibility="private",
                             start_at=now + datetime.timedelta(days=3))
        for u in (self.owner, self.sub):
            Settings.objects.create(user=u, deadlines_to_tasks=True)
        reminders.run(now)
        mine = Notification.objects.filter(user=self.sub).values_list("title", "description")
        self.assertTrue(mine and all("Doctor" not in t and "Clinic" not in (d or "") for t, d in mine), list(mine))
        self.assertIn("Doctor", Notification.objects.filter(user=self.owner).values_list("title", flat=True)[0])
        self.assertEqual(list(Task.objects.values_list("owner__username", flat=True)), ["ivy"])

    def test_rules_with_line_breaks_are_refused_and_a_bad_stored_rule_is_skipped(self):
        from apps.calendar import reminders
        self.client.force_login(self.owner)
        body = {"calendar_id": self.cal.id, "name": "x", "start_at": at(5, 9).isoformat(),
                "rrule": "FREQ=DAILY;BYDAY=MO\nRDATE:20261110T090000Z"}
        self.assertEqual(self.client.post("/api/v3/calendar/events", body, content_type="application/json").status_code, 400)
        Event.objects.create(calendar=self.cal, name="Fine", start_at=at(5, 9), end_at=at(5, 10))
        bad = Event.objects.create(calendar=self.cal, name="Bad", start_at=at(5, 9), end_at=at(5, 10), rrule="FREQ=DAILY")
        Event.objects.filter(id=bad.id).update(rrule="FREQ=DAILY;BYDAY=MO\nRDATE:20261110T090000Z")  # an old row
        with self.assertLogs("apps.calendar.service", "ERROR"):
            self.assertEqual([x["name"] for x in self.events()], ["Fine"])
            reminders.run()

    def test_rules_that_never_match_are_refused_and_cheap_to_list(self):
        import time
        from apps.calendar import recurrence as rec
        with self.assertRaises(ValueError):
            rec.normalize_rrule("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30", TZ)
        # a 7-day step from a Thursday never lands on a Monday: stored anyway (e.g. by an old client)
        Event.objects.create(calendar=self.cal, name="Never", start_at=at(5, 9), end_at=at(5, 10),
                             rrule="FREQ=DAILY;INTERVAL=7;BYDAY=MO")
        Member.objects.filter(calendar=self.cal, user=self.owner).update(busy_detail="all")
        t = time.monotonic()
        r = self.client.get("/api/v3/calendar/availability/ivy", {"date": "2026-11-09"})  # anyone, signed out too
        self.assertEqual((r.status_code, r.json()["busy"]), (200, []))
        self.client.force_login(self.owner)
        self.assertEqual(self.events(), [])
        self.assertLess(time.monotonic() - t, 0.3)

    def test_times_without_a_zone_are_local_not_a_500(self):
        self.client.force_login(self.owner)
        r = self.client.get("/api/v3/calendar/events", {"start": "2026-11-01T00:00:00", "end": "2026-11-30T00:00:00"})
        self.assertEqual(r.status_code, 200)
        body = {"calendar_id": self.cal.id, "name": "Naive", "start_at": "2026-11-05T09:00:00",
                "end_at": "2026-11-05T10:00:00"}
        r = self.client.post("/api/v3/calendar/events", body, content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Event.objects.get(name="Naive").start_at, at(5, 9))

    def test_a_moved_occurrence_does_not_reappear_at_its_old_time_in_availability_or_search(self):
        Member.objects.filter(calendar=self.cal, user=self.owner).update(busy_detail="all")
        s = Event.objects.create(calendar=self.cal, name="Gym", start_at=at(2, 9), end_at=at(2, 10), rrule="FREQ=DAILY")
        self.client.force_login(self.owner)
        occ = f"{s.id}:{at(5, 9).astimezone(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
        r = self.client.patch(f"/api/v3/calendar/events/{occ}?scope=this", {"name": "Swim", "transparency": "free"},
                              content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        busy = self.client.get("/api/v3/calendar/availability/ivy?date=2026-11-05").json()["busy"]
        self.assertEqual(busy, [])
        day = {"start": at(5, 0).isoformat(), "end": at(6, 0).isoformat()}
        found = lambda q: [x["name"] for x in self.client.get("/api/v3/calendar/events", {**day, "q": q}).json()]
        self.assertEqual((found("Gym"), found("Swim")), ([], ["Swim"]))

    def test_this_and_following_keeps_count_with_rdates(self):
        s = Event.objects.create(calendar=self.cal, name="Class", start_at=at(2, 9), end_at=at(2, 10),
                                 rrule="FREQ=DAILY;COUNT=5", rdates=["2026-11-01T14:00:00Z"])
        self.client.force_login(self.owner)
        r = self.client.patch(f"/api/v3/calendar/events/{s.id}:2026-11-04T14:00:00Z?scope=following", {"name": "Class 2"},
                              content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Event.objects.get(name="Class 2").rrule, "FREQ=DAILY;COUNT=3")  # Nov 4, 5, 6

    def test_only_the_owner_can_reactivate_an_admin_invite(self):
        from apps.calendar.models import Invite
        admin = User.objects.create_user("kim", password="pw")
        Member.objects.create(calendar=self.cal, user=admin, role="admin")
        inv = Invite.objects.create(calendar=self.cal, code="ADM00001", role="admin", active=False)
        self.client.force_login(admin)
        r = self.client.patch(f"/api/v3/calendar/calendars/{self.cal.id}/invites/{inv.id}", {"active": True},
                              content_type="application/json")
        self.assertEqual(r.status_code, 403)
        inv.refresh_from_db()
        self.assertFalse(inv.active)


def key(moment):
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SeriesExceptionTests(TestCase):
    """Changed and deleted occurrences when a series' rule or its calendar's zone changes, and concurrent deletes."""

    def setUp(self):
        self.owner = User.objects.create_user("una", password="pw", time_zone="America/Toronto")
        self.cal = Calendar.objects.create(name="Mine", owner=self.owner, time_zone="America/Toronto")
        Member.objects.create(calendar=self.cal, user=self.owner, role="owner")
        self.client.force_login(self.owner)

    def api(self, method, path, body=None):
        r = getattr(self.client, method)(f"/api/v3/calendar/{path}", body or {}, content_type="application/json")
        self.assertLess(r.status_code, 300, r.content)
        return r

    def listed(self, start=None, end=None):
        r = self.client.get("/api/v3/calendar/events", {"start": (start or at(1, 0)).isoformat(),
                                                         "end": (end or at(30, 0)).isoformat()})
        return [(e["name"], int(e["start_on"][8:]) if e["start_on"] else
                 datetime.datetime.fromisoformat(e["start_at"]).astimezone(TZ).day) for e in r.json()]

    def series(self, rule="FREQ=DAILY;COUNT=5"):
        body = {"calendar_id": self.cal.id, "name": "X", "start_at": at(2, 9).isoformat(), "end_at": at(2, 10).isoformat(),
                "rrule": rule}
        return self.api("post", "events", body).json()["id"]

    def test_a_new_rule_drops_exceptions_that_no_longer_match_and_keeps_the_rest(self):
        sid = self.series()  # Nov 2-6
        self.api("patch", f"events/{sid}:{key(at(4, 9))}?scope=this", {"name": "Moved"})
        self.api("patch", f"events/{sid}:{key(at(2, 9))}?scope=this", {"name": "First"})
        self.api("delete", f"events/{sid}:{key(at(5, 9))}?scope=this")
        self.api("patch", f"events/{sid}?scope=all", {"rrule": "FREQ=WEEKLY;COUNT=3"})  # Nov 2, 9, 16
        self.assertEqual(self.listed(), [("First", 2), ("X", 9), ("X", 16)])
        self.assertEqual(Event.objects.get(id=sid).exdates, [])
        self.api("patch", f"events/{sid}?scope=all", {"rrule": ""})  # no longer repeats: no exceptions left
        self.assertEqual(self.listed(), [("X", 2)])
        self.assertEqual(Event.objects.filter(recurrence_parent_id=sid).count(), 0)

    def test_a_left_behind_occurrence_is_its_own_row_not_the_event(self):
        sid = self.series()
        self.api("patch", f"events/{sid}:{key(at(4, 9))}?scope=this", {"name": "Ghost"})
        Event.objects.filter(id=sid).update(rrule="")  # left behind before this was fixed
        ghost = next(e for e in self.client.get("/api/v3/calendar/events", {"start": at(1, 0).isoformat(),
                                                                             "end": at(30, 0).isoformat()}).json()
                     if e["name"] == "Ghost")
        self.assertEqual(self.client.get(f"/api/v3/calendar/events/{ghost['id']}").json()["name"], "Ghost")
        self.api("patch", f"events/{ghost['id']}", {"name": "Ghost 2"})
        self.assertEqual(Event.objects.get(id=sid).name, "X")  # the event itself is untouched
        self.api("delete", f"events/{ghost['id']}")
        self.assertTrue(Event.objects.filter(id=sid).exists())
        self.assertFalse(Event.objects.filter(recurrence_parent_id=sid).exists())

    def test_changing_the_calendars_zone_keeps_deleted_and_changed_occurrences(self):
        body = {"calendar_id": self.cal.id, "name": "Day", "kind": "all_day", "start_on": "2026-11-02",
                "end_on": "2026-11-03", "rrule": "FREQ=WEEKLY;COUNT=4"}  # Nov 2, 9, 16, 23
        day = self.api("post", "events", body).json()["id"]
        timed = self.series("FREQ=WEEKLY;COUNT=4")
        local = lambda d: rec_key(datetime.date(2026, 11, d))  # noqa: E731
        self.api("delete", f"events/{day}:{local(9)}?scope=this")
        self.api("patch", f"events/{day}:{local(16)}?scope=this", {"name": "Day 16"})
        self.api("delete", f"events/{timed}:{key(at(9, 9))}?scope=this")
        self.api("patch", f"events/{timed}:{key(at(16, 9))}?scope=this", {"name": "X 16"})
        self.api("patch", f"calendars/{self.cal.id}", {"time_zone": "Asia/Tokyo"})
        tokyo = datetime.timezone(datetime.timedelta(hours=9))
        got = self.listed(datetime.datetime(2026, 11, 1, tzinfo=tokyo), datetime.datetime(2026, 11, 30, tzinfo=tokyo))
        self.assertEqual(sorted(n for n in got if n[0].startswith("Day")), [("Day", 2), ("Day", 23), ("Day 16", 16)])
        self.assertEqual(sorted(n for n in got if n[0].startswith("X")), [("X", 2), ("X", 23), ("X 16", 16)])
        e = Event.objects.get(id=day)
        self.assertEqual(e.start_at, datetime.datetime(2026, 11, 2, tzinfo=tokyo))  # the new zone's midnight

    def test_two_quick_deletes_both_stick(self):
        from apps.calendar import service as svc
        sid = self.series()
        stale_a, stale_b = Event.objects.get(id=sid), Event.objects.get(id=sid)  # two requests' copies
        svc.cancel_occurrence(stale_a, at(3, 9).astimezone(datetime.timezone.utc))
        svc.cancel_occurrence(stale_b, at(4, 9).astimezone(datetime.timezone.utc))
        self.assertEqual(Event.objects.get(id=sid).exdates, [key(at(3, 9)), key(at(4, 9))])


def rec_key(day):
    """An all-day occurrence's key in Toronto: its local midnight."""
    return key(datetime.datetime.combine(day, datetime.time()).replace(tzinfo=TZ))
