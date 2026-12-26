"""The Celery worker's autoscaler (settings.CELERY_WORKER_AUTOSCALER, `--autoscale` in deploy/nilaya.sh): one worker
process at rest, more only while work is really waiting.

Celery's own adds processes the moment messages arrive. Beat's reminders arrive five at once every minute and each
takes milliseconds, so it would start two more ~80 MB processes every minute and keep them for half of it. This one
looks every few seconds instead, and adds processes when tasks were still waiting two looks in a row."""

from celery.worker.autoscale import Autoscaler as CeleryAutoscaler

LOOK_EVERY_S = 3


class Autoscaler(CeleryAutoscaler):
    def __init__(self, *args, **kwargs):
        kwargs["keepalive"] = LOOK_EVERY_S  # how often Celery's event loop calls maybe_scale
        super().__init__(*args, **kwargs)
        self._waiting = False

    def maybe_scale(self, req=None):
        if req is not None:  # a message just arrived: wait for the next look
            return
        waiting = self.qty > self.processes
        if waiting and not self._waiting:
            self._waiting = True
            return
        self._waiting = waiting
        super().maybe_scale()
