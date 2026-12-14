import datetime
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from apps.photos.days import same_zone
from nilaya.users import preferences
from nilaya.users.models import User


@override_settings(TIME_ZONE="America/Toronto")
class ZoneTests(TestCase):
    def test_a_persons_zone_falls_back_to_the_servers(self):
        self.assertEqual(preferences.zone(User(time_zone="Asia/Tokyo")), ZoneInfo("Asia/Tokyo"))
        for name in ("", "Not/AZone", "../etc/passwd"):
            self.assertEqual(preferences.zone(User(time_zone=name)), ZoneInfo("America/Toronto"), name)

    def test_one_zone_under_two_names(self):
        self.assertTrue(same_zone("Canada/Eastern", "America/Toronto"))
        self.assertFalse(same_zone("Canada/Eastern", "America/Chicago"))
        self.assertFalse(same_zone("Not/AZone", "America/Toronto"))

    def test_local_date_is_the_persons_date_not_the_servers(self):
        now = datetime.datetime(2026, 11, 4, 3, 0, tzinfo=datetime.UTC)  # 12:00 Nov 4 in Tokyo, 22:00 Nov 3 in Toronto
        self.assertEqual(preferences.local_date(User(time_zone="Asia/Tokyo"), now), datetime.date(2026, 11, 4))
        self.assertEqual(preferences.local_date(User(time_zone="America/Toronto"), now), datetime.date(2026, 11, 3))

    def test_a_zoneless_task_time_is_in_the_persons_zone(self):
        user = User.objects.create_user("tokyo", password="pw", time_zone="Asia/Tokyo")
        self.client.force_login(user)
        r = self.client.post("/api/v3/tasks/", {"title": "Call", "due": "2026-11-04T09:00:00"},
                             content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        from apps.tasks.models import Task
        due = Task.objects.get(owner=user).due_at
        self.assertEqual(due, datetime.datetime(2026, 11, 4, 0, 0, tzinfo=datetime.UTC))  # 09:00 Tokyo
