from django.apps import AppConfig

class SchedulerConfig(AppConfig):
    name = "apps.calendar"
    verbose_name = 'Calendar'

    def ready(self):
        import nilaya.celery

