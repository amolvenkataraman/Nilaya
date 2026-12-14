import datetime
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from nilaya.users.models import ComptechUser

from nilaya.maintenance.models import RUNNING_STALE, Run
from nilaya.maintenance.tasks import run_job

API = "/api/v2/maintenance"


class RunTests(TestCase):
    def setUp(self):
        self.staff = ComptechUser.objects.create_user("stu", password="pw", is_staff=True)
        self.client.force_login(self.staff)

    def start(self, key="photo-caches"):
        return self.client.post(f"{API}/jobs/{key}/run", {"options": {}}, content_type="application/json")

    def test_broker_down_fails_the_run_and_frees_the_job(self):
        from kombu.exceptions import OperationalError
        with mock.patch("nilaya.maintenance.tasks.run_job.delay", side_effect=OperationalError("Error 111 connecting to localhost:6379")):
            r = self.start()
        self.assertEqual(r.status_code, 503)
        self.assertIn("Redis", r.json()["detail"])
        run = Run.objects.get()
        self.assertEqual(run.status, Run.FAILED)
        self.assertIn("Couldn't queue", run.summary)
        self.assertEqual(self.start().status_code, 202)  # not blocked by the failed one
        self.assertEqual(Run.objects.filter(status=Run.DONE).count(), 1)

    def test_a_live_run_blocks_and_a_dead_one_does_not(self):
        now = timezone.now()
        live = Run.objects.create(job="photo-caches", status=Run.RUNNING, started_on=now, heartbeat=now)
        self.assertEqual(self.start().status_code, 409)
        Run.objects.filter(id=live.id).update(heartbeat=now - RUNNING_STALE - datetime.timedelta(seconds=1))
        self.assertEqual(self.start().status_code, 202)
        live.refresh_from_db()
        self.assertEqual(live.status, Run.FAILED)
        lost = Run.objects.create(job="photo-ingest")  # queued, never picked up
        Run.objects.filter(id=lost.id).update(created_on=now - datetime.timedelta(hours=1))
        jobs = self.client.get(f"{API}/jobs").json()["jobs"]  # the page shows it failed, too
        ingest = next(j for j in jobs if j["key"] == "photo-ingest")
        self.assertEqual(ingest["runs"][0]["status"], "failed")

    def test_one_active_run_per_job_in_the_database(self):
        Run.objects.create(job="photo-caches")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Run.objects.create(job="photo-caches", status=Run.RUNNING)
        Run.objects.create(job="photo-ingest")  # another job is fine

    def test_run_job_only_runs_a_queued_run(self):
        run = Run.objects.create(job="photo-caches", status=Run.DONE, summary="earlier")
        with mock.patch("nilaya.maintenance.tasks.JOBS") as jobs:
            run_job(str(run.id))
        jobs.__getitem__.assert_not_called()
        run.refresh_from_db()
        self.assertEqual((run.status, run.summary), (Run.DONE, "earlier"))

    def test_the_polled_list_leaves_the_log_to_the_run(self):
        run = Run.objects.create(job="photo-orientation", status=Run.DONE, log="x" * 20000)
        listed = next(j for j in self.client.get(f"{API}/jobs").json()["jobs"] if j["key"] == "photo-orientation")
        self.assertNotIn("log", listed["runs"][0])
        self.assertTrue(listed["runs"][0]["has_log"])
        self.assertEqual(len(self.client.get(f"{API}/runs/{run.id}").json()["log"]), 20000)
