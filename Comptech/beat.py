"""Celery beat's scheduler (settings.CELERY_BEAT_SCHEDULER): django-celery-beat's DatabaseScheduler, aware of the
app switches (Comptech/registry.py).

DatabaseScheduler keeps every entry it has ever written in the database and runs each that's enabled, so leaving an
app's entries out of CELERY_BEAT_SCHEDULE isn't enough: the rows from before would still run. At start-up this
deletes the rows of the registry's entries that are off, before the usual sync from settings. Those rows only mirror
CELERY_BEAT_SCHEDULE, so switching the app back on writes them again. Rows for entries that are on (even ones
disabled by hand) and entries made by hand in the admin are left alone."""

from django_celery_beat.models import PeriodicTask, PeriodicTasks
from django_celery_beat.schedulers import DatabaseScheduler

from Comptech import registry


class Scheduler(DatabaseScheduler):
    def setup_schedule(self):
        off = registry.beat_names() - set(self.app.conf.beat_schedule)
        deleted, _ = PeriodicTask.objects.filter(name__in=off).delete()
        if deleted:
            PeriodicTasks.update_changed()
        super().setup_schedule()
