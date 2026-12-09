# Comptech/celery.py

import os
from celery import Celery

from Comptech import registry

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "Comptech.settings")
app = Celery("Comptech")
app.config_from_object("django.conf:settings", namespace="CELERY")
# Only the tasks of the apps and integrations that are on (Comptech/app_registry.json "tasks"): the worker never
# imports an app that's off, and a message naming one of its tasks is refused as unregistered.
app.autodiscover_tasks(lambda: registry.active.task_packages)
