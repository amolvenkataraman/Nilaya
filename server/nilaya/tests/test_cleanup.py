"""The 6-hourly clean-up (nilaya/notifications/tasks.py): sign-ins that have ended go too."""

import datetime

from django.contrib.sessions.models import Session
from django.test import TestCase
from django.utils import timezone

from nilaya.notifications.tasks import cleanup_expired_notifications


class CleanupTests(TestCase):
    def test_only_ended_sessions_are_deleted(self):
        now, day = timezone.now(), datetime.timedelta(days=1)
        Session.objects.create(session_key="ended", session_data="", expire_date=now - day)
        Session.objects.create(session_key="open", session_data="", expire_date=now + day)
        cleanup_expired_notifications()
        self.assertEqual(list(Session.objects.values_list("session_key", flat=True)), ["open"])
