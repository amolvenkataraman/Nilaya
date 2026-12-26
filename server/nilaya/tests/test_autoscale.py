"""nilaya/autoscale.py: a burst of quick tasks starts no extra worker process, a lasting queue does."""

from unittest import mock

from django.test import SimpleTestCase

from nilaya.autoscale import Autoscaler


class AutoscaleTests(SimpleTestCase):
    def setUp(self):
        self.pool = mock.Mock(num_processes=1)
        self.pool.grow.side_effect = lambda n: setattr(self.pool, "num_processes", self.pool.num_processes + n)
        self.waiting = 0
        patcher = mock.patch.object(Autoscaler, "qty", property(lambda _: self.waiting))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.scaler = Autoscaler(self.pool, 3, 1, worker=mock.Mock())

    def test_a_minutes_reminders_start_nothing(self):
        self.waiting = 5
        for _ in range(5):
            self.scaler.maybe_scale(object())  # five messages arrive at once
        self.scaler.maybe_scale()  # the look happens to land on them
        self.waiting = 0
        self.scaler.maybe_scale()
        self.pool.grow.assert_not_called()

    def test_a_lasting_queue_grows_to_the_most(self):
        self.waiting = 20
        self.scaler.maybe_scale()
        self.scaler.maybe_scale()
        self.pool.grow.assert_called_once_with(2)
        self.assertEqual(self.pool.num_processes, 3)
